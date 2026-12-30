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
MESSAGES={
    'starting':'Checking the client and Windows Packet Monitor...',
    'ready':'READY: Log out to the title screen and back in. Keep this client open.',
    'checking':'Checking the in-game connection. Stay signed in for now.',
    'waiting-login':'READY: Log in to the game in this client.',
    'waiting-bulk':'Waiting for the incoming game data...',
    'receiving':'Receiving the login. Please stay in game.',
    'validating':'Checking for a complete card list...'}
FAIL={
    41:'The reader changed; no capture started.',42:'Use a signed 64-bit Python 3.14 installation from python.org.',
    43:'Open one PC client before starting a capture.',44:'Administrator rights needed. The Windows prompt was cancelled or failed.',
    'not-ingame':'No open in-game connection. Use title mode if you are signed out.',
    'not-at-title':'Already in? Log out to the title screen first, or choose Signed in now.',
    'wrong game client':'This is not the supported PC client.',
    'client':'The client is unavailable.', 'no-baseline':'No network traffic from the game was seen.',
    'stopped':'Capture stopped or game closed.', 'timed-out':'Stopped after waiting for a login.',
    'ambiguous':'More than one eligible channel. Wait for the main screen and try in-game mode.',
    'incomplete':'Capture interrupted. Log out to the title screen, start the export again, then log in.',
    'no-list':'No complete login found. Start the export before logging in. If this repeats, this game version may not be supported yet.'}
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
        if not check_only:log('Checking the helper. Approve the Windows prompt, then wait for READY.')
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
    log('Waiting up to 5 minutes for the game. Open the PC client and stay at the title screen.')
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
        log('Reading local sample. No game connection or elevation needed.')
        raw=read_input(Path(opt.input))
    ensure(not cancel.is_set(),'Cancelled.')
    log('Validating inventory and writing selected formats...')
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

def default_sample():
    return None
