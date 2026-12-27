"""Bounded, one-shot P5X card reader. Elevated mode produces no files.
The same in-memory record validator is used for offline replay. No packet injection,
process memory, credentials, identifying strings or game control are used.
"""
import csv
import ctypes as c
import hashlib
import io
import json
import math
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

class Blob(c.Structure):
    _fields_=[('size',c.c_uint32),('data',c.c_void_p)]
def unseal(raw):
    check(1<len(raw)<12000000,'Protected sample size out of bounds')
    protected=c.create_string_buffer(raw)
    src=Blob(len(raw),c.addressof(protected))
    dst=Blob()
    win=c.WinDLL(r'C:\Windows\System32\crypt32.dll')
    fn=win.CryptUnprotectData
    fn.argtypes=[c.c_void_p]*5+[c.c_uint32,c.c_void_p]
    fn.restype=c.c_int
    if not fn(c.byref(src),None,None,None,None,1,c.byref(dst)):
        raise OSError('Windows could not open the protected sample for this account.')
    try:
        if not 4<dst.size<12000000:raise ValueError('Sample has unexpected length')
        plain=bytearray(c.string_at(dst.data,dst.size))
    finally:
        c.memset(dst.data,0,dst.size)
        c.WinDLL(r'C:\Windows\System32\kernel32.dll').LocalFree(c.c_void_p(dst.data))
    if plain[:4] not in (b'P5X1',b'P5X2'):raise ValueError('Unexpected local sample type')
    return plain

def vint(buf,i,end):
    n=0
    for shift in range(0,70,7):
        if i>=end:raise ValueError('missing integer')
        t=buf[i];i+=1
        n|=(t & 127)<<shift
        if t<128:
            if (not t and shift) or n>18446744073709551615:raise ValueError('non-minimal or overflow')
            return n,i
    raise ValueError('overflow')

def one(buf,i,end):
    key,i=vint(buf,i,end)
    f,w=key>>3,key&7
    if not 1<=f<=4096:raise ValueError('field number')
    if w==0:
        value,i=vint(buf,i,end)
    elif w in (1,5):
        n=4 if w==5 else 8
        if i+n>end:raise ValueError('short fixed data')
        value=struct.unpack_from('<f' if w==5 else '<d',buf,i)[0]
        i+=n
    elif w==2:
        n,i=vint(buf,i,end)
        if i+n>end:raise ValueError('bad length')
        value=(i,i+n)
        i+=n
    else:raise ValueError('unsupported')
    return f,w,value,i

def fields(buf,left,right):
    out=[]
    while left<right:
        f,w,value,left=one(buf,left,right)
        out.append((f,w,value))
        if len(out)>150:raise ValueError('non-record')
    return out

def shape(row):
    return tuple((f,w) for f,w,v in row)

SLOTS=('Space','Sun','Moon','Star','Sky')
# Names are display hypotheses. Codes and original single-precision values are authoritative for this file.
LABELS={
    242: 'HP', 243: 'HP %', 262: 'ATK', 263: 'ATK %', 272: 'DEF', 273: 'DEF %',
    281: 'Crit Rate', 291: 'Crit Mult.', 301: 'Ailment Accuracy', 341: 'Speed',
    361: 'SP Recovery', 371: 'Pierce Rate', 411: 'Damage Mult.', 671: 'Healing Effect'
}
FLAT={242,262,272,341}
VALID_MAIN=({262,272}, {242}, {243,263,273,411,671}, {243,263,273,281,291,301}, {243,263,273,341,361})
ITEM=tuple((i,0) for i in range(1,10))+((12,2),(15,0))
WEAPON=tuple((i,0) for i in range(1,10))+((10,2),(15,0))
ATTACHMENT=((1,0),(2,0),(3,0),(4,0),(8,0),(9,0))
DIR=Path(__file__).resolve().parent

def check(condition, what):
    if not condition: raise ValueError(what)

def scalar(row):
    return {key:v for key,w,v in row if w==0}

