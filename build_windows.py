"""Package the optional Windows launcher with Roslyn, without repacking Python."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys

BASE = Path(__file__).resolve().parent
FILES = ('companion.py', 'reader.py', 'catalog.json', 'Browse.html')
NAME = 'p5x-companion-pktmon-x64.exe'


def main():
    if sys.platform != 'win32':
        raise SystemExit('Use Windows with Visual Studio Build Tools and .NET Framework 4.8.')
    finder = Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    lines = subprocess.check_output([finder, '-latest', '-products', '*', '-find',
                                     r'MSBuild\**\Roslyn\csc.exe'], text=True, timeout=30).splitlines()
    if not lines:
        raise SystemExit('Roslyn was not found. Install the .NET desktop build tools.')
    output = BASE/'dist'/NAME
    output.parent.mkdir(exist_ok=True)
    for name in FILES:
        path = BASE/name
        if not path.is_file() or path.is_symlink():
            raise ValueError('Missing regular file: '+name)
    digest = hashlib.sha256((BASE/'reader.py').read_bytes()).hexdigest().upper()
    if digest not in (BASE/'companion.py').read_text(encoding='utf-8'):
        raise ValueError('Reader integrity mismatch.')
    args = [lines[0], '/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/deterministic+',
            '/warnaserror+', '/reference:System.Windows.Forms.dll', '/out:dist/'+NAME,
            *(f'/resource:{name},{name}' for name in FILES), 'Launcher.cs']
    subprocess.run(args, check=True, cwd=BASE, timeout=60)
    sha = hashlib.sha256(output.read_bytes()).hexdigest()
    line = f'{sha}  {NAME}\n'
    output.with_suffix('.exe.sha256').write_bytes(line.encode('ascii'))
    print(line.rstrip())


if __name__ == '__main__':
    main()