def gui(out=None):
    import tkinter as tk
    from tkinter import ttk,filedialog
    import webbrowser
    win=tk.Tk(); win.title('P5X Companion'); win.geometry('725x635');win.minsize(660,615)
    top=tk.Frame(win,bg='#242229');top.pack(fill='x')
    tk.Label(top,text='Companion    /    Card inventory',bg='#242229',fg='white',font=('Segoe UI',16,'bold'),pady=13,padx=21).pack(anchor='w')
    frame=ttk.Frame(win,padding=(23,13));frame.pack(fill='both',expand=True)
    def heading(t):ttk.Label(frame,text=t,font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(8,4))
    def line():
        r=ttk.Frame(frame);r.pack(fill='x',pady=4);return r
    heading('1   Source')
    row=line();mode=tk.StringVar(value='file');src=tk.StringVar(value=str(default_sample() or ''))
    output=tk.StringVar(value=str(out or ROOT/'Exports'))
    for val,name in [('file','Saved sample / JSON'),('ingame','Signed in now'),('title','At title screen'),('launch','Wait for launch')]:
        ttk.Radiobutton(row,text=name,variable=mode,value=val).pack(side='left',padx=(0,20))
    row=line()
    def select():
        x=filedialog.askopenfilename(filetypes=[('Inventory','*.dpapi *.json')])
        if x:src.set(x);mode.set('file')
    ttk.Entry(row,textvariable=src).pack(side='left',fill='x',expand=True)
    ttk.Button(row,text='Browse...',command=select).pack(side='right',padx=(10,0))
    helptext=tk.StringVar()
    def explain(*args):
        warning='Unofficial tool. Live capture may put your account at risk. ' if mode.get()!='file' else ''
        helptext.set(warning+{'file':'Offline replay. No login, network or administrator rights needed.',
        'ingame':'Already in? Wait for READY, then log out to the title screen and back in.',
        'launch':'Start export, then open the game within five minutes. Do not go into the game until you see READY.',
        'title':'Do not go into the game yet. Wait for READY at the title screen, then log in.'}[mode.get()])
    mode.trace_add('write',explain);explain()
    ttk.Label(frame,textvariable=helptext,foreground='#55555d',wraplength=620).pack(anchor='w')
    heading('2   Outputs')
    fmt={}
    for n,(k,label) in enumerate([('simulator','Simulator · equipped sets only'),('inventory','Inventory JSON · cards, roster, gear'),('web','Offline browser viewer'),('csv','Cards, wearers and sets CSV'),('protected','Windows-protected inventory copy')]):
        if k not in FORMATS:continue
        if n%2==0:row=line()
        fmt[k]=tk.BooleanVar(value=k in DEFAULT_FORMATS)
        ttk.Checkbutton(row,text=label,variable=fmt[k],width=36).pack(side='left')
    maybe=tk.BooleanVar(value=False)
    ttk.Checkbutton(frame,text='Include candidate set names in simulator import (review Sets.csv first)',variable=maybe).pack(anchor='w',pady=4)
    ttk.Label(frame,text='Each run reads one login or saved file. Live capture on macOS and Linux is experimental.',
              foreground='#55555d',wraplength=630).pack(anchor='w')
    heading('3   Export folder')
    row=line()
    def choose():
        v=filedialog.askdirectory()
        if v:output.set(v)
    ttk.Entry(row,textvariable=output).pack(side='left',fill='x',expand=True)
    ttk.Button(row,text='Choose...',command=choose).pack(side='right',padx=(10,0))
    status=tk.StringVar(value='Ready for offline export. Live mode runs only when selected.')
    status_line=tk.Label(frame,textvariable=status,font=('Segoe UI',10,'bold'),fg='#9a1b35',justify='left',wraplength=625,anchor='w')
    status_line.pack(fill='x',pady=(12,7))
    messages=queue.Queue();cancel=threading.Event();last=[None];busy=[False]
    def worker(options):
        try:messages.put(('ok',execute(options,lambda t:messages.put(('status',t)),cancel)))
        except Exception as e:messages.put(('error',str(e)[:220]))
    def offer_update(version):
        bar=tk.Frame(win,bg='#fff1cc');bar.pack(fill='x',after=top)
        text=tk.StringVar(value=f'Version {version} is available. You have {VERSION}.')
        def download():
            opened=webbrowser.open_new_tab(download_url(version))
            text.set('Download opened. Run the new version next.' if opened else 'No browser opened. See Releases on GitHub.')
        ttk.Button(bar,text='Later',command=bar.destroy).pack(side='right',padx=(0,21))
        ttk.Button(bar,text="What's new",command=lambda:webbrowser.open_new_tab(f'{RELEASES_URL}/tag/v{version}')).pack(side='right',padx=8)
        ttk.Button(bar,text='Download update',command=download).pack(side='right')
        tk.Label(bar,textvariable=text,bg='#fff1cc',fg='#242229',pady=9,padx=21).pack(side='left')
    def check_update():
        version=newer_release()
        if version:messages.put(('update',version))
    def poll():
        while not messages.empty():
            kind,data=messages.get_nowait()
            if kind=='status':status.set(data);continue
            if kind=='update':offer_update(data);continue
            busy[0]=False;start.config(state='normal');stop.config(state='disabled')
            if kind=='ok':
                data,note=data
                summary=archive_summary(note)
                last[0]=data;show.config(state='normal');status_line.config(fg='#146247')
                if (data/'Inventory.json').is_file() and paired_inventory(data).is_file():
                    link.config(state='normal');copy.config(state='normal')
                    summary+='\nLink this file once, then use Live import to review new logins.'
                    location.set(str(paired_inventory(data)))
                status.set(summary)
            else:
                status.set('Not exported: '+data);status_line.config(fg='#9a1b35')
        win.after(100,poll)
    def launch():
        fs=[k for k,v in fmt.items() if v.get()]
        if not fs or not output.get().strip() or (mode.get()=='file' and not src.get()):
            status.set('Choose an input, at least one format and an output folder.');return
        opts=argparse.Namespace(input=src.get(),capture=None if mode.get()=='file' else mode.get(),formats=fs,
                                candidates=maybe.get(),out=output.get())
        start.config(state='disabled');stop.config(state='normal');show.config(state='disabled')
        link.config(state='disabled');copy.config(state='disabled');location.set('')
        busy[0]=True;cancel.clear();status_line.config(fg='#9a1b35')
        threading.Thread(target=worker,args=(opts,),daemon=True).start()
    def close():
        cancel.set()
        if busy[0]:win.after(200,close)
        else:win.destroy()
    row=line()
    start=ttk.Button(row,text='Start export',command=launch);start.pack(side='left')
    stop=ttk.Button(row,text='Cancel',command=cancel.set,state='disabled');stop.pack(side='left',padx=8)
    show=ttk.Button(row,text='Open result folder',command=lambda:open_folder(last[0]),state='disabled')
    show.pack(side='right')
    heading('4   Pair with Revelation Cards')
    location=tk.StringVar()
    ttk.Entry(frame,textvariable=location,state='readonly').pack(fill='x')
    def copy_path():
        win.clipboard_clear()
        win.clipboard_append(location.get())
        status.set('Path copied. Choose Link inventory file in Cards and select Inventory.json.')
    def open_simulator():
        # Never pass a local path, identifier, credential or inventory to the browser.
        if not webbrowser.open_new_tab(SIMULATOR_URL):
            status.set('Open p5x-simulator.com and choose Revelation Cards.')
    row=line()
    ttk.Button(row,text='Open simulator',command=open_simulator).pack(side='left')
    copy=ttk.Button(row,text='Copy file path',command=copy_path,state='disabled')
    copy.pack(side='left',padx=8)
    link=ttk.Button(row,text='Show linked inventory',command=lambda:open_folder(paired_inventory(last[0]).parent),state='disabled')
    link.pack(side='right')
    win.update_idletasks()
    win.geometry(f"{max(725,win.winfo_reqwidth()+18)}x{max(645,win.winfo_reqheight()+70)}")
    threading.Thread(target=check_update,daemon=True).start()
    win.protocol('WM_DELETE_WINDOW',close);poll();win.mainloop()

def main():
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
