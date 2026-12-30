"""P5X Companion: offline inventory export or explicit one-login capture."""
import argparse
import csv
import datetime
import hashlib
import io
import json
import math
import mmap
import os
from pathlib import Path
import queue
import re
import runpy
import secrets
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict

ROOT=Path(__file__).resolve().parent
SIMULATOR_URL='https://p5x-simulator.com/?cards=1'
# Release tags are 'v'+VERSION. Bump this and Launcher.cs together (package.py compares them).
VERSION='0.7.0'
LATEST_URL='https://api.github.com/repos/echoscrip/P5X-Companion/releases/latest'
RELEASES_URL='https://github.com/echoscrip/P5X-Companion/releases'

def paired_inventory(snapshot):
    return snapshot.parent/'Companion latest'/'Inventory.json'

READER=ROOT/'reader.py'
SHA='8FE28422181951D3E3327141385250703365F4AF9C51F0DDA043CC249A4B3F85'
def ensure(ok,error):
    if not ok: raise ValueError(error)
def read_checked(path,limit):
    ensure(path.is_file() and 0<path.stat().st_size<=limit,'File is absent, empty or too large.')
    with path.open('rb') as stream:data=stream.read(limit+1)
    ensure(0<len(data)<=limit,'File size changed.')
    return data
ensure(hashlib.sha256(read_checked(READER,100000)).hexdigest().upper()==SHA,'Reader changed. Use an intact copy of the tool.')
core=runpy.run_path(str(READER))
if sys.platform!='win32': unix=runpy.run_path(str(ROOT/'capture_unix.py'))
CAT=json.loads(read_checked(ROOT/'catalog.json',200000))
SLOTS=core['SLOTS']
LABELS=core['LABELS']
FLAT=core['FLAT']
VALID_MAIN=core['VALID_MAIN']
FORMATS=('simulator','inventory','web','csv')+(('protected',) if sys.platform=='win32' else ())
DEFAULT_FORMATS=('simulator','inventory','web','csv')
STATS={242:'hpFlat',243:'hpPercent',262:'attackFlat',263:'attackPercent',272:'defenseFlat',
       273:'defensePercent',281:'critRate',291:'critMult',301:'ailmentAccuracy',341:'speed',
       361:'spRecovery',371:'pierceRate',411:'damageMult',671:'healingEffect'}

def keyinfo(id):
    return CAT['characters'].get(str(id),{'name':None,'characterId':None,'alias':None})
def setinfo(id):
    return CAT['sets'].get(str(id),{'name':None,'match':'unmapped'})

