"""Experimental macOS / Linux transport for one local client login.

No capture file, shell, external listener or administrator prompt. Require an
identifiable game process owned by this user and a single socket owned by that
process. Generic Wine processes, shared sockets and remote clients do not qualify.
"""
import hashlib
import ipaddress
import os
from pathlib import Path
import re
import selectors
import socket
import struct
import subprocess
import sys
import time

MAX_BYTES = 6 * 1024 * 1024
MAX_FRAMES = 20000
SKIP_PORTS = {0, 53, 80, 443, 8080, 8443}
GAME_NAMES = {'p5x.exe', 'p5x'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tool(name):
    folders = ['/usr/bin', '/usr/sbin', '/bin', '/sbin']
    if name == 'dumpcap':
        folders += ['/Applications/Wireshark.app/Contents/MacOS', '/usr/local/bin', '/opt/homebrew/bin']
    for folder in folders:
        path = Path(folder) / name
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise ValueError(f'{name} is not installed in a supported location. See README.')


def query(name, *args, empty_ok=False):
    result = subprocess.run([tool(name), *args], timeout=4, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, 'LC_ALL':'C'})
    if empty_ok and result.returncode == 1 and not result.stdout and not result.stderr:
        return ''
    require(result.returncode == 0, f'Could not verify the local client using {name}.')
    return result.stdout.decode('utf-8', 'replace')


def clients():
    # Never inspect command lines, the environment or process memory.
    result = []
    for line in query('ps', '-axo', 'uid=,pid=,comm=').splitlines():
        fields = line.strip().split(None, 2)
        if not fields or len(fields) != 3 or fields[0] != str(os.getuid()):
            continue
        name = fields[2].replace('\\', '/').split('/')[-1].casefold()
        if name in GAME_NAMES and fields[1].isdigit():
            result.append(int(fields[1]))
    return result


def identity(pid):
    result = query('ps', '-p', str(pid), '-o', 'uid=,lstart=,comm=').strip()
    fields = result.split(None, 6)
    require(len(fields) == 7 and fields[0] == str(os.getuid()) and
            fields[-1].replace('\\','/').split('/')[-1].casefold() in GAME_NAMES,
            'The local game process could not be verified.')
    return result


def parse_channels(text, pid):
    channels = set()
    owner = None
    for line in text.splitlines():
        if line.startswith('p'):
            owner = line[1:]
        if not line.startswith('n'):
            continue
        require(owner == str(pid), 'Socket owner changed.')
        match = re.fullmatch(r'n([\d.]+):(\d+)->([\d.]+):(\d+)', line)
        require(match, 'Unrecognized socket information.')
        local, lp, remote, rp = match.groups()
        local, remote = ipaddress.IPv4Address(local), ipaddress.IPv4Address(remote)
        rp, lp = int(rp), int(lp)
        if (not remote.is_global or remote.is_multicast or local == remote or local.is_unspecified or
                local.is_loopback or rp in SKIP_PORTS or not (0 < lp <= 65535 and 0 < rp <= 65535)):
            continue
        channels.add((remote, local, rp, lp))
    require(len(channels) <= 1, 'More than one game socket. No capture was combined.')
    return channels


def channels(pid, original):
    require(identity(pid) == original, 'Client identity changed.')
    text = query('lsof', '-nP', '-a', '-p', str(pid), '-i4TCP', '-sTCP:ESTABLISHED', '-Fpn', empty_ok=True)
    return parse_channels(text, pid)


def capture_command(exe, interface, flow, seconds):
    remote, local, rp, lp = flow
    rule = f'ip and tcp and src host {remote} and dst host {local} and src port {rp} and dst port {lp}'
    return [exe, '-i', interface, '-p', '-q', '-f', rule, '-F', 'pcap',
            '-a', f'duration:{seconds}', '-a', 'filesize:7168', '-w', '-']


