"""Render the shared compact toolbar glyphs."""
from pathlib import Path
from PIL import Image, ImageDraw

def render(folder):
    for index in range(12):
        image=Image.new('RGBA',(96,96))
        pen=ImageDraw.Draw(image)
        ink='#ffffff'
        def line(*points):
            pen.line([(4*x,4*y) for x,y in points],fill=ink,width=7,joint='curve')
        def box(x,y,r,b,fill=None):
            pen.rounded_rectangle((4*x,4*y,4*r,4*b),radius=6,outline=ink,width=7,fill=fill)
        def circle(x,y,r,b):
            pen.ellipse((4*x,4*y,4*r,4*b),outline=ink,width=7)
        if index==0:
            line((5,3),(14,3),(19,8),(19,21),(5,21),(5,3))
            line((14,3),(14,8),(19,8));line((9,14),(15,14));line((12,11),(12,17))
        elif index==1:
            line((2,17),(2,6),(9,6),(11,9),(20,9),(20,11))
            line((3,19),(6,11),(22,11),(19,19),(3,19))
        elif index==2:
            line((4,3),(16,3),(20,7),(20,21),(4,21),(4,3))
            box(8,3,15,9);box(8,14,16,21)
        elif index==3:
            line((9,4),(3,10),(9,15));line((4,10),(13,10),(17,11),(20,14),(20,17),(18,20))
        elif index==4:
            circle(2,15,9,22);circle(15,15,22,22)
            line((7,16),(19,3));line((17,16),(5,3))
        elif index==5:
            box(3,3,14,17);box(9,7,21,21,'#202934')
        elif index in (6,7):
            box(4,5,20,21);box(9,3,15,7,'#202934')
            line((8,14),(16,14))
            if index==6:line((12,10),(12,18))
            else:line((13,11),(16,14),(13,17))
        elif index==8:
            line((3,6),(21,6));box(9,3,15,6);line((6,7),(7,21),(17,21),(18,7))
            line((10,10),(10,17));line((14,10),(14,17))
        elif index==9:
            circle(2,2,22,22);line((8,9),(9,7),(13,7),(15,9),(15,11),(12,13),(12,15))
            pen.ellipse((44,66,52,74),fill=ink)
        else:
            line((3,5),(11,19));line((11,5),(3,19))
            if index==10:
                line((14,8),(18,5),(18,19));line((14,19),(22,19))
            else:
                line((14,8),(15,6),(17,5),(20,5),(22,7),(22,10),(14,19),(22,19))
        glyph=image.resize((28,28),Image.Resampling.LANCZOS)
        for state,background in [('', '#202934'),('-active','#354f66'),('-pressed','#0b1926'),('-disabled','#60666d')]:
            face=Image.new('RGBA',(32,32),background)
            symbol=glyph.copy()
            if state=='-disabled':
                symbol.putalpha(symbol.getchannel('A').point(lambda a:a*2//3))
            face.alpha_composite(symbol,(2,2))
            face.save(folder/f'toolbar-{index}{state}.png')

if __name__=='__main__':
    render(Path(__file__).with_name('icons'))
