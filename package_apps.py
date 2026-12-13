"""Smoke-test all three frozen applications and package native downloads."""
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

root = Path(__file__).resolve().parent
dist = root / 'dist'
out = root / 'packages'
names = ['Fantom-X ' + app for app in ('Editor', 'Librarian', 'Sample Converter')]


def package():
    out.mkdir(exist_ok=True)
    for name in names:
        if sys.platform == 'darwin':
            bundle = dist / (name + '.app')
            subprocess.run(['codesign', '--verify', str(bundle)], check=True)
            executable = bundle / 'Contents' / 'MacOS' / name
        else:
            executable = dist / (name + ('.exe' if sys.platform == 'win32' else ''))
        subprocess.run([str(executable), '--self-test'], check=True, timeout=120)
    if sys.platform == 'darwin':
        subprocess.run(['zip', '-qry', '-y', str(out / 'FantomX-macOS-arm64.zip'),
                        *(name + '.app' for name in names)], cwd=dist, check=True)
    elif sys.platform == 'win32':
        with zipfile.ZipFile(out / 'FantomX-Windows-x64.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.write(dist / (name + '.exe'), name + '.exe')
    else:
        with tarfile.open(out / 'FantomX-Linux-x64.tar.gz', 'w:gz') as archive:
            for name in names:
                archive.add(dist / name, arcname=name)


if __name__ == '__main__':
    package()