class Incoming:
    """Classic pcap from dumpcap's stdout only. Never join across a TCP gap."""
    def __init__(self, flow):
        self.flow = flow
        self.pending = bytearray()
        self.bulk = bytearray()
        self.order = None
        self.link = None
        self.next_seq = None
        self.frames = {}
        self.total = 0
        self.received = 0
        self.last_bulk = None

    def feed(self, data):
        self.received += len(data)
        require(self.received <= 7 * 1024 * 1024, 'Capture volume limit exceeded.')
        self.pending.extend(data)
        if self.order is None:
            if len(self.pending) < 24:
                return
            magic = self.pending[:4].hex()
            require(magic in ('d4c3b2a1', 'a1b2c3d4', '4d3cb2a1', 'a1b23c4d'), 'Expected classic pcap.')
            self.order = '<' if magic.endswith('a1') else '>'
            version = struct.unpack_from(self.order+'HH', self.pending, 4)
            self.link = struct.unpack_from(self.order+'I', self.pending, 20)[0] & 65535
            require(version == (2, 4) and self.link in (0, 1, 12, 101, 108, 113, 228, 276),
                    'Unsupported capture interface or version.')
            del self.pending[:24]
        while len(self.pending) >= 16:
            size, original = struct.unpack_from(self.order+'II', self.pending, 8)
            require(0 < size <= 131072 and size == original, 'Truncated capture frame.')
            if len(self.pending) < size + 16:
                break
            frame = self.pending[16:16+size]
            del self.pending[:16+size]
            self.packet(frame)

    def packet(self, frame):
        start = {0:4, 1:14, 12:0, 101:0, 108:4, 113:16, 228:0, 276:20}[self.link]
        if self.link == 1:
            for _ in range(2):
                if frame[start-2:start] in (b'\x81\x00', b'\x88\xa8'):
                    start += 4
            require(frame[start-2:start] == b'\x08\x00', 'Unexpected Ethernet frame.')
        ip = frame[start:]
        remote, local, rp, lp = self.flow
        require(len(ip) >= 40 and ip[0] >> 4 == 4 and ip[9] == 6 and
                ip[12:20] == remote.packed + local.packed, 'Wrong inbound game channel.')
        ih = (ip[0] & 15) * 4
        length = int.from_bytes(ip[2:4], 'big')
        require(ih >= 20 and ih+20 <= length <= len(ip) and not int.from_bytes(ip[6:8],'big') & 0x3fff,
                'Fragmented or incomplete IPv4 segment.')
        sport, dport, seq = struct.unpack_from('!HHI', ip, ih)
        th = (ip[ih+12] >> 4) * 4
        require((sport, dport) == (rp, lp) and th >= 20 and ih+th <= length, 'Wrong TCP socket or length.')
        require(not (ip[ih+13] & 5), 'Game socket closed during capture.')
        body = ip[ih+th:length]
        if not body:
            return
        key = seq, len(body)
        digest = hashlib.blake2s(body,digest_size=16).digest()
        if key in self.frames:
            require(self.frames[key] == digest, 'Conflicting TCP retransmission.')
            return
        self.frames[key] = digest
        self.total += len(body)
        require(self.total <= MAX_BYTES and len(self.frames) <= MAX_FRAMES, 'Capture limit exceeded.')
        if self.total - len(body) < 16384 or (not self.bulk and len(body) < 256):
            return
        require(self.next_seq in (None, seq), 'Gap or overlap in login data. No partial export.')
        self.bulk.extend(body)
        self.next_seq = (seq + len(body)) & 0xffffffff
        self.last_bulk = time.monotonic()

    def finish(self, parse):
        require(not self.pending and self.bulk, 'Incomplete login data.')
        return parse([self.bulk])

    def clear(self):
        for buf in (self.pending, self.bulk):
            buf[:] = bytes(len(buf))
            buf.clear()
        self.frames.clear()


def interface_for(remote):
    if sys.platform == 'linux':
        return 'any'
    route = query('route', '-n', 'get', str(remote))
    match = re.search(r'^\s*interface:\s*([a-zA-Z0-9._-]+)\s*$', route, re.MULTILINE)
    require(match and match[1] in {name for _,name in socket.if_nameindex()}, 'Cannot select the game interface.')
    return match[1]


def read_flow(exe, flow, still_owned, deadline, log, cancel, parse):
    stream = Incoming(flow)
    command = capture_command(exe, interface_for(flow[0]), flow, max(1, int(deadline-time.monotonic())))
    require(still_owned() and not cancel.is_set(), 'The game connection changed.')
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        check_at = time.monotonic()
        with selectors.DefaultSelector() as poller:
            poller.register(child.stdout, selectors.EVENT_READ)
            while time.monotonic() < deadline and not cancel.is_set():
                if poller.select(0.1):
                    part = os.read(child.stdout.fileno(), 65536)
                    require(part, 'Capture ended early. Check dumpcap permissions and the game interface.')
                    first = not stream.bulk
                    stream.feed(part)
                    if first and stream.bulk:
                        log('Reading account… Receiving the login. Stay in the game.')
                now = time.monotonic()
                if now >= check_at:
                    if not still_owned():
                        require(not stream.bulk, 'Game connection changed during the login.')
                        return None
                    check_at = now + 0.3
                if stream.last_bulk and now - stream.last_bulk > 2:
                    require(now < deadline and not cancel.is_set() and still_owned(), 'Capture stopped.')
                    log('Reading account… Checking for a complete card list.')
                    return stream.finish(parse)
            raise ValueError('Stopped or timed out. No export.')
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child.stdout.close()
        stream.clear()


def capture(mode, log, cancel, parse, check_only=False):
    require(sys.platform in ('linux', 'darwin'), 'Live capture needs macOS, Linux or Windows.')
    require(os.geteuid() != 0, 'Run Companion as your normal account, not root.')
    exe = tool('dumpcap')
    tool('lsof')
    tool('ps')
    require(query('dumpcap','-D').strip(), 'No local capture interface is available.')
    if check_only:
        return True
    games = clients()
    require(len(games) == 1, 'Expected one local game process. A generic Wine host or remote stream is unsupported.')
    pid = games[0]
    original = identity(pid)
    current = lambda: channels(pid, original)
    initial = current()
    require(bool(initial) == (mode == 'ingame'), 'Choose the mode matching the game: title screen or signed in.')
    log('Log out to the title screen and back in. Keep this client open.' if initial else
        'Log in to the game. Use the client that is already open.')
    deadline = time.monotonic()+300
    tried = set(initial)
    while time.monotonic() < deadline and not cancel.is_set() and len(tried) < 9:
        eligible = current() - tried
        if eligible:
            flow = next(iter(eligible))
            tried.add(flow)
            doc = read_flow(exe, flow, lambda: current() == {flow}, deadline, log, cancel, parse)
            if doc is not None:
                return doc
        cancel.wait(0.075)
    raise ValueError('Stopped or timed out waiting for an identifiable game login.')