def rank_fields(row,code,template):
    # Optional v2 extension. An explicit zero is meaningful; absence is not.
    out={}
    if 'owned' in row:
        ensure(type(row['owned']) is bool,'Invalid ownership indicator.')
        out['owned']=row['owned']
    if row.get('awareness') is not None:
        a=row['awareness']
        ensure(type(a) is int and 0<=a<=6,'Invalid Awareness.')
        out['awareness']=a
    if template is not None:
        base=210000+((code-1000)//10)*100+(code%10-1)*10
        variant=template-base
        if variant in (3,4):
            out['weaponStars']=variant+1
    if row.get('weaponStars') is not None:
        ensure(type(row['weaponStars']) is int and row['weaponStars']==out.get('weaponStars'),
               'Weapon rarity disagrees with template.')
    if row.get('weaponRefine') is not None:
        rank=row['weaponRefine']
        ensure('weaponStars' in out and type(rank) is int and 0<=rank<=6,'Invalid weapon refinement.')
        out['weaponRefine']=rank
    return out

def profiles(people):
    return {str(r['code']):rank_fields(r,r['code'],r.get('otherEquipmentTemplate')) for r in people}

def weapon_list(people):
    return [{'template_code':r['otherEquipmentTemplate'],'equipped_character_code':r['code'],
             'stars':r['weaponStars'],'refinement':r.get('weaponRefine')}
            for r in people if 'weaponStars' in r]

def attach_weapons(people,weapons):
    # A third-party writer can omit the legacy mirrors. If both views exist they must agree.
    ensure(isinstance(weapons,list) and len(weapons)<=len(people),'Invalid equipped weapon list.')
    by_code={r['code']:r for r in people}
    linked=set()
    for w in weapons:
        ensure(isinstance(w,dict),'Invalid equipped weapon.')
        code=w.get('equipped_character_code')
        ensure(type(code) is int and code in by_code and code not in linked,'Missing or duplicate weapon wearer.')
        linked.add(code)
        row=by_code[code]
        template=w.get('template_code')
        stars=w.get('stars')
        rank=w.get('refinement')
        ensure(type(template) is int and type(stars) is int and stars in (4,5) and
               'refinement' in w and (rank is None or type(rank) is int and 0<=rank<=6),
               'Invalid equipped weapon.')
        for field,value in [('otherEquipmentTemplate',template),('weaponStars',stars),('weaponRefine',rank)]:
            if field in row:
                ensure(type(row[field]) is type(value) and row[field]==value,'Equipped weapon fields disagree.')
            elif value is not None:
                row[field]=value
    for code,row in by_code.items():
        fields=rank_fields(row,code,row.get('otherEquipmentTemplate'))
        ensure(('weaponStars' in fields)==(code in linked),'Incomplete equipped weapon list.')

def read_input(path):
    raw=read_checked(path,24000000)
    if path.suffix.lower()=='.dpapi':
        ensure(sys.platform=='win32','Export the protected sample to JSON on its original Windows account.')
        return core['load_protected'](raw)
    j=json.loads(raw)
    ensure(isinstance(j,dict),'Expected a local inventory or protected sample.')
    version=j.get('format')
    people=[]
    if version=='p5x-local-card-snapshot/1':
        other={str(r['character_code']):r['other_equipment_template_if_seen'] for r in j.get('equipped_characters',[]) if r.get('other_equipment_template_if_seen')}
    elif version=='p5x-inventory' and j.get('version')==2:
        people=j.get('characters')
        ensure(isinstance(people,list) and len(people)<=1000,'Invalid equipment list.')
        expected={}
        for r in people:
            code=r['code']
            ensure(type(code) is int and 1000<=code<2000 and code not in expected,'Duplicate or invalid wearer code.')
            ensure(not r.get('characterId') or r['characterId']==keyinfo(code)['characterId'],'Character and equipment IDs disagree.')
            expected[code]={}
            ensure(r.get('otherEquipmentTemplate') is None or type(r['otherEquipmentTemplate']) is int,'Invalid equipment link.')
        if 'weapons' in j:
            attach_weapons(people,j['weapons'])
        for row in j['cards']:
            code=row['equipped_character_code']
            if code is not None:
                ensure(code in expected,'Missing equipment link.')
                expected[code][row['slot']]=row['card_key']
            template=row['template_code']
            slot=0 if template>=230000 else template%10
            ensure(0<=slot<len(SLOTS) and row['slot']==SLOTS[slot] and row['set_code']==template//100,
                   'Card slot or set disagrees with template.')
            for line in row['main_stats']+row['substats']:
                flat=line['stat_code'] in FLAT
                ensure(line['unit']==('flat' if flat else 'percent') and
                       abs(line['value']-line['raw_f32']*(1 if flat else 100))<=0.000050001,
                       'Stat units or raw values disagree.')
        ensure(all(r['slotKeys']==expected[r['code']] for r in people),'Wearer references disagree.')
        other={str(r['code']):r['otherEquipmentTemplate'] for r in people if r.get('otherEquipmentTemplate')}
    else:raise ValueError('Not an inventory JSON. Do not select a rotation or simulator patch.')
    return {'cards':j['cards'],'other':other,'profiles':profiles(people),'group_bytes':0}

def clean_stat(z,sub):
    k=z['stat_code']; v=z['raw_f32']
    ensure(type(k) is int and k in LABELS and type(v) in (float,int) and math.isfinite(v) and 0<v<=(5000 if k in FLAT else 5),'Invalid stat code or value.')
    out={'stat_code':k,'label':LABELS[k],'raw_f32':v,'value':round(v if k in FLAT else 100*v,4),
         'unit':'flat' if k in FLAT else 'percent'}
    if sub:
        n=z['upgrade_count_inferred']
        ensure(type(n) is int and 0<=n<=5,'Invalid substat upgrade count.')
        out['upgrade_count_inferred']=n
    return out

def clean_card(x):
    ref=x['card_key']
    ensure(isinstance(ref,str) and re.fullmatch(r'rc_[a-f0-9]{24}',ref),'Invalid card reference.')
    typ=x['template_code'];lev=x['level'];wear=x.get('equipped_character_code')
    ensure(type(typ) is int and 220000<=typ<240000,'Unknown item template.')
    space=typ//10000==23
    slot=0 if space else typ%10
    ensure((space or 1<=slot<=4) and type(lev) is int and 0<=lev<=25,'Unknown slot or level.')
    ensure(wear is None or type(wear) is int and 1000<=wear<2000,'Invalid wearer code.')
    m=[clean_stat(s,False) for s in x['main_stats']]
    ss=[clean_stat(s,True) for s in x['substats']]
    ensure(len(m)==(2 if space else 1) and len(ss) in (3,4) and (lev<5 or len(ss)==4),'Incomplete card.')
    ensure(all(z['stat_code'] in VALID_MAIN[slot] for z in m),'Stat not available for that slot.')
    ensure(len({z['stat_code'] for z in m+ss})==len(m+ss),'Repeated stat.')
    ensure(sum(z['upgrade_count_inferred'] for z in ss) in (lev//5-1,lev//5),'Level and counters disagree.')
    code=typ//100
    name=setinfo(code)
    flags=x.get('uninterpreted_flags',{})
    ensure(isinstance(flags,dict) and all(key in ('outer_5','detail_6') and type(n) is int and n in (0,1) for key,n in flags.items()),'Invalid flags.')
    return {'card_key':ref,'template_code':typ,'slot':SLOTS[slot],'set_code':code,'set_name':name['name'],
            'set_match':name['match'],'level':lev,'equipped_character_code':wear,
            'wearer_name':keyinfo(wear)['name'] if wear else None,'main_stats':m,'substats':ss,'uninterpreted_flags':flags}

def build(data,allow_candidates=False):
    ensure(isinstance(data,dict) and isinstance(data.get('cards'),list) and 0<len(data['cards'])<=15000,'Empty or unsupported inventory.')
    cards=[clean_card(r) for r in data['cards']]
    ensure(len({r['card_key'] for r in cards})==len(cards),'Duplicate card key.')
    worn=defaultdict(dict)
    other={}
    for s,t in data.get('other',{}).items():
        ensure(isinstance(s,str) and re.fullmatch('1[0-9]{3}',s) and type(t) is int,'Invalid equipment link.')
        k=int(s)
        start=210000+((k-1000)//10)*100+(k%10-1)*10
        ensure(1<=t-start<=5,'Inconsistent equipment link.')
        other[k]=t
    for r in cards:
        owner=r['equipped_character_code']
        if owner:
            ensure(r['slot'] not in worn[owner],'Two cards on the same wearer and slot.')
            worn[owner][r['slot']]=r
    party=[]; roster=[]; reasons=Counter()
    entries=data.get('profiles',{})
    ensure(isinstance(entries,dict) and len(entries)<=1000,'Invalid character profiles.')
    for k,row in entries.items():
        ensure(isinstance(k,str) and re.fullmatch('1[0-9]{3}',k) and isinstance(row,dict),'Invalid profile.')
    for code in sorted(set(worn)|set(other)|set(map(int,entries))):
        ranks=rank_fields(entries.get(str(code),{}),code,other.get(code))
        gear=worn.get(code,{})
        person=keyinfo(code); char=person['characterId']
        sets=Counter(r['set_code'] for t,r in gear.items() if t!='Space')
        full=next((num for num,n in sets.items() if n==4),None)
        space=gear.get('Space',{}).get('set_code')
        regular=setinfo(full); sp=setinfo(space)
        a=regular['name']; b=sp['name']
        sums=defaultdict(float)
        for card in gear.values():
            for v in card['main_stats']+card['substats']:
                k=v['stat_code']; sums[STATS[k]]+=v['raw_f32']*(1 if k in FLAT else 100)
        maybe=any(row['set_match']=='candidate' for row in gear.values())
        if not gear:reason='other equipment only' if code in other else 'no equipped cards'
        elif not char:reason='not in the target simulator catalog'
        elif len(gear)!=5 or not full:reason='incomplete or mixed set'
        elif not a or not b:reason='unmapped set'
        elif maybe and not allow_candidates:reason='review set names first'
        else:
            reason='included'
            party.append({'characterId':char,'revelationSetName':a,'spaceCardName':b})
        reasons[reason]+=1
        roster.append({**ranks,'code':code,'name':person['name'],'baseAlias':person['alias'],'characterId':char,
                       'slotKeys':{slot:gear[slot]['card_key'] for slot in SLOTS if slot in gear},
                       'otherEquipmentTemplate':other.get(code),'fourPieceSet':a,'spaceCard':b,'candidateSet':maybe,'listedSynergy':bool(a and a in CAT['activePairs'].get(b,[])),
                       'cardBonuses':{k:round(v,4) for k,v in sorted(sums.items())},
                       'simulator':reason})
    ensure(len({r['characterId'] for r in party})==len(party),'Ambiguous simulator character IDs.')
    note={'cards':len(cards),'equipped':sum(bool(r['equipped_character_code']) for r in cards),
          'equippedFiveStarRanks':sum(x.get('weaponStars')==5 and 'weaponRefine' in x for x in roster),
          'knownAwareness':sum('awareness' in x for x in roster),
          'wearers':len(worn),'otherEquipmentOnly':len(set(other)-set(worn)),
          'namedEquipmentReferences':sum(bool(x['name']) for x in roster),
          'unmappedWearers':sum(not x['name'] for x in roster if x['slotKeys']),
          'sets':len({r['set_code'] for r in cards}),'setConfidence':dict(Counter(x['match'] for x in [setinfo(n) for n in sorted({r['set_code'] for r in cards})])),
          'simulatorRows':len(party),'simulatorReasons':dict(reasons)}
    public={'format':'p5x-inventory','version':2,'source':'P5X-Companion','scope':'single card list with available roster and equipment evidence',
            'coverage':{'completeRosterVerified':False,'characterTotalsVerified':False,'equippedWeaponsOnly':True,
                        'includesCandidateSetsInPatch':allow_candidates},
            'units':'Percent stats use percentage points; raw_f32 holds the original fraction. cardBonuses are sums of card lines, not final stats or set effects.',
            'summary':note, 'characters':roster,'weapons':weapon_list(roster),'cards':cards}
    # The engine interprets the presence of party without a scenario schema as a partial stats import.
    # Never pass card bonuses, inferred Awareness, weapon refines or zero fillers as character stats.
    return public, {'party':party}

def csv_out(rows,cols):
    f=io.StringIO(newline='')
    writer=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore')
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode('utf-8-sig')

def table_files(doc):
    statcols=list(STATS.values())
    def member(r):
        return {**r,**r['slotKeys'],**{'card_'+k:v for k,v in r['cardBonuses'].items()}}
    cols=['code','name','characterId','baseAlias','owned','awareness','weaponStars','weaponRefine','fourPieceSet','spaceCard','candidateSet','listedSynergy','otherEquipmentTemplate',
          'simulator',*SLOTS,*['card_'+k for k in statcols]]
    yield 'Characters.csv',csv_out((member(r) for r in doc['characters']),cols)
    def card(r):
        d=dict(r)
        for prefix,key in [('main','main_stats'),('sub','substats')]:
            for i,s in enumerate(r[key],1):
                for k in ('stat_code','label','value','unit','upgrade_count_inferred'):
                    if k in s:d[prefix+str(i)+'_'+k]=s[k]
        return d
    headings=['card_key','template_code','set_code','set_name','set_match','slot','level','equipped_character_code','wearer_name']
    for prefix,n in [('main',2),('sub',4)]:
        for i in range(1,n+1):
            headings.extend(prefix+str(i)+'_'+k for k in ('stat_code','label','value','unit'))
            if prefix=='sub':headings.append(prefix+str(i)+'_upgrade_count_inferred')
    yield 'Cards.csv',csv_out((card(r) for r in doc['cards']),headings)
    counts=Counter(c['set_code'] for c in doc['cards'])
    yield 'Sets.csv',csv_out(({'code':k,**setinfo(k),'cards':n} for k,n in sorted(counts.items())),['code','name','match','cards','global_alias'])

def publish_latest(parent,content):
    """A single opt-in file handle can follow exports; never link the capture or history."""
    import tempfile
    latest=parent/'Companion latest'
    marker=latest/'.p5x-companion'
    try:
        latest.mkdir(mode=0o700)
        marker.write_bytes(b'local inventory v2')
    except FileExistsError:
        ensure(not latest.is_symlink() and latest.is_dir() and marker.is_file()
               and marker.read_bytes()==b'local inventory v2','Choose a fresh export folder for pairing.')
    target=latest/'Inventory.json'
    ensure(not target.is_symlink(),'Linked output may not be a symbolic link.')
    with tempfile.NamedTemporaryFile(dir=latest,delete=False) as f:
        tmp=Path(f.name)
        f.write(content)
    try:
        os.replace(tmp,target)
    finally:
        tmp.unlink(missing_ok=True)

def write_exports(data,parent,choices,allow_candidates=False):
    ensure(choices and set(choices)<=set(FORMATS),'Select at least one export.')
    inv,patch=build(data,allow_candidates)
    note=inv['summary']
    pack={}
    def j(x,pretty=False):return (json.dumps(x,indent=2 if pretty else None,separators=None if pretty else (',',':'),allow_nan=False,ensure_ascii=True)+'\n').encode('ascii')
    if 'inventory' in choices:pack['Inventory.json']=j(inv)
    if 'simulator' in choices and patch['party']:
        pack['Simulator-sets-reviewed.json' if allow_candidates else 'Simulator-sets.json']=j(patch,True)
    if 'web' in choices:
        template=read_checked(ROOT/'Browse.html',250000).decode('utf-8')
        blob=j(inv).decode('ascii').replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
        ensure(template.count('/*SNAPSHOT*/null')==1,'Invalid viewer template.')
        pack['Inventory.html']=template.replace('/*SNAPSHOT*/null',blob).encode('utf-8')
    if 'csv' in choices:pack.update(table_files(inv))
    if 'protected' in choices:
        safe={'cards':inv['cards'],'profiles':profiles(inv['characters']),'other':{str(r['code']):r['otherEquipmentTemplate'] for r in inv['characters'] if r['otherEquipmentTemplate']},'group_bytes':0}
        pack['Inventory.dpapi']=core['seal_snapshot'](safe)
    report={'counts':note,'outputs':list(pack),'optimizer':'Open Simulator-sets*.json as a stats file in a compatible party. Only the named sets are patched. For full builds open Inventory.json in Revelation Cards on supported simulator versions.',
            'exclusions':[{'code':r['code'],'name':r['name'],'reason':r['simulator']} for r in inv['characters'] if r['simulator']!='included'],
            'setReview':[{'code':k,**setinfo(k)} for k in sorted({r['set_code'] for r in inv['cards'] if r['set_match']!='catalog'})]}
    pack['Report.json']=j(report,True)
    ensure(len(pack)>1,'No eligible simulator rows. Choose Inventory or CSV to review excluded records.')
    folder=Path(parent)/('P5X-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3))
    folder.mkdir(parents=True,exist_ok=False,mode=0o700)
    for name,content in pack.items():
        with (folder/name).open('xb') as f:f.write(content)
        ensure((folder/name).read_bytes()==content,'Incomplete write: '+name)
    if 'inventory' in choices:
        publish_latest(folder.parent,pack['Inventory.json'])
    return folder,note


# SHA-pinned, read-locked helper. The administrator process never chooses or writes user files.
LAUNCH=r"""
$ErrorActionPreference='Stop'
$py=$env:P5C_PY
$script=$env:P5C_READER
$lock=[IO.File]::Open($script,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try {
    if ([System.BitConverter]::ToString([System.Security.Cryptography.SHA256]::Create().ComputeHash($lock)).Replace('-','') -ne $env:P5C_SHA){exit 41}
    $sig=Get-AuthenticodeSignature -LiteralPath $py
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation'){exit 42}
    if ($env:P5C_CHECK -eq '1'){exit 0}
    $game=@(Get-Process -Name P5X -ErrorAction SilentlyContinue)
    if($game.Count -ne 1) {exit 43}
    $params=@('-I','-S','-B',('"'+$script+'"'),$env:P5C_NAME,[string]$game[0].Id,$env:P5C_MODE)
    try {
        $child=Start-Process -FilePath $py -WorkingDirectory "$env:windir\System32" -WindowStyle Hidden -Verb RunAs -ArgumentList $params -PassThru
    }catch{exit 44}
    if($child){$null=$child.WaitForExit(385000)}
} finally {$lock.Dispose()}
"""
# Texts read 'Headline. Detail'. The window splits them, see split_message and step_of.
MESSAGES={
    'starting':'Starting capture… Checking the client and Windows Packet Monitor.',
    'ready':'Log out to the title screen and back in. Keep this client open.',
    'checking':'Checking the connection… Stay in the game for now.',
    'waiting-login':'Log in to the game. Use the client that is already open.',
    'waiting-bulk':'Reading account… Stay in the game.',
    'receiving':'Reading account… Receiving the login. Stay in the game.',
    'validating':'Reading account… Checking for a complete card list.'}
FAIL={
    41:'Reader file changed. Nothing was captured. Download Companion again.',
    42:'Python 3.14 needed. Use a signed 64-bit installation from python.org.',
    43:'Open one PC client. Exactly one has to be running before a capture.',
    44:'Administrator rights needed. Windows asks for permission each time you start a capture.',
    'not-ingame':'Not in the game yet. Choose At title screen if you are logged out.',
    'not-at-title':'Already in the game. Log out to the title screen first, or choose Signed in now.',
    'wrong game client':"Can't use this client. It is not the supported PC client.",
    'client':"Can't find the game. Open the PC client, then try again.",
    'no-baseline':"No network traffic. Couldn't read any traffic from the game.",
    'stopped':'Capture stopped. The game was closed or the capture was cancelled.',
    'timed-out':'No login found. Start the capture again, then log in.',
    'ambiguous':'Too many game connections. Wait for the main screen, then choose Signed in now.',
    'incomplete':'Capture interrupted. Log out to the title screen, start the capture again, then log in.',
    'no-list':'No complete login found. Start capturing before logging in. If this repeats, this game version may not be supported yet.'}
def capture(mode,log,cancel,check_only=False):
    ensure(mode in ('title','ingame'),'Invalid capture mode.')
    if sys.platform!='win32':
        return unix['capture'](mode,log,cancel,core['read_parts'],check_only)
    ensure(sys.platform=='win32' and struct.calcsize('P')==8,'Live capture needs 64-bit Windows.')
    exe=Path(sys.executable).resolve()
    shell=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    name='P5XCards'+secrets.token_hex(16)
    env=dict(os.environ,P5C_PY=str(exe),P5C_READER=str(READER),P5C_SHA=SHA,P5C_MODE=mode,
             P5C_NAME=name,P5C_CHECK='1' if check_only else '0')
    # Windows PowerShell must resolve its own signed built-in modules, not a pwsh caller's module directories.
    env={k:v for k,v in env.items() if k.casefold()!='psmodulepath'}
    start=time.monotonic()
    with mmap.mmap(-1,12582912,tagname=name) as ipc:
        ipc[2048]=63
        if not check_only:log('Starting capture… Approve the Windows prompt.')
        child=subprocess.Popen([str(shell),'-NoProfile','-NonInteractive','-Command',LAUNCH],env=env,
                               cwd=str(ROOT),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        previous=''
        try:
            while time.monotonic()-start<525:
                if cancel.is_set():raise ValueError('Cancelled. Dismiss any remaining Windows prompt.')
                code=child.poll()
                state=ipc[:256].split(b'\0',1)[0].decode('ascii','ignore')
                if state.startswith('END-'):
                    reason=state[4:]
                    if reason!='complete':raise ValueError(FAIL.get(reason,'Reader stopped: '+reason))
                    n=struct.unpack_from('<I',ipc,2052)[0]
                    ensure(0<n<12000000,'Incomplete result.')
                    return core['load_protected'](ipc[4096:4096+n])
                if state and previous!=state:
                    if state in MESSAGES:log(MESSAGES[state])
                    previous=state
                if code is not None:
                    if check_only and code==0:return True
                    raise ValueError(FAIL.get(code,'The helper exited before a complete result.'))
                time.sleep(.15)
            raise ValueError('Capture timed out.')
        finally:
            ipc[2048]=33
            try:child.wait(timeout=3)
            except subprocess.TimeoutExpired:pass

def wait_for_client(log,cancel,probe=None):
    """Bounded local process-name check; no monitor or elevated process until the game is open."""
    def installed():
        if sys.platform!='win32':return bool(unix['clients']())
        cmd=Path(os.environ['SystemRoot'])/'System32'/'tasklist.exe'
        r=subprocess.run([str(cmd),'/FI','IMAGENAME eq P5X.exe','/NH','/FO','CSV'],capture_output=True,
                         timeout=8,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        return any(x.lower().startswith(b'"p5x.exe",') for x in r.stdout.splitlines())
    test=probe or installed
    log('Launch the game. Waiting up to 5 minutes. Stay at the title screen.')
    until=time.monotonic()+300
    while time.monotonic()<until and not cancel.is_set():
        if test():
            ensure(not cancel.is_set(),'Cancelled.')
            return 'title'
        cancel.wait(1.2)
    raise ValueError('Cancelled.' if cancel.is_set() else 'The game did not open within five minutes.')

def archive_summary(note):
    return (f"{note['cards']:,} cards | {note['knownAwareness']} with Awareness | "
            f"{note['equippedFiveStarRanks']} with 5-star ranks")


def execute(opt,log,cancel):
    if opt.capture:
        mode=wait_for_client(log,cancel) if opt.capture=='launch' else opt.capture
        raw=capture(mode,log,cancel)
    else:
        log('Reading saved file… No login or administrator rights needed.')
        raw=read_input(Path(opt.input))
    ensure(not cancel.is_set(),'Cancelled.')
    log('Saving export… Writing the formats you chose.')
    folder,note=write_exports(raw,Path(opt.out),opt.formats,opt.candidates)
    log(archive_summary(note)+f" | {note['simulatorRows']} eligible set patches")
    if 'inventory' in opt.formats:
        log(f"Archive ready: {note['cards']:,} cards. Link "+str(paired_inventory(folder)))
    return folder,note

def open_folder(folder):
    if sys.platform=='win32':
        os.startfile(str(folder))
    else:
        subprocess.Popen(['/usr/bin/open' if sys.platform=='darwin' else '/usr/bin/xdg-open',str(Path(folder).resolve())])

def newer_release():
    """Newer published version such as '0.8.0', or None. Only the desktop window asks."""
    import urllib.request
    try:
        request=urllib.request.Request(LATEST_URL,headers={'User-Agent':'P5X-Companion'})
        with urllib.request.urlopen(request,timeout=8) as response:
            tag=json.loads(response.read(1000000))['tag_name']
        # Use nothing but a strict version number from the reply; links are built locally.
        found=re.fullmatch(r'v([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})',tag)
        latest=tuple(map(int,found.groups()))
        if latest>tuple(map(int,VERSION.split('.'))):return '.'.join(map(str,latest))
    except Exception:
        # Offline, blocked or rate limited. An update check must never get in the way of an export.
        pass
    return None

def download_url(version):
    # The Windows launcher unpacks only the application files, without the ZIP's .cmd.
    launcher=sys.platform=='win32' and not (ROOT/'P5X Companion.cmd').is_file()
    name='p5x-companion-pktmon-x64.exe' if launcher else 'P5X-Companion-Live.zip'
    return f'{RELEASES_URL}/download/v{version}/{name}'

# The window follows reliquary-archiver: tagged cards, a step track, pill buttons, gold on dark.
# Tk draws jagged curves, so shapes and icons are small anti-aliased images made here.
COLOR={'bg':'#0f0c07','panel':'#1a1710','well':'#090704','line':'#3b3121','accent':'#e9c175','secondary':'#aa7fe4',
       'primary':'#f2e6d2','on_primary':'#19150e','text':'#f1eade','muted':'#b9b0a0','faint':'#82796a',
       'good':'#5ddae0','bad':'#ef6661','on_accent':'#161107','wash':'#2b2820','hover':'#3a362c','dim':'#3a362f'}
ARCS=[[(12+r*math.cos(math.radians(a+s)),12+r*math.sin(math.radians(a+s))) for a in range(-48,49,12)]
      for r in (5.5,9.5) for s in (0,180)]
GLYPHS={'check':[[(5,12.5),(10,17.5),(19,7)]],'alert':[[(12,5),(12,14)],[(12,19),(12,19)]],
        'down':[[(12,4),(12,15)],[(7,10.5),(12,15.5),(17,10.5)],[(5,20),(19,20)]],
        'copy':[[(9,9),(20,9),(20,20),(9,20),(9,9)],[(5,15),(4,15),(4,4),(15,4),(15,5)]],
        'folder':[[(3,5.5),(9,5.5),(11.5,8.5),(21,8.5),(21,19),(3,19),(3,5.5)]],
        'sliders':[[(4,8),(20,8)],[(4,16),(20,16)],[(15,5.5),(15,10.5)],[(9,13.5),(9,18.5)]],
        'cast':[[(12,12),(12,12)]]+ARCS,'chevron':[[(9,6),(15,12),(9,18)]],'close':[[(6,6),(18,18)],[(18,6),(6,18)]],
        'help':[[(8.5,9),(9,6.8),(11,5.2),(13.5,5.4),(15.3,7.2),(15.2,9.4),(13.5,11.2),(12,12.6),(12,14.5)],[(12,19),(12,19)]],
        'card':[[(5,2.5),(19,2.5),(19,21.5),(5,21.5),(5,2.5)],[(12,7),(15.5,12),(12,17),(8.5,12),(12,7)]]}

def png(w,h,rows):
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+
            chunk(b'IDAT',zlib.compress(b''.join(b'\0'+row for row in rows),1))+chunk(b'IEND',b''))

def rgb(color):return tuple(bytes.fromhex(color[1:]))

def plate_png(w,h,radii,fill,edge=None,width=1,sheen=0,alpha=1):
    """Rounded panel. Radii run clockwise from the top left; sheen lightens the top."""
    def cover(x,y,inset):
        left,top=x<w/2,y<h/2
        r=max(0,radii[(0 if left else 1) if top else (3 if left else 2)]-inset)
        dx=(x if left else w-x)-inset;dy=(y if top else h-y)-inset
        d=r-math.hypot(r-dx,r-dy) if dx<r and dy<r else min(dx,dy)
        return min(1,max(0,d+.5))
    base=rgb(fill);rim=rgb(edge or fill)
    side=min(math.ceil(max(radii))+width+1,w//2)
    def row(y):
        glow=sheen*max(0,1-y/(h*.35))
        top=[c+(255-c)*glow for c in base]
        def dot(x):
            inner=cover(x+.5,y+.5,width) if edge else 1
            return bytes([*(round(a*inner+b*(1-inner)) for a,b in zip(top,rim)),round(255*alpha*cover(x+.5,y+.5,0))])
        return b''.join(map(dot,range(side)))+dot(side)*(w-2*side)+b''.join(map(dot,range(w-side,w)))
    return png(w,h,map(row,range(h)))

def glyph_png(name,size,color,stroke=1.6):
    lines=[[(x*size/24,y*size/24) for x,y in line] for line in GLYPHS[name]]
    def near(x,y,a,b):
        vx,vy=b[0]-a[0],b[1]-a[1];n=vx*vx+vy*vy
        t=min(1,max(0,((x-a[0])*vx+(y-a[1])*vy)/n)) if n else 0
        return math.hypot(x-a[0]-t*vx,y-a[1]-t*vy)
    def dot(x,y):
        d=min(near(x+.5,y+.5,a,b)-(0 if a!=b else .5) for line in lines for a,b in zip(line,line[1:]))
        return bytes([*rgb(color),round(255*min(1,max(0,stroke/2-d+.5)))])
    return png(size,size,(b''.join(dot(x,y) for x in range(size)) for y in range(size)))

def split_message(text):
    """Status and error texts read 'Headline. Detail', for the card and the command line alike."""
    found=re.match(r'(.{1,44}?)([.…?!])\s+(.+)',text,re.S)
    if not found:return text.rstrip('.'),''
    return found[1]+(found[2] if found[2]!='.' else ''),found[3]

def step_of(text):
    """Capture, Log in, Load account."""
    return 1 if text.startswith(('Log in','Log out')) else 2 if text.startswith(('Reading','Saving')) else 0

SOURCES={'title':('At title screen','Get to the title screen',
                  'Do not go into the game yet. Start the capture and wait until it says “Log in to the game”.'),
         'ingame':('Signed in now','Already in the game?',
                   'Start the capture and wait until it tells you to log out to the title screen and back in.'),
         'launch':('Wait for launch','Launch the game',
                   'Start the capture, then open the game within five minutes. Do not go into the game until it says “Log in to the game”.')}
FORMAT_LABELS={'inventory':'Inventory JSON','simulator':'Simulator sets only','web':'Offline viewer','csv':'CSV tables',
               'protected':'Windows-protected copy'}

def gui(out=None):
    import tkinter as tk
    from tkinter import filedialog,font
    import webbrowser
    win=tk.Tk();win.title('P5X Companion');win.geometry('540x660');win.configure(bg=COLOR['bg'])
    if sys.platform=='win32':
        import ctypes
        try:  # Dark title bar, where Windows has one
            win.update_idletasks()
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(ctypes.windll.user32.GetParent(win.winfo_id())),20,
                                                       ctypes.byref(ctypes.c_int(1)),4)
        except (OSError,AttributeError):pass
    c=tk.Canvas(win,bg=COLOR['bg'],highlightthickness=0,takefocus=1);c.pack(fill='both',expand=True)
    have=set(font.families(win))
    face=next((f for f in ('Barlow Semi Condensed','Segoe UI','Helvetica Neue','Noto Sans','DejaVu Sans') if f in have),
              font.nametofont('TkDefaultFont').actual('family'))
    strong=(face+' SemiBold','normal') if face+' SemiBold' in have else ('Segoe UI Semibold','normal') \
        if face=='Segoe UI' and 'Segoe UI Semibold' in have else (face,'bold')
    mono=font.nametofont('TkFixedFont').actual('family')
    # Negative sizes are pixels, so text and shapes keep their proportions on every system.
    fonts={k:font.Font(win,family=f,weight=b,size=-n) for k,(f,b),n in [
        ('headline',strong,24),('title',strong,16),('label',strong,13),('button',strong,14),('number',strong,31),
        ('body',(face,'normal'),14),('small',(face,'normal'),12),('mono',(mono,'normal'),11)]}

    ui={'state':'idle','source':'title','step':0,'title':'','detail':'','file':False,'note':None,'folder':None,'update':None,
        'update_text':None,'settings':False,'copied':False,'focus':None,'hover':None}
    formats={k:k in DEFAULT_FORMATS for k in FORMAT_LABELS if k in FORMATS}
    options={'candidates':False,'out':str(out or ROOT/'Exports')}
    messages=queue.Queue();cancel=threading.Event()
    images={};actions={};faces={};size=[0,0]

    def image(make,*args,**kwargs):
        key=(make,args,tuple(kwargs.items()))
        if key not in images:images[key]=tk.PhotoImage(master=win,data=make(*args,**kwargs))
        return images[key]
    def write(x,y,text,style,color,width=0,anchor='nw',tags=()):
        item=c.create_text(x,y,text=text,font=fonts[style],fill=COLOR[color],width=width,anchor=anchor,tags=tags)
        return c.bbox(item)[3]
    def glyph(x,y,name,n,color,tags=()):
        c.create_image(x,y,image=image(glyph_png,name,n,COLOR[color]),tags=tags)
    def fit(text,style,width):
        """Keep the end of a path, which says which folder it is."""
        if fonts[style].measure(text)<=width:return text
        while text and fonts[style].measure('…'+text)>width:text=text[1:]
        return '…'+text
    def press(key,x,y,w,h,fill,hover,command,radius=None):
        """The clickable face under a button's label. Tab and Space reach it too."""
        r=(h/2 if radius is None else radius,)*4
        edge=dict(edge=COLOR['accent'],width=2) if ui['focus']==key else {}
        normal=image(plate_png,w,h,r,COLOR[fill],**edge)
        faces[key]=(c.create_image(x,y,image=normal,anchor='nw',tags='b:'+key),normal,image(plate_png,w,h,r,COLOR[hover],**edge))
        actions[key]=command
        return 'b:'+key
    def pill(key,right,y,label,command,kind='wash',icon=None,enabled=True,left=None):
        """Ends at right, or starts at left. Returns its other side."""
        ink='on_primary' if kind=='primary' else 'accent' if kind=='panel' else 'text'
        w=fonts['button'].measure(label)+(24 if kind=='panel' else 36)+(22 if icon else 0)
        x=right-w if left is None else left
        if enabled:tag=press(key,x,y,w,34,kind,{'primary':'text','panel':'wash'}.get(kind,'hover'),command)
        else:
            tag='';ink='faint';c.create_image(x,y,image=image(plate_png,w,34,(17,)*4,COLOR['wash'],alpha=.5),anchor='nw')
        if icon:glyph(x+25,y+17,icon,16,ink,tag)
        write(x+w/2+(11 if icon else 0),y+17,label,'button',ink,anchor='center',tags=tag)
        return x if left is None else x+w
    def ring(key,x,y,name,command,fill='wash'):
        glyph(x+17,y+17,name,18,'text',press(key,x,y,34,34,fill,'hover',command))
    def hairline(x,y,w,color='line',**kwargs):c.create_line(x,y,x+w,y,fill=COLOR[color],**kwargs)
    def card(y,label,color,body,lead=False):
        """Draw the contents first, then slide a plate of the right height under them."""
        bottom=body(X+22,y+24,WIDTH-44)
        r=(0,26,0,26) if lead else (14,)*4
        plate=image(plate_png,WIDTH,int(bottom-y),r,COLOR['panel'],edge='#2a261d',sheen=.05)
        c.tag_lower(c.create_image(X,y,image=plate,anchor='nw'))
        w=fonts['label'].measure(label)+22
        c.create_rectangle(X+18,y-12,X+18+w,y+12,fill=COLOR[color],width=0)
        write(X+18+w/2,y,label,'label','on_accent',anchor='center')
        return bottom+26

    def track(x,y,w,blocked):
        centers=[x+44,x+w/2,x+w-44]
        for i in (0,1):
            hairline(centers[i]+19,y+15,centers[i+1]-centers[i]-38,'accent' if i<ui['step'] else 'dim',width=3,capstyle='round')
        for i,label in enumerate(('Capture','Log in','Load account')):
            state='done' if i<ui['step'] else 'todo' if i>ui['step'] else 'bad' if blocked else 'accent'
            if state=='done':
                c.create_image(centers[i],y+15,image=image(plate_png,30,30,(15,)*4,COLOR['accent']))
                glyph(centers[i],y+15,'check',16,'on_accent')
            else:
                if state=='accent':
                    for n,a in ((46,.07),(39,.13)):c.create_image(centers[i],y+15,image=image(plate_png,n,n,(n/2,)*4,COLOR['accent'],alpha=a))
                c.create_image(centers[i],y+15,image=image(plate_png,30,30,(15,)*4,COLOR['panel'],edge=COLOR['dim' if state=='todo' else state],width=2))
                if state=='accent':c.create_image(centers[i],y+15,image=image(plate_png,10,10,(5,)*4,COLOR['accent']))
                if state=='bad':glyph(centers[i],y+15,'alert',16,'bad')
            write(centers[i],y+38,label,'label',{'done':'muted','todo':'faint','bad':'bad','accent':'text'}[state],anchor='n')
        hairline(x,y+68,w)
        return y+82

    def status(x,y,w):
        state=ui['state']
        if state=='ready':
            y=write(x,y,'Archive ready','headline','text')+12;hairline(x,y,w)
            counts=[('Cards',ui['note']['cards']),('Awareness',ui['note']['knownAwareness']),('5★ ranks',ui['note']['equippedFiveStarRanks'])]
            for i,(label,n) in enumerate(counts):
                middle=x+w*(2*i+1)/6
                write(middle,y+16,f'{n:,}','number','accent',anchor='n')
                write(middle,y+56,label,'label','muted',anchor='n')
                if i:c.create_line(x+w*i/3,y+26,x+w*i/3,y+66,fill=COLOR['line'])
            y+=92
            pill('again',x+w,y,'Capture again',reset)
            write(x,y+17,'Log in again to update it.','small','faint',anchor='w')
            return y+50
        if not ui['file']:y=track(x,y,w,state=='error')
        title,detail=SOURCES[ui['source']][1:] if state=='idle' else (ui['title'],ui['detail'])
        indent=0
        if state=='error':glyph(x+10,y+16,'alert',22,'bad');indent=26
        y=write(x+indent,y,title,'headline','text',w-indent)
        if detail:y=write(x,y+4,detail,'body','muted',w)
        y+=14
        if state=='idle':
            left=x
            for key,(label,*_) in SOURCES.items():
                left=pill('source-'+key,0,y,label,lambda key=key:choose(key),'hover' if key==ui['source'] else 'panel',left=left)+4
            y+=46
            risk='Unofficial tool. Live capture may put your account at risk.'
            if sys.platform=='win32':risk+=' Windows asks for permission each time you start a capture.'
            y=write(x,y,risk,'small','muted',w)+12
            pill('start',0,y,'Start capture',start,'primary',left=x)
        elif state=='busy':pill('cancel',0,y,'Cancelling…' if cancel.is_set() else 'Cancel',stop,enabled=not cancel.is_set(),left=x)
        else:pill('retry',0,y,'Back',reset,'primary',left=x)
        return y+52

    def option(x,y,icon,title,detail,dot=None,path=None):
        c.create_image(x+19,y+22,image=image(plate_png,38,38,(19,)*4,COLOR['well'],edge='#6b5a3a'))
        glyph(x+19,y+22,icon,18,'accent')
        write(x+52,y,title,'title','text')
        if dot:c.create_image(x+56,y+31,image=image(plate_png,7,7,(3.5,)*4,COLOR[dot]))
        write(x+(66 if dot else 52),y+31,detail,'small','good' if dot=='good' else 'muted',anchor='w')
        if path:write(x+52,y+48,path,'mono','faint',anchor='w')
    def simulator(x,y,w):
        folder=ui['folder']
        linked=folder and (folder/'Inventory.json').is_file() and paired_inventory(folder).is_file()
        detail=('Available after login' if not folder else 'Turn on Inventory JSON in Settings' if not linked else
                'Copied. Paste it into Link Inventory.json…' if ui['copied'] else 'Link this file once in Revelation Cards')
        edge=pill('copy',x+w,y+5,'Copy',copy_path,icon='copy',enabled=bool(linked))
        if linked:
            edge-=42;ring('show-linked',edge,y+5,'folder',lambda:open_folder(paired_inventory(folder).parent))
        option(x,y,'cast','Live Import',detail,'good' if linked else 'faint',
               linked and fit(str(paired_inventory(folder)),'mono',edge-x-66))
        y+=66;hairline(x+4,y,w-8,dash=(5,5))
        for side in (X,X+WIDTH):c.create_image(side,y,image=image(plate_png,16,16,(8,)*4,COLOR['bg']))
        y+=18
        pill('show',x+w,y+5,'Show in folder',lambda:open_folder(folder),'primary' if folder else 'wash','down',bool(folder))
        option(x,y,'down','Export file','Open it in the simulator' if folder else 'Available after login')
        return y+60
    def update_card(x,y,w):
        edge=pill('update-now',x+w,y-6,'Download',download,'primary','down')
        pill('update-later',edge-4,y-6,'Later',lambda:change(update=None),'panel')
        write(x,y+11,ui['update_text'] or f"Version {ui['update']} is available",'label','text',anchor='w')
        return y+40
    def settings(x,y,w):
        write(x,y,'Settings','headline','text');ring('close',x+w-34,y-2,'close',toggle_settings)
        y+=48;write(x,y,'Export formats','label','muted');y+=26
        def toggle(key,label,on,command):
            tag=press(key,x,y,w,32,'panel','wash',command,8)
            box=image(plate_png,20,20,(5,)*4,COLOR['accent' if on else 'well'],edge=COLOR['accent' if on else 'faint'])
            c.create_image(x+18,y+16,image=box,tags=tag)
            if on:glyph(x+18,y+16,'check',14,'on_accent',tag)
            write(x+38,y+16,label,'body','text',anchor='w',tags=tag)
        def flip(store,key):store[key]=not store[key];draw()
        for key,on in formats.items():
            toggle('format-'+key,FORMAT_LABELS[key],on,lambda key=key:flip(formats,key));y+=34
        y+=10;write(x,y,'Simulator sets','label','muted');y+=26
        toggle('candidates','Include tentative set names (review Sets.csv first)',options['candidates'],lambda:flip(options,'candidates'))
        y+=46;write(x,y,'Export folder','label','muted')
        edge=pill('choose',x+w,y+20,'Choose…',choose_folder)
        write(x,y+37,fit(options['out'],'mono',edge-x-14),'mono','text',anchor='w')
        return y+72

    def draw():
        nonlocal X,WIDTH
        if not size[0]:return  # An update reply can beat the first layout.
        c.delete('all');actions.clear();faces.clear();ui['hover']=None
        if len(images)>300:images.clear()
        w,h=size;WIDTH=min(480,w-44);X=(w-WIDTH)//2
        glyph(33,37,'card',32,'accent')
        write(56,19,'P5X Companion','title','text');write(56,39,'Version '+VERSION,'small','muted')
        ring('settings',w-52,20,'sliders',toggle_settings,'hover' if ui['settings'] else 'wash')
        y=88
        if ui['settings']:y=card(y,'Settings','accent',settings,True)
        else:
            if ui['update']:y=card(y,'Update','accent',update_card)
            y=card(y,'Archive' if ui['state']=='ready' or ui['file'] else 'Capture','accent',status,True)
            y=card(y,'Simulator','secondary',simulator)
        # One line ties the cards together, as in the reference.
        c.create_line(X-7,96,X-7,y-32,X-7,y-19,X+6,y-19,X+WIDTH*.42,y-19,fill='#4a463c',smooth=False)
        need=int(y)+44;foot=max(h,need)-52
        edge=pill('open-file',0,foot,'Open saved file',open_file,icon='folder',enabled=ui['state']!='busy',left=18)
        pill('simulator',0,foot,'Open simulator',open_simulator,icon='chevron',left=edge+8)
        ring('help',w-52,foot,'help',lambda:webbrowser.open_new_tab(RELEASES_URL.removesuffix('/releases')+'#readme'))
        for r in (90,150,158,240,330):c.tag_lower(c.create_oval(w-r,-r+40,w+r,r+40,outline='#1f1a10'))
        for r in (60,130,210):c.tag_lower(c.create_oval(-r,h-r-40,r,h+r-40,outline='#1c1810'))
        # Never let a card slide under the footer, but stay on small screens.
        need=min(need,win.winfo_screenheight()-90)
        win.minsize(520,need)
        if h<need:win.geometry(f'{w}x{need}')
    X=WIDTH=0
    def change(**values):ui.update(values);draw()
    def resized(event):
        if [event.width,event.height]!=size:size[:]=event.width,event.height;draw()
    def under():
        return next((t[2:] for t in c.gettags('current') if t.startswith('b:')),None)
    def hover(event=None,gone=False):
        key=None if gone else under()
        if key!=ui['hover']:
            for k,face_index in ((ui['hover'],1),(key,2)):
                if k in faces:c.itemconfig(faces[k][0],image=faces[k][face_index])
            ui['hover']=key;c.config(cursor='hand2' if key else '')
    def click(event):
        ui['focus']=None;c.focus_set()
        if under() in actions:actions[under()]()
    def tab(step):
        keys=sorted(actions,key=lambda k:(c.coords(faces[k][0])[1]//20,c.coords(faces[k][0])[0]))
        at=keys.index(ui['focus']) if ui['focus'] in keys else -1 if step>0 else 0
        change(focus=keys[(at+step)%len(keys)]);return 'break'
    def activate(event):
        if ui['focus'] in actions:actions[ui['focus']]()

    def choose(key):change(source=key)
    def reset():change(state='idle',step=0,file=False)
    def toggle_settings():change(settings=not ui['settings'])
    def choose_folder():
        folder=filedialog.askdirectory()
        if folder:options['out']=folder;draw()
    def stop():cancel.set();draw()
    def open_file():
        path=filedialog.askopenfilename(filetypes=[('Inventory','*.dpapi *.json')])
        if path:run(path)
    def start():run(None)
    def run(path):
        chosen=[k for k,on in formats.items() if on]
        if not chosen:
            change(state='error',step=0,file=bool(path),settings=False,title='Nothing to export',detail='Turn on a format in Settings.');return
        opts=argparse.Namespace(input=path,capture=None if path else ui['source'],formats=chosen,
                                candidates=options['candidates'],out=options['out'])
        cancel.clear()
        change(state='busy',step=0,file=bool(path),settings=False,folder=None,copied=False,
               title='Reading saved file…' if path else 'Starting capture…',detail='')
        threading.Thread(target=worker,args=(opts,),daemon=True).start()
    def worker(opts):
        try:messages.put(('ok',execute(opts,lambda t:messages.put(('status',t)),cancel)))
        except Exception as e:messages.put(('error',str(e)[:220]))
    def poll():
        while not messages.empty():
            kind,data=messages.get_nowait()
            if kind=='update':change(update=data)
            elif kind=='status':
                title,detail=split_message(data)
                change(step=max(ui['step'],step_of(data)),title=title,detail=detail)
            elif kind=='ok':change(state='ready',folder=data[0],note=data[1])
            elif cancel.is_set():reset()
            else:
                title,detail=split_message(data)
                if not detail:title,detail="Couldn't export",data
                change(state='error',title=title,detail=detail)
        win.after(100,poll)
    def close():
        cancel.set()
        if ui['state']=='busy':win.after(200,close)
        else:win.destroy()
    def copy_path():
        win.clipboard_clear();win.clipboard_append(str(paired_inventory(ui['folder'])))
        change(copied=True)
    def open_simulator():
        # Never pass a local path, identifier, credential or inventory to the browser.
        webbrowser.open_new_tab(SIMULATOR_URL)
    def download():
        opened=webbrowser.open_new_tab(download_url(ui['update']))
        change(update_text='Downloaded? Run the new version.' if opened else 'Get it from Releases on GitHub')
    def check_update():
        version=newer_release()
        if version:messages.put(('update',version))
    c.bind('<Configure>',resized);c.bind('<Motion>',hover);c.bind('<Leave>',lambda e:hover(gone=True));c.bind('<Button-1>',click)
    c.bind('<Tab>',lambda e:tab(1));c.bind('<Shift-Tab>',lambda e:tab(-1))
    if win.tk.call('tk','windowingsystem')=='x11':c.bind('<ISO_Left_Tab>',lambda e:tab(-1))
    c.bind('<space>',activate);c.bind('<Return>',activate);c.focus_set()
    threading.Thread(target=check_update,daemon=True).start()
    win.protocol('WM_DELETE_WINDOW',close);poll();win.mainloop()

def main():
    if sys.stdout:sys.stdout.reconfigure(errors='replace')  # A narrow code page must not stop a capture.
    p=argparse.ArgumentParser(description='P5X Companion. No arguments opens the desktop app.')
    arg=p.add_mutually_exclusive_group()
    arg.add_argument('--input',type=Path,help='Local .dpapi, original inventory JSON or v2 JSON')
    arg.add_argument('--capture',choices=('ingame','title','launch'),help='Explicit one-login capture; requires local capture access')
    p.add_argument('--out',type=Path,default=ROOT/'Exports')
    p.add_argument('--formats',nargs='+',choices=FORMATS,default=DEFAULT_FORMATS)
    p.add_argument('--candidates',action='store_true',help='Include review-only set labels in the patch')
    p.add_argument('--preflight',action='store_true',help='No live traffic and no elevation')
    opt=p.parse_args()
    if opt.preflight:
        if sys.platform=='win32':core['check_frames']()
        capture('ingame',print,threading.Event(),True)
        print('Preflight passed. No capture started. A real game connection has not been tested.')
    elif opt.input or opt.capture:
        folder,_=execute(opt,lambda x:print(x,flush=True),threading.Event())
        print('Saved:',folder)
    else:
        try:gui(opt.out)
        except ImportError as e:
            raise ValueError('Tk is missing. Use --help for CLI usage or install Python with Tk.') from e
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:raise SystemExit('Stopped.')
    except Exception as err:raise SystemExit('No export: '+str(err)[:220])