def contiguous(sample):
    """Rejoin only consecutively numbered chunks; a missing segment must never join two records."""
    check(sample[:4]==b'P5X1','Local sample marker missing')
    pos=4
    parts=[]
    while pos<len(sample):
        check(pos+3<=len(sample),'Partial chunk header')
        gap,size=struct.unpack_from('<BH',sample,pos)
        pos+=3
        check(gap in (0,1) and 1024<=size<=9000 and pos+size<=len(sample),'Invalid chunk')
        if gap:parts.append(bytearray())
        check(bool(parts),'Initial gap marker missing')
        parts[-1].extend(sample[pos:pos+size])
        pos+=size
    check(bool(parts),'Empty sample')
    return parts

def stat(buf,lim,is_sub):
    r=fields(buf,*lim)
    check(shape(r)==(((1,0),(2,5),(3,0)) if is_sub else ((1,0),(2,5))),'Unexpected stat shape')
    code,val=r[0][2],r[1][2]
    check(code in LABELS and math.isfinite(val) and 0<val<5000,'Unrecognized stat')
    scale=1 if code in FLAT else 100
    out={'stat_code':code,'label_inferred':LABELS[code],'raw_f32':val,
         'value':round(val*scale,4),'unit':'flat' if code in FLAT else 'percent'}
    if is_sub:
        check(0<=r[2][2]<=5,'Substat counter out of range')
        out['upgrade_count_inferred']=r[2][2]
    return out

