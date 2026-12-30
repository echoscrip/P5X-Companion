"""Synthetic offline tests: no game, live capture, credentials or administrator access."""
import csv
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent
app = runpy.run_path(str(ROOT/'companion.py'))
reader = app['core']
unix = runpy.run_path(str(ROOT/'capture_unix.py'))
flow = (ipaddress.IPv4Address('192.0.2.7'), ipaddress.IPv4Address('192.0.2.9'), 34567, 54321)


def number(n):
    return bytes([n]) if n < 128 else bytes([(n & 127) | 128])+number(n >> 7)


def val(idx, n):
    return number(idx << 3) + number(n)


def field(idx, body):
    return number((idx << 3) | 2)+number(len(body))+body


def fake_item(template, token, mains):
    def stat(code, sub):
        line = val(1,code)+b'\x15'+struct.pack('<f', 8 if code in reader['FLAT'] else 0.02)
        return field(4 if sub else 3, line + (val(3,0) if sub else b''))
    lines = b''.join(stat(k, False) for k in mains) + b''.join(stat(k, True) for k in (371,291,301))
    detail = val(1,0)+val(2,0)+lines+val(6,0)+val(7,1011)+val(8,0)+val(9,0)
    head = b''.join(val(i+1,k) for i,k in enumerate((template,1,token,0,0,0,0,0,0)))
    return field(1,head+field(12,detail)+val(15,0))


def weapon(template,rank,owner=1011):
    head = b''.join(val(i+1,k) for i,k in enumerate((template,1,42,0,0,0,0,0,0)))
    detail = b''.join(val(i,v) for i,v in ((1,0),(2,1),(3,0),(4,rank),(8,0),(9,owner)))
    return field(1,head+field(10,detail)+val(15,0))


def sample():
    records = [(220801,[242]), (220802,[263]), (220803,[281]), (220804,[341]), (231901,[262,272])]
    return field(7,b''.join(fake_item(t,i+1,m) for i,(t,m) in enumerate(records))+val(2,1))


def character(code, rank, extra=b''):
    # Synthetic progression and a nested skill value deliberately unlike A.
    body = (val(2,code)+val(3,45)+val(4,5)+val(5,3)+field(9,val(1,4))+
            (b'' if rank is None else val(13,rank))+val(20,2)+val(20,3)+extra)
    return field(1,body)


def message(kind, body):
    return struct.pack('>II',8+len(body),kind)+body


def trailer():
    return b''.join(field(k,val(1,0)) for k in (8,9,10,11))


def login():
    return (weapon(210104,0)+sample()+trailer()+message(1200,character(1011,6))+
            message(4102,character(1011,2)+character(1021,0))+message(1177,b''))


def pcap_header(kind=1, order='<'):
    return struct.pack(order+'IHHIIII',0xa1b2c3d4,2,4,0,0,65535,kind)


def packet(body, seq, kind=1, order='<', dest=54321):
    link = {0:bytes(4), 1:bytes(12)+b'\x08\x00',113:bytes(16),276:bytes(20),101:b''}[kind]
    ip = bytearray(40)
    ip[0],ip[9],ip[32] = 69,6,80
    ip[12:20] = flow[0].packed+flow[1].packed
    struct.pack_into('!H',ip,2,40+len(body))
    struct.pack_into('!HHI',ip,20,34567,dest,seq)
    frame = link+ip+body
    return struct.pack(order+'IIII',0,0,len(frame),len(frame))+frame


def parse(body):
    return reader['read_parts']([body])


