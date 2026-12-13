"""Headless panel scaling and settings regression checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock,patch
import skin_editor as skin
from studio import Midi

def check():
    with TemporaryDirectory() as d, patch.object(skin.tk,'Canvas'), \
            patch.object(skin.ttk,'Frame'), patch.object(skin.ttk,'Scrollbar'), \
            patch.object(skin.ImageTk,'PhotoImage',lambda image:image):
        m=Midi.__new__(Midi)
        m.settings_path=Path(d)/'midi.json'
        m.update_settings(device_id=22,input='IN',output='OUT',model='Fantom-XR')
        root=Mock()
        root.winfo_screenwidth.return_value=1920
        root.winfo_screenheight.return_value=1080
        m.dest=Mock()
        m.dest.get.return_value=''
        e=skin.Editor(root,m,Mock())
        size=e.panel_size
        assert e.scale==1
        keyboard=next(p for p in e.layout.windows if p['type']=='Keyboard')
        child=skin.Editor(root,m,e.status,e.layout,keyboard,e)
        e.windows['Keyboard']=child
        cs=child.panel_size
        images={key:im.size for key,im in e.photos.items()}
        e.set_scale(2)
        assert e.panel_size==tuple(2*x for x in size)
        assert child.panel_size==tuple(2*x for x in cs)
        assert all(e.photos[k].size==(w*2,h*2) for k,(w,h) in images.items())
        assert m.read_settings()==dict(device_id=22,input='IN',output='OUT',model='Fantom-XR',editor_scale=2)
        child.canvas.canvasx.side_effect=lambda x:x+40
        child.canvas.canvasy.side_effect=lambda y:y+4
        x,y,_,_,_=next(hit for hit in child.hits if hit[4]['type']=='keyboard')
        child.press(SimpleNamespace(x=2*(x+8)-40,y=2*(y+80)-4))
        assert child.playing[2]==36
        child.stop_note()
        m.preferred=('IN','OUT')
        m.device=Mock()
        m.device.get.return_value='24'
        m.source=m.notice=m.status=m.instrument=Mock()
        m.instrument.get.return_value='Fantom-XR'
        m.update_notice=Mock()
        m.save_settings(SimpleNamespace(widget=m.device))
        assert m.read_settings()['editor_scale']==2
        restored=skin.Editor(root,m,e.status)
        assert restored.scale==2
        for scale in (2,1):
            restored.set_scale(scale)
            for page in e.layout.windows:
                restored.page=page
                restored.draw()
                restored.canvas.reset_mock()
        e.set_scale(1)
        assert e.panel_size==size and child.panel_size==cs and m.read_settings()['editor_scale']==1
        print(len(e.layout.windows),'panels at both sizes, keyboard, persistence passed',size)

if __name__=='__main__':
    check()
