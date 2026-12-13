from pathlib import Path
import xml.etree.ElementTree as ET
import gzip
from PIL import Image,ImageOps
import sys

def prepare(source):
    dest=Path(__file__).with_name('skin')
    dest.mkdir(exist_ok=True)
    (dest/'PresetNameXR2.txt').write_bytes((source/'PresetNameXR2.txt').read_bytes())
    root=ET.fromstring((source/'Fantom-XEditorScript.xml').read_text('cp932'))
    files={p.stem.lower():p for p in source.glob('*.bmp')}
    for node in root.findall('bitmap'):
        name=node.findtext('name')
        if name.lower() not in files:
            continue
        img=Image.open(files[name.lower()]).convert('RGB')
        if node.findtext('mask')=='1':
            w,h=img.size
            vertical=img.crop((0,h-h//2,w,h))
            horizontal=img.crop((w-w//2,0,w,h))
            def mask_score(candidate):
                return len(candidate.getcolors(257) or range(258))
            if mask_score(horizontal)<mask_score(vertical):
                mask=horizontal.convert('L')
                img=img.crop((0,0,w//2,h))
            else:
                mask=vertical.convert('L')
                img=img.crop((0,0,w,h//2))
            img.putalpha(ImageOps.invert(mask))
        img.save(dest/(name+'.png'))
    for node in list(root):
        if node.tag not in ('panel','panelType','bitmap','textWriter','stringTable','numberTable'):
            root.remove(node)
    (dest/'layout.gz').write_bytes(gzip.compress(ET.tostring(root),mtime=0))
if __name__=='__main__':
    prepare(Path(sys.argv[1]))
