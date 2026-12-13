"""Build full-bleed, rounded macOS icon representations from the supplied artwork."""
from pathlib import Path
from PIL import Image, ImageDraw

def build_icons(folder):
    for path in folder.glob('Fantom-X *.png'):
        if path.stem.endswith('-mac'):continue
        with Image.open(path) as source:
            artwork = source.convert('RGBA')
        # All three originals share the metallic FX mark and have a bevel outside the centre.
        swatch = artwork.getpixel((90, 18))[:3]
        mark = artwork.crop((9, 29, 114, 91))
        size = 1024
        tile = Image.new('RGBA', (size, size), swatch + (255,))
        # On the coloured original the green channel isolates the silver mark from the field.
        with Image.open(folder / 'Fantom-X Sample Converter.png') as red:
            matte = red.convert('RGB').crop((9,29,114,91)).getchannel('G')
        mark.putalpha(matte.point(lambda value: min(255, value*8)))
        mark = mark.resize((826,488),Image.Resampling.LANCZOS)
        tile.alpha_composite(mark, ((size-mark.width)//2,(size-mark.height)//2))
        artwork = tile
        alpha = Image.new('L',(size,size))
        ImageDraw.Draw(alpha).rounded_rectangle((0,0,size-1,size-1),radius=220,fill=255)
        artwork.putalpha(alpha)
        artwork.resize((96,96),Image.Resampling.LANCZOS).save(folder/(path.stem+'-mac.png'))
        artwork.save(path.with_suffix('.icns'),format='ICNS')
        with Image.open(path.with_suffix('.icns')) as result:
            result.load()
            assert result.size==(size,size)
            assert result.convert('RGBA').getchannel('A').getbbox()==(0,0,size,size)

if __name__=='__main__':
    build_icons(Path(__file__).resolve().parent/'icons')
