"""Smoke-test all three frozen applications and package native downloads."""
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig
import struct
import tarfile
import zipfile

root = Path(__file__).resolve().parent
dist = root / 'dist'
out = root / 'packages'
names = ['Fantom-X ' + app for app in ('Editor', 'Librarian', 'Sample Converter')]


def package():
    out.mkdir(exist_ok=True)
    if sys.platform == 'win32':
        arch = {'win-arm64': 'arm64', 'win-amd64': 'x64'}[sysconfig.get_platform()]
    elif sys.platform == 'darwin':
        machine = platform.machine()
        arch = {'arm64': 'arm64', 'x86_64': 'x64'}[machine]
    for name in names:
        if sys.platform == 'darwin':
            bundle = dist / (name + '.app')
            subprocess.run(['codesign', '--verify', str(bundle)], check=True)
            executable = bundle / 'Contents' / 'MacOS' / name
            actual = subprocess.check_output(['lipo', '-archs', str(executable)], text=True).strip()
            if actual != machine:
                raise RuntimeError(f'{name} has architecture {actual}, expected {machine}')
        else:
            executable = dist / (name + ('.exe' if sys.platform == 'win32' else ''))
        if sys.platform == 'win32':
            with executable.open('rb') as binary:
                binary.seek(60)
                binary.seek(struct.unpack('<I', binary.read(4))[0])
                signature, machine = struct.unpack('<4sH', binary.read(6))
                expected = {'arm64': 0xAA64, 'x64': 0x8664}[arch]
                if signature != b'PE\0\0' or machine != expected:
                    raise RuntimeError(f'{name} is not a native {arch} executable')
        subprocess.run([str(executable), '--self-test'], check=True, timeout=120)
    if sys.platform == 'darwin':
        archive = out / f'Fantom-X-Tools-macOS-{arch}.zip'
        archive.unlink(missing_ok=True)
        subprocess.run(['zip', '-qry', '-y', str(archive),
                        *(name + '.app' for name in names)], cwd=dist, check=True)
    elif sys.platform == 'win32':
        with zipfile.ZipFile(out / f'Fantom-X-Tools-Windows-{arch}.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.write(dist / (name + '.exe'), name + '.exe')
    else:
        with tarfile.open(out / 'Fantom-X-Tools-Linux-x64.tar.gz', 'w:gz') as archive:
            for name in names:
                archive.add(dist / name, arcname=name)


if __name__ == '__main__':
    package()