class CompanionTests(unittest.TestCase):
    def test_complete_and_only_complete(self):
        payload = sample()
        doc, patch = app['build'](parse(payload))
        self.assertEqual(len(doc['cards']),5)
        self.assertEqual(len(patch['party']),1)
        self.assertFalse(doc['coverage']['completeRosterVerified'])
        self.assertFalse(doc['coverage']['characterTotalsVerified'])
        self.assertEqual(doc['weapons'],[])
        self.assertEqual(doc['source'],'P5X-Companion')
        self.assertTrue(doc['coverage']['equippedWeaponsOnly'])
        for broken in (payload[:-1],payload+payload,bytes(4096),payload[:100],b'\x16\x03\x03'+bytes(4096)):
            with self.assertRaises(ValueError):
                parse(broken)
        self.assertNotIn('account', json.dumps(doc).lower())

    def test_equipped_profiles_and_zero_ranks(self):
        for stars,rank in ((5,0),(5,6),(4,4)):
            parsed = parse(weapon(210099+stars,rank)+sample())
            public,patch = app['build'](parsed)
            row = public['characters'][0]
            self.assertEqual((row['weaponStars'],row['weaponRefine']),(stars,rank))
            self.assertNotIn('awareness',row)
            self.assertNotIn('owned',row)
            self.assertEqual(public['summary']['equippedFiveStarRanks'],int(stars==5))
            self.assertNotIn('activeRefine',str(patch))
            row.update(awareness=0,owned=True)
            public['characters'].append(dict(code=1021,owned=True,slotKeys={},awareness=2))
            with tempfile.TemporaryDirectory() as td:
                path = Path(td)/'test.json'
                def read():
                    path.write_text(json.dumps(public),encoding='utf8')
                    return app['build'](app['read_input'](path))[0]
                restored = read()['characters']
                self.assertEqual(restored[0],row)
                self.assertEqual(restored[1]['awareness'],2)
                self.assertNotIn('weaponRefine',restored[1])
                for key,value in (('awareness',7),('awareness',True),('weaponStars',9),
                                  ('weaponRefine',-1),('weaponRefine','0'),('owned',1)):
                    old = row[key]
                    row[key]=value
                    with self.assertRaises(ValueError): read()
                    row[key]=old
        for prefix in (weapon(210104,0)+weapon(210103,2),weapon(210104,7),
                       weapon(210104,6,0),weapon(210105,0),weapon(210204,6)):
            row = app['build'](parse(prefix+sample()))[0]['characters'][0]
            self.assertNotIn('weaponRefine',row)
        # A previous export may identify the template but never recorded R.
        legacy = parse(sample())
        legacy['other']={'1011':210104}
        self.assertNotIn('weaponRefine',app['build'](legacy)[0]['characters'][0])

    def test_separate_roster_and_equipment(self):
        ranks = list(range(7))+[None]
        rows = b''.join(character(1011+10*i,v) for i,v in enumerate(ranks))
        prefix = weapon(210104,6)+weapon(210203,1,1021)+sample()
        data = parse(prefix+trailer()+message(4102,rows))
        inv,patch = app['build'](data)
        self.assertEqual(patch,app['build'](parse(prefix))[1])
        self.assertEqual(inv['summary']['knownAwareness'],7)
        self.assertFalse(inv['coverage']['completeRosterVerified'])
        self.assertEqual([r.get('awareness') for r in inv['characters']],ranks)
        self.assertTrue(all(r['owned'] for r in inv['characters']))
        self.assertEqual(data['profiles']['1011'],{'owned':True,'awareness':0,'weaponRefine':6})
        self.assertEqual(data['profiles']['1021'],{'owned':True,'awareness':1,'weaponRefine':1})
        self.assertEqual(inv['characters'][1]['weaponStars'],4)
        self.assertEqual(inv['weapons'],[
            dict(equipped_character_code=1011,template_code=210104,stars=5,refinement=6),
            dict(equipped_character_code=1021,template_code=210203,stars=4,refinement=1)])
        self.assertEqual(data['profiles']['1081'],{'owned':True})
        self.assertNotIn('otherEquipmentTemplate',data['profiles']['1031'])
        self.assertEqual(inv['characters'][2]['slotKeys'],{})
        self.assertEqual(set(data),{'cards','other','profiles','group_bytes'})

    def test_optional_roster_fails_closed(self):
        base = weapon(210104,0)+sample()
        good = character(1011,3)
        valid = message(4102,good)
        wrong_wire = character(1011,None,field(13,b'0'))
        broken = (good,valid, # no inventory boundary
                  trailer()+message(2000,valid),trailer()+message(4102,field(3,good)),
                  trailer()+valid[:-1],trailer()+valid+valid,
                  trailer()+struct.pack('>II',7,4102)+valid,
                  trailer()+message(4102,field(1,val(2,1011)+val(13,2))),
                  trailer()+message(4102,wrong_wire),
                  trailer()+message(4102,character(1011,0,val(13,1))),
                  trailer()+message(4102,good+character(1011,2)),
                  trailer()+message(4102,good+character(1021,7)),
                  trailer()+message(4102,good+character(999,5)))
        expected = parse(base)
        for suffix in broken:
            self.assertEqual(parse(base+suffix),expected)
        self.assertEqual(parse(login())['profiles']['1011']['awareness'],2)

    def test_roster_in_paired_files_and_csv(self):
        with tempfile.TemporaryDirectory() as td:
            folder,note = app['write_exports'](parse(login()),Path(td),['inventory','csv','simulator'])
            latest = app['paired_inventory'](folder)
            self.assertEqual(note['knownAwareness'],2)
            self.assertIn('2 with Awareness',app['archive_summary'](note))
            self.assertEqual(latest.read_bytes(),(folder/'Inventory.json').read_bytes())
            self.assertEqual(app['build'](app['read_input'](latest)),app['build'](parse(login())))
            with (folder/'Characters.csv').open(encoding='utf-8-sig',newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([(r['awareness'],r['weaponRefine']) for r in rows],[('2','0'),('0','')])
            self.assertNotIn('awareness',(folder/'Simulator-sets.json').read_text())

    def test_transport_parity(self):
        payload = login()
        expected = app['build'](parse(payload))
        for kind in (1,0,113,276,101):
            for order in ('<','>'):
                stream = unix['Incoming'](flow)
                first = packet(payload[:300],16384,kind,order)
                raw = (pcap_header(kind,order)+packet(bytes(16384),0,kind,order)+first+first+
                       packet(payload[300:],16684,kind,order))
                for start in range(0,len(raw),79):
                    stream.feed(raw[start:start+79])
                self.assertEqual(expected,app['build'](stream.finish(reader['read_parts'])))
                stream.clear()
                self.assertFalse(stream.bulk)
        if os.name == 'nt':
            obs, feed = reader['check_frames']()
            obs.counts.clear()
            obs.frames.clear()
            obs.nextseq = None
            feed(3,54321,0,bytes(16384))
            feed(3,54321,16384,payload)
            self.assertEqual(expected,app['build'](reader['read_parts'](obs.parts)))
            feed(3,54321,16384,bytes(len(payload)))
            self.assertEqual(obs.counts['fault'],1)
            obs.clear()

    def test_wrong_socket_fragment_gap_overlap_and_truncation(self):
        payload = sample()
        for invalid in (packet(b'a',16685), packet(b'a',16683), packet(bytes(300),16384),
                        packet(b'x',16684,dest=12345),packet(payload[300:],16684)[:-1]):
            stream = unix['Incoming'](flow)
            stream.feed(pcap_header()+packet(bytes(16384),0)+packet(payload[:300],16384))
            with self.assertRaises(ValueError):
                stream.feed(invalid)
                stream.finish(reader['read_parts'])
        stream = unix['Incoming'](flow)
        with self.assertRaises(ValueError):
            stream.feed(pcap_header()+struct.pack('<IIII',0,0,20,40))
        with self.assertRaises(ValueError):
            unix['Incoming'](flow).feed(pcap_header(65534))

    def test_exact_channel_and_restrictions(self):
        parse_channels = unix['parse_channels']
        raw = 'p5678\nn192.168.1.5:5367->1.1.1.1:12345\n'
        self.assertEqual(len(parse_channels(raw,5678)),1)
        self.assertFalse(parse_channels(raw.replace('12345','443'),5678))
        self.assertFalse(parse_channels(raw.replace('1.1.1.1','127.0.0.1'),5678))
        for invalid in (raw.replace('p5678','p123'),raw+raw.replace('5367','5368')):
            with self.assertRaises(ValueError):
                parse_channels(invalid,5678)
        command = unix['capture_command']('/usr/bin/dumpcap','any',flow,30)
        self.assertIn('-p',command)
        self.assertEqual(command[-2:],['-w','-'])
        self.assertEqual(command[command.index('-f')+1],
            'ip and tcp and src host 192.0.2.7 and dst host 192.0.2.9 and src port 34567 and dst port 54321')

    def test_cli_file_pairing_and_invalid_input_preserves_history(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            original = directory/'sample.json'
            original.write_text(json.dumps({'format':'p5x-local-card-snapshot/1',**parse(sample())}))
            command = [sys.executable,'-I','-S','-B',str(ROOT/'companion.py'),'--input',str(original),
                       '--out',root,'--formats','inventory','simulator','web','csv']
            result = subprocess.run(command,capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            snapshot = next(directory.glob('P5X-*'))
            latest = directory/'Companion latest'/'Inventory.json'
            self.assertEqual(app['paired_inventory'](snapshot), latest)
            self.assertEqual(app['SIMULATOR_URL'],'https://p5x-simulator.com/?cards=1')
            self.assertIn('Archive ready: 5 cards',result.stdout.decode(errors='replace'))
            content = latest.read_bytes()
            self.assertEqual((snapshot/'Inventory.json').read_bytes(),content)
            self.assertIn(b'"version":2',content)
            self.assertTrue((snapshot/'Simulator-sets.json').is_file())
            self.assertNotIn(b'/*SNAPSHOT*/null',(snapshot/'Inventory.html').read_bytes())
            self.assertTrue((snapshot/'Cards.csv').is_file())
            self.assertEqual(len(app['read_input'](latest)['cards']),5)
            app['write_exports'](app['read_input'](latest),directory,['inventory'])
            self.assertEqual(latest.read_bytes(),content)
            invalid=json.loads(content)
            invalid['characters'][0]['slotKeys']={}
            original.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(ValueError,'references disagree'):
                app['read_input'](original)
            invalid=json.loads(content)
            invalid['cards'][0]['main_stats'][0]['unit']='percent'
            original.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(ValueError,'units'):
                app['read_input'](original)
            original.write_text('{}')
            self.assertNotEqual(subprocess.run(command,capture_output=True,timeout=30).returncode,0)
            self.assertEqual(latest.read_bytes(),content)
            self.assertEqual(len(list(directory.glob('P5X-*'))),2)
            print('Synthetic Inventory.json SHA-256:',hashlib.sha256(content).hexdigest())

    def test_update_check(self):
        major,minor,patch = map(int,app['VERSION'].split('.'))
        newer = f'{major}.{minor+1}.0'
        def check(reply=None,error=None):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = reply
            with mock.patch('urllib.request.urlopen',return_value=response,side_effect=error) as fetch:
                result = app['newer_release']()
            self.assertEqual(fetch.call_args.args[0].full_url,app['LATEST_URL'])
            return result
        def tag(value):
            return json.dumps({'tag_name':value,'html_url':'https://example.invalid/'}).encode()
        self.assertEqual(check(tag('v'+newer)),newer)
        self.assertEqual(check(tag(f'v{major}.{minor+10}.0')),f'{major}.{minor+10}.0')
        self.assertEqual(check(tag(f'v{major+1}.0.0')),f'{major+1}.0.0')
        for same_or_older in (app['VERSION'],'0.6.0','0.0.1'):
            self.assertIsNone(check(tag('v'+same_or_older)))
        for bad in (tag(newer),tag(f'v{newer}-beta'),tag(f'v{newer}/../x'),tag(None),b'[]',b'{}',b'<html>',b''):
            self.assertIsNone(check(bad))
        self.assertIsNone(check(error=OSError('offline')))

    def test_update_download_matches_edition(self):
        base = 'https://github.com/echoscrip/P5X-Companion/releases/download/v9.8.7/'
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.dict(app['download_url'].__globals__,ROOT=Path(td)):
            with mock.patch.object(sys,'platform','win32'):
                self.assertEqual(app['download_url']('9.8.7'),base+'p5x-companion-pktmon-x64.exe')
                (Path(td)/'P5X Companion.cmd').touch()
                self.assertEqual(app['download_url']('9.8.7'),base+'P5X-Companion-Live.zip')
            with mock.patch.object(sys,'platform','darwin'):
                self.assertEqual(app['download_url']('9.8.7'),base+'P5X-Companion-Live.zip')

    def test_messages_fit_the_status_card(self):
        steps = {k:app['step_of'](v) for k,v in app['MESSAGES'].items()}
        self.assertEqual(steps,{'starting':0,'checking':0,'ready':1,'waiting-login':1,
                                'waiting-bulk':2,'receiving':2,'validating':2})
        for text in (*app['MESSAGES'].values(),*app['FAIL'].values()):
            title,detail = app['split_message'](text)
            self.assertTrue(title and detail and len(title)<46,text)
        self.assertEqual(app['split_message']('Python 3.14 needed. Use it.'),('Python 3.14 needed','Use it.'))
        self.assertEqual(app['split_message']('Starting capture… Wait.'),('Starting capture…','Wait.'))
        self.assertEqual(app['split_message']('Cancelled.'),('Cancelled',''))

    def test_window(self):
        # The real window with a synthetic file and login. No network, browser or capture.
        try:
            import tkinter as tk
            from tkinter import filedialog
            tk.Tk().destroy()
        except Exception as error:
            self.skipTest('No desktop: '+str(error))
        names = app['gui'].__globals__
        real,release = app['execute'],threading.Event()
        failures,opened = [],[]
        with tempfile.TemporaryDirectory() as td:
            source = Path(td)/'source.json'
            source.write_text(json.dumps(app['build'](parse(login()))[0]),encoding='utf8')
            def execute(opt,log,cancel):
                if opt.capture:
                    log(app['MESSAGES']['waiting-login'])
                    while not release.wait(.01):
                        app['ensure'](not cancel.is_set(),'Cancelled.')
                    raise ValueError(app['FAIL']['incomplete'])
                return real(opt,log,cancel)
            def drive(win,n=0):
                canvas = win.winfo_children()[0]
                def shown(text):
                    return any(canvas.type(i)=='text' and text in canvas.itemcget(i,'text') for i in canvas.find_all())
                def until(text):
                    end = time.monotonic()+10
                    while not shown(text):
                        self.assertLess(time.monotonic(),end,'Never showed: '+text)
                        win.update()
                        time.sleep(.01)
                def press(key):
                    x0,y0,x1,y1 = canvas.bbox(canvas.find_withtag('b:'+key)[0])
                    at = dict(x=int(x0+x1)//2,y=int(y0+y1)//2)
                    # Tk finds the item under the pointer from the last motion event.
                    canvas.event_generate('<Motion>',**at)
                    canvas.event_generate('<Button-1>',**at)
                    win.update()
                until('Version 9.9.9 is available')
                press('update-now')
                press('update-later')
                self.assertFalse(shown('9.9.9'))
                press('settings')
                until('Export formats')
                press('close')
                press('start')
                until('Log in to the game')
                press('cancel')
                until('Get to the title screen')
                press('start')
                until('Log in to the game')
                release.set()
                until('Capture interrupted')
                press('retry')
                press('open-file')
                until('Archive ready')
                press('simulator')
                win.destroy()
            with mock.patch.dict(names,execute=execute,newer_release=lambda: '9.9.9'), \
                    mock.patch.object(tk.Tk,'mainloop',drive), \
                    mock.patch.object(tk.Tk,'report_callback_exception',lambda *error: failures.append(error[1:])), \
                    mock.patch.object(filedialog,'askopenfilename',lambda **_: str(source)), \
                    mock.patch('webbrowser.open_new_tab',lambda url: opened.append(url) or True):
                app['gui'](Path(td)/'Exports')
            self.assertEqual(failures,[])
            self.assertEqual(opened,[app['download_url']('9.9.9'),app['SIMULATOR_URL']])
            self.assertTrue((Path(td)/'Exports'/'Companion latest'/'Inventory.json').is_file())

    def test_no_wait_or_capture_on_cancel(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ValueError):
            app['wait_for_client'](lambda _: None,cancel,lambda: True)

    @unittest.skipUnless(sys.platform in ('linux','darwin'),'Unix-only pipe transport')
    def test_unix_pipe_with_synthetic_login(self):
        # A real unprivileged pipe and selector, but no dumpcap or capture capability.
        class Child:
            def __init__(self):
                r,w=os.pipe()
                self.stdout=os.fdopen(r,'rb',buffering=0)
                self.writer=os.fdopen(w,'wb',buffering=0)
                self.data=pcap_header()+packet(bytes(16384),0)+packet(login(),16384)
                self.thread=threading.Thread(target=lambda: self.writer.write(self.data))
                self.thread.start()
            def poll(self):return None
            def terminate(self):self.thread.join(2);self.writer.close()
            def wait(self,timeout):return 0

        args=[]
        def fake(command,**kwargs):
            args.append(command)
            self.assertEqual(kwargs['stdout'],subprocess.PIPE)
            return Child()
        messages=[]
        with mock.patch.dict(unix['read_flow'].__globals__,interface_for=lambda _:'test'), \
                mock.patch.object(subprocess,'Popen',side_effect=fake):
            result=unix['read_flow']('dumpcap',flow,lambda:True,time.monotonic()+10,
                                     messages.append,threading.Event(),reader['read_parts'])
            self.assertEqual(app['build'](result),app['build'](parse(login())))
            self.assertEqual(len(args),1)
            self.assertEqual(args[0][-2:],['-w','-'])
            cancel=threading.Event()
            cancel.set()
            with self.assertRaises(ValueError):
                unix['read_flow']('dumpcap',flow,lambda:True,time.monotonic()+10,
                                  messages.append,cancel,reader['read_parts'])
            self.assertEqual(len(args),1)

    @unittest.skipUnless(sys.platform in ('linux','darwin'),'Unix-only process ownership checks')
    def test_real_local_socket_metadata(self):
        # Query only our current test process and loopback. Production rejects loopback.
        if not (Path('/usr/bin/lsof').exists() or Path('/usr/sbin/lsof').exists()):
            self.skipTest('lsof not installed')
        pid = os.getpid()
        name = unix['query']('ps','-p',str(pid),'-o','comm=').strip().split('/')[-1].casefold()
        with mock.patch.dict(unix['identity'].__globals__,GAME_NAMES={name}):
            self.assertIn(pid,unix['clients']())
            identity = unix['identity'](pid)
            with socket.socket() as server:
                server.bind(('127.0.0.1',0))
                server.listen(1)
                with socket.create_connection(server.getsockname(),timeout=2) as client, server.accept()[0]:
                    text = unix['query']('lsof','-nP','-a','-p',str(pid),'-i4TCP','-sTCP:ESTABLISHED','-Fpn')
                    self.assertIn('127.0.0.1:',text)
                    self.assertFalse(unix['channels'](pid,identity))


if __name__ == '__main__':
    unittest.main(verbosity=2)