def card(buf,lim):
    record=fields(buf,*lim)
    check(shape(record)==ITEM,'Not a recognized item')
    meta=scalar(record)
    typ=meta[1]
    space=typ//10000==23
    check((space or typ//10000==22) and meta[2]==1 and meta[3]>0,'Not an owned Revelation Card')
    slot=0 if space else typ%10
    check(space or 1<=slot<=4,'Unknown slot')
    details=fields(buf,*record[9][2])
    nw=2 if space else 1
    ns=sum(k==4 for k,w,v in details)
    check(ns in (3,4),'Unexpected substat count')
    expected=((1,0),(2,0))+((3,2),)*nw+((4,2),)*ns+((6,0),(7,0),(8,0),(9,0))
    check(shape(details)==expected,'Wrong detail layout')
    d=scalar(details)
    level,owner=d[2],d[7]
    check(0<=level<=25 and (not owner or 1000<=owner<2000),'Level or owner out of range')
    check(d[6] in (0,1) and meta[5] in (0,1),'Flag out of range')
    m=[stat(buf,v,False) for k,w,v in details if k==3]
    s=[stat(buf,v,True) for k,w,v in details if k==4]
    check(all(x['stat_code'] in VALID_MAIN[slot] for x in m),'Main stat inconsistent with slot')
    check(len(set(x['stat_code'] for x in m+s))==len(m+s),'Duplicate stat')
    rolls=sum(x['upgrade_count_inferred'] for x in s)
    check((level<5 or ns==4) and rolls in (level//5-1,level//5),'Upgrade counters disagree with level')
    # Use a stable local surrogate, not the original game instance number or acquisition time.
    ref='rc_'+hashlib.sha256(b'local-P5X-card-v1:'+struct.pack('<Q',meta[3])).hexdigest()[:24]
    return {'card_key':ref,'template_code':typ,'set_code_inferred':typ//100,
            'slot_inferred':SLOTS[slot],'level':level,'equipped_character_code':owner or None,
            'main_stats':m,'substats':s,'uninterpreted_flags':{'outer_5':meta[5],'detail_6':d[6]}}

def group(buf,limits):
    left,right=limits
    result=[]
    while left<right and buf[left]==10:
        f,w,inside,left=one(buf,left,right)
        check(f==1 and w==2 and 40<=inside[1]-inside[0]<=320,'Bad list item')
        result.append(card(buf,inside))
    check(len(result)>0 and left<right,'Unterminated group')
    f,w,value,left=one(buf,left,right)
    check((f,w,value,left)==(2,0,1,right),'Unexpected group ending')
    check(len(set(r['card_key'] for r in result))==len(result),'Duplicate card key')
    slots=[(r['equipped_character_code'],r['slot_inferred']) for r in result if r['equipped_character_code']]
    check(len(slots)==len(set(slots)),'Owner assigned the same slot twice')
    return result

def find_group(parts):
    hits=[]
    for buf in parts:
        for m in re.finditer(b'\x3a',buf):
            try:
                f,w,v,end=one(buf,m.start(),len(buf))
                if f!=7 or w!=2 or v[1]-v[0]<40 or buf[v[0]]!=10:continue
                if buf[v[1]-2:v[1]]!=b'\x10\x01':continue
                items=group(buf,v)
                hits.append((buf,m.start(),v,items))
            except ValueError:continue
    check(len(hits)==1,'No single complete, validated card list. Nothing exported.')
    return hits[0]

def corroborate(buf,cut):
    # A partial, separate equipment block immediately upstream contains matching wearer codes.
    # Keep only validated template/owner relations. It is NOT a character or weapon census.
    matched={}
    ranks={}
    conflicts=set()
    for m in re.compile(rb'\x0a(?=[\x20-\x7f]\x08)').finditer(buf,0,cut):
        try:
            f,w,lim,j=one(buf,m.start(),cut)
            row=fields(buf,*lim)
            if shape(row)!=WEAPON:continue
            outer=scalar(row)
            typ=outer[1]
            if not 200000<=typ<220000:continue
            item=fields(buf,*row[9][2])
            if shape(item)!=ATTACHMENT:continue
            detail=scalar(item)
            owner=detail[9]
            if not owner:continue
            if not 1000<=owner<2000:continue
            expected=210000+((owner-1000)//10)*100+((owner%10)-1)*10
            if 1<=typ-expected<=5:
                # Keep only a single equipped item per character. Do not let
                # a duplicate or unsupported variant invent a rank.
                if owner in matched:conflicts.add(owner)
                matched[owner]=typ
                if typ-expected in (3,4) and 0<=detail[4]<=6:
                    ranks[owner]={'weaponRefine':detail[4]}
        except ValueError:continue
    for owner in conflicts:
        matched.pop(owner,None)
        ranks.pop(owner,None)
    return matched,ranks


def roster_rows(buf,left,right):
    # Only the character table, never a reference in a reward list or an
    # equipment record. Validate the row independently of the number owned.
    result={}
    while left<right:
        tag,wire,span,left=one(buf,left,right)
        if tag!=1:continue
        check(wire==2 and len(result)<1000,'Invalid roster entry')
        row=fields(buf,*span)
        # Card/weapon owners may have no matching row. Missing is not A0.
        values={}
        for k,w,value in row:
            if k not in (2,3,4,5,9,13):continue
            check(k not in values and w==(2 if k==9 else 0),'Ambiguous roster field')
            values[k]=value
        check(all(k in values for k in (2,3,4,5,9)),'Incomplete character row')
        code=values[2]
        check(1000<=code<2000 and code not in result,'Invalid or duplicate character')
        check(1<=values[3]<=100 and values[4] in (5,6) and values[5]<=10,
              'Unrecognized character progression')
        check(values[9][0]<values[9][1],'Missing skill group')
        check(13 not in values or values[13]<=6,'Invalid Awareness')
        result[code]=values.get(13)
    return result


def observed_roster(buf,pos):
    # The validated card group is field 7. Follow the inventory terminator
    # to the next message boundary; do not search arbitrary bytes for a rank.
    end=len(buf)
    found=None
    try:
        for expected in (8,9,10,11):
            k,w,_,pos=one(buf,pos,end)
            if k!=expected or w!=2:return {}
        while pos<end:
            if pos+8>end:return {}
            size,kind=struct.unpack_from('>II',buf,pos)
            if size<8 or size>end-pos or not 1<=kind<=65535:return {}
            if kind==4102:
                if found is not None:return {}
                found=roster_rows(buf,pos+8,pos+size)
            pos+=size
    except ValueError:
        # An older snapshot can end before this optional table. Preserve its
        # validated cards and independent weapon evidence, not a partial roster.
        return {}
    return found or {}


def read_parts(chunks):
    buf,offset,lim,items=find_group(chunks)
    other,ranks=corroborate(buf,offset)
    for code,awareness in observed_roster(buf,lim[1]).items():
        member=ranks.setdefault(code,{})
        member['owned']=True
        if awareness is not None:member['awareness']=awareness
    return {'cards':items,'other':{str(k):v for k,v in other.items()},
            'profiles':{str(k):v for k,v in ranks.items()},'group_bytes':lim[1]-lim[0]}

def load_protected(raw):
    buf=unseal(raw)
    chunks=[]
    try:
        if buf[:4]==b'P5X2':
            return json.loads(buf[4:])
        chunks=contiguous(buf)
        return read_parts(chunks)
    finally:
        for part in chunks:part[:]=bytes(len(part))
        buf[:]=bytes(len(buf))

def seal_snapshot(result):
    # Share only the validated numeric inventory, not a copy of the login payload.
    normalized=json.dumps(result,separators=(',',':'),allow_nan=False).encode('ascii')
    check(len(normalized)<11000000,'Inventory too large')
    return protect(b'P5X2'+normalized)

import ipaddress
import mmap
import os
import re
import struct
import sys
import time
from collections import Counter
from pathlib import Path

# Windows remains a single signed-interpreter, hash-pinned helper. On
# other systems only the numeric parser above is initialized.
if sys.platform=='win32':
    GAME = 0

    WIN = r'C:\Windows\System32'
    api = c.WinDLL(WIN + r'\PktMonApi.dll')
    iphlp = c.WinDLL(WIN + r'\iphlpapi.dll')
    kernel = c.WinDLL(WIN + r'\kernel32.dll')
    P = c.c_void_p
    D = c.c_uint32
    WORD = c.c_uint16
    BYTE = c.c_uint8
    SIZE = c.c_size_t
    ref = c.byref
    class Header(c.Structure):
        _fields_ = [('data', P),('total',D),('meta',D),('off',D),('length',D),('lostWrite',D),('lostRead',D)]
    class Stream(c.Structure):
        _fields_ = [('context',P),('event',P),('data',P),('multiple',WORD),('truncate',WORD)]
    class Address(c.Union):
        _fields_ = [('ip4',BYTE*4),('ip6',c.c_uint64*2)]
    class Constraint(c.Structure):
        _fields_ = [('name',c.c_wchar*64),('present',D),('mac',BYTE*12),('vlan',WORD),('ether',WORD),
            ('dscp',WORD),('proto',BYTE),('src',Address),('dst',Address),('prefix',BYTE*2),
            ('srcPort',WORD),('dstPort',WORD),('flags',BYTE),('encap',D),('vx',WORD),('packets',c.c_uint64),('size',c.c_uint64)]

    def function(module,name,restype,*args):
        fn = getattr(module,name)
        fn.restype, fn.argtypes = restype, args
        return fn
    open_proc=function(kernel,'OpenProcess',P,D,D,D)
    close_proc=function(kernel,'CloseHandle',D,P)
    get_name=function(kernel,'QueryFullProcessImageNameW',D,P,D,c.c_wchar_p,P)
    check_proc=function(kernel,'WaitForSingleObject',D,P,D)
    tcp_table=function(iphlp,'GetExtendedTcpTable',D,P,P,D,D,D,D)
    def check_client():
        h=open_proc(0x101000,0,GAME)
        if not h: raise ValueError('client')
        name=c.create_unicode_buffer(1024)
        if not get_name(h,0,name,ref(D(1024))) or not name.value.casefold().endswith(r'\p5xgoogle_en\client\pc\p5x.exe'):
            close_proc(h)
            raise ValueError('wrong game client')
        return h
    def game_channels():
        # Only established IPv4 sockets of this process, excluding web, launcher and local connections.
        table=c.create_string_buffer(262144)
        n=D(c.sizeof(table))
        if tcp_table(table,ref(n),0,2,5,0): raise RuntimeError('tcp table')
        channels=set()
        for i in range(struct.unpack_from('<I',table)[0]):
            state,local,lp,remote,rp,pid=struct.unpack_from('<I4s4s4s4sI',table,4+i*24)
            if pid!=GAME or state!=5 or local==remote or not ipaddress.IPv4Address(remote).is_global:continue
            srcport=int.from_bytes(rp[:2],'big')
            if srcport in (0,53,80,443,8080,8443):continue
            channels.add((remote,local,srcport,int.from_bytes(lp[:2],'big')))
        return channels

    def constraint(peer):
        src,dst,port=peer
        item=Constraint()
        item.name='P5X-inventory-only'
        item.present=(1<<5)|(1<<6)|(1<<7)|(1<<11)
        item.proto=6
        item.src.ip4[:]=src
        item.dst.ip4[:]=dst
        item.srcPort=port
        return item
    def pm(name,*args):
        return function(api,'PacketMonitor'+name,c.c_int32,*args)
    initialize=pm('Initialize',D,P,P)
    create=pm('CreateLiveSession',P,c.c_wchar_p,P)
    enum=pm('EnumDataSources',P,D,BYTE,SIZE,P,P)
    addnic=pm('AddSingleDataSourceToSession',P,P)
    addfilter=pm('AddCaptureConstraint',P,P)
    newstream=pm('CreateRealtimeStream',P,P,P)
    attach=pm('AttachOutputToSession',P,P)
    activate=pm('SetSessionActive',P,BYTE)
    close_stream=function(api,'PacketMonitorCloseRealtimeStream',None,P)
    close_session=function(api,'PacketMonitorCloseSessionHandle',None,P)
    uninit=function(api,'PacketMonitorUninitialize',None,P)
    def ensure(hr):
        if hr<0:raise OSError(hr&0xffffffff,'PktMon')

    def protect(data):
        src=c.create_string_buffer(bytes(data))
        a=Blob(len(data),c.addressof(src))
        out=Blob()
        cp=c.WinDLL(WIN+r'\crypt32.dll')
        protect_blob=function(cp,'CryptProtectData',D,P,c.c_wchar_p,P,P,P,D,P)
        if not protect_blob(ref(a),'P5X inbound bulk sample',None,None,None,1,ref(out)):raise ValueError('sealing')
        try:return c.string_at(out.data,out.size)
        finally:
            c.memset(c.addressof(src),0,len(data))
            function(kernel,'LocalFree',P,P)(out.data)

    MAX_VOLUME=6*1024*1024
    class Totals:
        def __init__(self,channel):
            self.peer=channel[:3]
            self.ports={channel[3]}
            self.counts=Counter()
            self.frames={}
            self.parts=[]
            self.nextseq=None
            self.first=time.monotonic()
            self.lastbulk=self.first
        def update_ports(self):
            self.ports.intersection_update(ch[3] for ch in game_channels() if ch[:3]==self.peer)
        def clear(self):
            for part in self.parts:part[:]=bytes(len(part))
            self.parts.clear()
        def account(self,port,seq,size,ptr):
            self.counts['segments']+=1
            self.counts['inbound']+=size
            # Skip the opening handshake. Preserve TCP gaps instead of concatenating unrelated pieces.
            if self.counts['inbound']>MAX_VOLUME or self.counts['inbound']-size<16384:return
            if size<256 and not self.parts:return
            if not self.parts or self.nextseq!=seq:self.parts.append(bytearray())
            self.parts[-1].extend(c.string_at(ptr,size))
            self.nextseq=(seq+size)&0xffffffff
            self.counts['buffered']+=size
            self.lastbulk=time.monotonic()
        def process(self,h):
            self.counts['events']+=1
            self.counts['lost']=max(self.counts['lost'],h.lostWrite+h.lostRead)
            if not h.data or h.total>131072 or h.meta+16>h.total or h.off+h.length>h.total or h.length<40:return
            direction,kind=struct.unpack('<HH',c.string_at(h.data+h.meta+12,4))
            # Windows can report Ethernet, Wi-Fi or plain IP on the same adapter.
            # Match both addresses on the INBOUND IPv4 header; never inspect outgoing data.
            self.counts['link']=kind
            if direction not in (1,3,5):return
            self.counts['rxFrames']+=1
            ptr=h.data+h.off
            self.counts['frameSize']=h.length
            target=self.peer[0]+self.peer[1]
            # Search only within the bounded link-layer prefix. 802.11 can have 4 addresses, QoS, SNAP and alignment padding.
            for off in [14,0,18,32,34,36,38,40,42,44,46,48,50,52]+list(range(0,min(100,h.length-39))):
                if off+40>h.length or c.c_ubyte.from_address(ptr+off).value>>4!=4:continue
                if c.string_at(ptr+off+12,8)!=target:continue
                ip=c.string_at(ptr+off,20)
                if ip[9]==6 and not (int.from_bytes(ip[6:8],'big')&0x3fff):break
            else:return
            self.counts['ipv4']+=1
            self.counts['prefix']=off
            ih=(ip[0]&15)*4
            if ih<20 or off+ih+20>h.length:return
            tcp=c.string_at(ptr+off+ih,20)
            remote_port,local_port,seq=struct.unpack_from('!HHI',tcp)
            if remote_port!=self.peer[2]:return
            self.counts['service']+=1
            if local_port not in self.ports:return
            self.counts['bound']+=1
            th=(tcp[12]>>4)*4
            length=int.from_bytes(ip[2:4],'big')
            if th<20 or length<=ih+th:return
            if length+off>h.length:
                self.counts['truncated']+=1
                return
            size=length-ih-th
            fk=(local_port,seq,size)
            if len(self.frames)>20000:raise RuntimeError('limit')
            # Compare retransmissions without keeping duplicate bodies.
            digest=hashlib.blake2s(c.string_at(ptr+off+ih+th,size),digest_size=16).digest()
            if fk in self.frames:
                if self.frames[fk]!=digest:self.counts['fault']+=1
                return
            self.frames[fk]=digest
            self.account(local_port,seq,size,ptr+off+ih+th)


    def check_frames():
        assert c.sizeof(P)==8 and c.sizeof(Constraint)==216 and Constraint.src.offset==152
        assert c.sizeof(Stream)==32 and c.sizeof(Header)==32
        fake=Totals((b'\xc0\x00\x02\x07',b'\xc0\x00\x02\x09',34567,54321))
        fake.update_ports=lambda:None
        def make_test(direction,port,num,payload,prefix=0):
            ip=bytearray(20); ip[0]=69; ip[9]=6
            ip[12:16],ip[16:20]=fake.peer[:2]
            struct.pack_into('!H',ip,2,len(payload)+40)
            tcp=bytearray(20)
            struct.pack_into('!HHI',tcp,0,34567,port,num)
            tcp[12]=80
            metadata=bytearray(48)
            struct.pack_into('<HH',metadata,12,direction,2 if prefix else 3)
            buf=c.create_string_buffer(bytes(metadata+bytearray(prefix)+ip+tcp+payload))
            fake.process(Header(c.addressof(buf),c.sizeof(buf),0,48,prefix+len(payload)+40,0,0))
        fake.counts['inbound']=17000
        for direction,port in ((4,54321),(3,40000)):
            make_test(direction,port,1,bytes(1040),34)
        assert not fake.parts
        make_test(3,54321,1,b'a'*1040,34)
        make_test(3,54321,1,b'a'*1040,34)
        make_test(3,54321,1041,b'b'*1040)
        make_test(3,54321,2100,b'c'*1040)
        assert list(map(len,fake.parts))==[2080,1040]
        assert not fake.counts['fault']
        fake.clear()
        return fake,make_test

    def message(mem,status):
        mem[:256]=status.encode('ascii')[:255].ljust(256,b'\0')
    def cancelled(mem,h):
        return mem[2048:2049]!=b'?' or check_proc(h,0)!=258
    def watch_channel(api_handle,adapters,flow,mem,game,deadline,baseline):
        """Only process payload for this game's verified, live local+remote socket."""
        obs=Totals(flow)
        if baseline:obs.account=lambda *args:obs.counts.update(segments=1)
        @c.WINFUNCTYPE(None,P,c.POINTER(Header))
        def receive(ctx,record):
            try:
                if record:obs.process(record.contents)
            except BaseException:
                obs.counts['fault']+=1
        session=P(); stream=P(); active=False
        result=None
        try:
            ensure(create(api_handle,'P5X-Companion-'+str(os.getpid()),ref(session)))
            rule=constraint(flow[:3])
            ensure(addfilter(session,ref(rule)))
            for addr in adapters:ensure(addnic(session,addr))
            config=Stream(None,None,c.cast(receive,P),10,9000)
            ensure(newstream(api_handle,ref(config),ref(stream)))
            ensure(attach(session,stream))
            ensure(activate(session,1))
            active=True
            while time.monotonic()<deadline and not cancelled(mem,game):
                now=time.monotonic()
                channels=game_channels()
                if not baseline and obs.counts['buffered'] and channels!={flow}:raise ValueError('incomplete')
                if flow not in channels or (not baseline and len(channels)>1):
                    obs.ports.clear()
                    break
                if obs.counts['fault'] or obs.counts['inbound']>MAX_VOLUME:
                    raise ValueError('observer-error')
                if baseline:
                    message(mem,'ready' if obs.counts['segments'] else 'checking')
                    if not obs.counts['segments'] and now-obs.first>43:raise ValueError('no-baseline')
                else:
                    message(mem,'receiving' if obs.counts['buffered'] else 'waiting-bulk')
                    if obs.counts['buffered'] and now-obs.lastbulk>2.0:
                        # Wait for a quiet interval and close the session before doing any decoding.
                        if obs.counts['buffered']>=65536 or now-obs.first>24:
                            break
                time.sleep(.025)
            if cancelled(mem,game):raise ValueError('stopped')
        finally:
            if active:activate(session,0)
            if stream:close_stream(stream)
            if session:close_session(session)
        try:
            if time.monotonic()>=deadline:raise ValueError('timed-out')
            if baseline or not obs.parts:return None
            if len(obs.parts)!=1 or obs.counts['lost'] or obs.counts['truncated'] or obs.counts['fault']:
                raise ValueError('incomplete')
            message(mem,'validating')
            try:
                result=read_parts(obs.parts)
            except ValueError:
                if obs.counts['buffered']>=262144:raise ValueError('no-list')
                return None
            return seal_snapshot(result)
        finally:obs.clear()

    def run(mem,mode):
        game=None;h=P()
        outcome='failed'
        try:
            check_frames()
            game=check_client()
            step='initialize'
            ensure(initialize(0x10000,None,ref(h)))
            step='adapters'
            buf=c.create_string_buffer(1024*1024)
            needed=SIZE()
            ensure(enum(h,1,0,c.sizeof(buf),ref(needed),buf))
            count=D.from_buffer(buf).value
            if not 0<count<=128:raise ValueError('sources')
            nics=[P.from_buffer(buf,8+i*8).value for i in range(count)]
            if not all(addr and c.addressof(buf)<=addr<c.addressof(buf)+c.sizeof(buf) and D.from_address(addr).value==1 for addr in nics): raise ValueError('source pointers')
            deadline=time.monotonic()+360
            initial=game_channels()
            if len(initial)>1:raise ValueError('ambiguous')
            if mode=='ingame':
                if len(initial)!=1:raise ValueError('not-ingame')
                watch_channel(h,nics,next(iter(initial)),mem,game,deadline,True)
            elif initial:
                raise ValueError('not-at-title')
            # The first title-screen connection can be a short preliminary service.
            # Re-evaluate after a close; do not widen the filter or combine flows.
            tried=set(initial)
            while time.monotonic()<deadline and len(tried)<9:
                if cancelled(mem,game):raise ValueError('stopped')
                message(mem,'waiting-login')
                current=game_channels()
                eligible=current-tried
                if len(eligible)==1:
                    flow=next(iter(eligible))
                    tried.add(flow)
                    data=watch_channel(h,nics,flow,mem,game,deadline,False)
                    if data is not None:
                        if cancelled(mem,game):raise ValueError('stopped')
                        check(len(data)<12000000,'capacity')
                        mem[4096:4096+len(data)]=data
                        mem[2052:2056]=struct.pack('<I',len(data))
                        outcome='complete'
                        break
                    if game_channels()=={flow}:raise ValueError('no-list')
                time.sleep(.012)
            else:outcome='timed-out'
        except ValueError as exc:
            outcome=str(exc) if str(exc) in {'observer-error','stopped','incomplete','no-list','no-baseline','ambiguous','not-ingame','not-at-title','capacity','client','wrong game client'} else 'validation-error'
        except OSError as exc:
            outcome='windows-'+str(getattr(exc,'errno',0) or 0)
        except Exception:
            outcome='failed'
        finally:
            if h:uninit(h)
            if game:close_proc(game)
            message(mem,'END-'+outcome)

    if __name__=='__main__':
        if len(sys.argv)==2 and sys.argv[1]=='--selftest':
            check_frames()
            print('Inbound direction, socket, duplicate and gap checks passed.')
        elif (len(sys.argv)==4 and re.fullmatch('P5XCards[a-f0-9]{32}',sys.argv[1])
              and re.fullmatch('[1-9][0-9]{0,8}',sys.argv[2]) and sys.argv[3] in ('ingame','title')):
            GAME=int(sys.argv[2])
            with mmap.mmap(-1,12582912,tagname=sys.argv[1]) as ipc:
                if ipc[2048:2049]==b'?':
                    message(ipc,'starting')
                    run(ipc,sys.argv[3])
        else:print('Use P5X Companion.cmd to export a saved inventory or start a one-shot read.')
