"""Run using the Python environment for the target operating system."""
import os
from pathlib import Path
import sys
import subprocess

base = Path(__file__).resolve().parent
for mode in ('Sample Converter', 'Editor', 'Librarian'):
    name = 'Fantom-X ' + mode
    icon = base / 'icons' / (name + ('.icns' if sys.platform == 'darwin' else '.png'))
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed',
                    '--onedir' if sys.platform == 'darwin' else '--onefile',
                    '--name', name, '--icon', str(icon), '--collect-submodules', 'mido.backends',
                    '--hidden-import', 'rtmidi', '--add-data', 'icons' + os.pathsep + 'icons',
                    '--add-data', 'formats.json.gz' + os.pathsep + '.',
                    '--add-data', 'model.json.gz' + os.pathsep + '.',
                    '--add-data', str(base / 'manuals' / (name + ' Manual.pdf')) + os.pathsep + 'manuals',
                    '--add-data', 'menus.json' + os.pathsep + '.',
                    '--add-data', 'initial.fxl.gz' + os.pathsep + '.',
                    '--add-data', 'categories.json' + os.pathsep + '.',
                    '--add-data', 'dialogs.json' + os.pathsep + '.',
                    *(['--add-data', 'skin' + os.pathsep + 'skin'] if mode=='Editor' else []),
                    mode + '.py'], cwd=base, check=True)
