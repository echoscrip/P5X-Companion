"""Build deterministic, allowlisted source downloads; never recurse into exports."""
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / 'dist'
KIT = ('LICENSE', 'README.md', 'inventory.schema.json', 'example.json', 'read.py', 'read.mjs')
LIVE = ('P5X Companion.cmd', 'P5X Companion.command', 'companion.py', 'reader.py',
        'capture_unix.py', 'catalog.json', 'inventory.schema.json', 'Browse.html', 'README.md',
        'test_companion.py', 'docs/waiting.svg', 'docs/ready.svg')


def text(relative):
    source = ROOT / relative
    if not source.is_file() or source.is_symlink():
        raise ValueError('Expected a regular source file: '+relative)
    return source.read_text(encoding='utf-8')


def build_zip(name, files):
    path = OUTPUT / name
    expected = {}
    with zipfile.ZipFile(path,'w') as archive:
        for label, content in files.items():
            entry = zipfile.ZipInfo(label)
            entry.create_system = 3
            entry.external_attr = (0o100755 if label.endswith('.command') else 0o100644) << 16
            if label.endswith('.cmd'):
                content = content.replace('\n','\r\n')
            expected[label] = content.encode('utf-8')
            archive.writestr(entry, expected[label])
    with zipfile.ZipFile(path) as check:
        if check.namelist()!=list(files) or check.testzip() or any(check.read(n)!=v for n,v in expected.items()):
            raise ValueError('Bundle verification failed.')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    line = digest+'  '+name+'\n'
    path.with_suffix('.zip.sha256').write_bytes(line.encode('ascii'))
    print(line.rstrip())


def build():
    OUTPUT.mkdir(exist_ok=True)
    if hashlib.sha256(text('reader.py').encode()).hexdigest().upper() not in text('companion.py'):
        raise ValueError('Reader integrity check mismatch.')
    # A stale version would offer every player the release they already run.
    version = re.search(r"^VERSION='([0-9.]+)'$", text('companion.py'), re.M).group(1)
    if f'AssemblyVersion("{version}.0")' not in text('Launcher.cs'):
        raise ValueError('Launcher and app versions disagree.')
    build_zip('P5X-Companion-Live.zip', {'P5X Companion/'+name:text(name) for name in LIVE})
    build_zip('P5X-Inventory-Kit.zip', {'P5X Inventory Kit/'+name:text('interop/'+name) for name in KIT})
    data = json.loads(text('catalog.json'))
    public = {group:{k:{key:row[key] for key in keys} for k,row in data[group].items()}
              for group,keys in [('characters',('name','characterId')),('sets',('name','match'))]}
    catalog = json.dumps(public,separators=(',',':')).replace('<',r'\u003c')
    template = text('offline/Companion.html')
    if template.count('/*CATALOG*/null') != 1:
        raise ValueError('Invalid offline template.')
    build_zip('P5X-Companion.zip', {'P5X Companion.html':template.replace('/*CATALOG*/null',catalog),
                                    'README.txt':text('offline/README.md')})


if __name__=='__main__':
    build()
