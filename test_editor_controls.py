"""Use real XML control hit targets and capture the outgoing SysEx offline."""
from unittest.mock import Mock,patch,ANY
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from skin_editor import Editor,Layout
from editor_sounds import presets,user_codes
from studio import Midi
from protocol import split_dump
import json

def test():
    with patch('skin_editor.tk.Canvas'),patch('skin_editor.ttk.Frame'),patch('skin_editor.ttk.Scrollbar'),patch('skin_editor.ImageTk.PhotoImage',lambda im:im):
        root=Mock()
        root.winfo_screenwidth.return_value=1920
        root.winfo_screenheight.return_value=1080
        m=Mock(reading=False)
        m.read_settings.return_value={}
        m.device.get.return_value='17'
        m.dest.get.return_value='out'
        m.source.get.return_value='in'
        e=Editor(root,m,Mock())
        e.canvas.canvasx.side_effect=lambda x:x
        e.canvas.canvasy.side_effect=lambda y:y
        def click(c,x=1,y=1):
            a,b,w,h,_=next(i for i in e.hits if c(i[-1]))
            event=SimpleNamespace(x=a+x,y=b+y)
            e.press(event)
            e.release(event)
        for xr in (True,False):
            m.instrument.get.return_value='Fantom-XR' if xr else 'Fantom-X keyboard'
            e.model_changed()
            for mode in (1,0):
                click(lambda c:c.get('valueRef')=='vs.control.mode' and c['onValue']==str(mode))
                msg=m.send.call_args.args[0]
                assert msg==bytes.fromhex('f0 41 10 00 6b 12 01 00 00 00 '+('00 7f' if mode else '01 7e')+' f7')
                assert e.layout.value('fa.setup.soundMode')==1-mode
                with patch('editor_sounds.selector') as choose:
                    click(lambda c:c.get('function')==('SelectPatch' if mode else 'SelectPerformance'))
                    choose.assert_called_once_with(e,not mode,16 if mode else None,False,ANY)
                e.read()
                assert len(m.read_blocks.call_args.args[0])==((92 if e.sound_code(16)[0]==86 else 9) if mode else 39 if xr else 55),(mode,xr,len(m.read_blocks.call_args.args[0]),e.layout.value("vs.control.entityType"))
            for k,part,addr in [(1,None,'01000001'),(0,16,'01000004'),(2,16,'01000004'),(0,17,'01000007'),(0,0,'10002004')]:
                if xr and part==17:continue
                row=next(r for r in presets() if r[0]==k)
                e.choose_sound(part,*row)
                msg=split_dump(m.send.call_args.args[0])[0]
                assert msg[6:10].hex()==addr,(part,msg.hex())
                assert tuple(msg[10:-2])==row[1]
                root.after.call_args.args[1]()
                assert len(m.read_blocks.call_args.args[0])==(9,(39 if xr else 55),92)[k]
        e.page=next(p for p in e.layout.windows if p['type']=='Keyboard')
        e.draw()
        key='vs.utility.keyboardState.channel'
        for i in range(16):
            click(lambda c:c['type']=='slider' and c.get('valueRef')==key,y=round(65*(15-i)/15))
            assert e.layout.value(key)==i
            assert any(call.kwargs.get('text')==str(i+1) for call in e.canvas.create_text.call_args_list)
        assert all(len(name)<=12 for _,_,name,_ in presets())
        assert len(presets())==1256 and len(list(user_codes((0,1,2))))==352
    with TemporaryDirectory() as tmp,patch('studio.mido.get_input_names',return_value=['IN']) as scan,patch('studio.mido.get_output_names',return_value=['OUT']):
        m=Midi.__new__(Midi)
        m.settings_path=Path(tmp)/'midi.json'
        m.root,m.setup,m.status,m.on_model_change=Mock(),Mock(),Mock(),Mock()
        for key in ('device','source','dest','instrument','notice'):
            widget=Mock()
            widget.get.return_value=''
            widget.set.side_effect=lambda value,w=widget:setattr(w.get,'return_value',value)
            setattr(m,key,widget)
        m.restore_settings()
        assert m.setup.lift.called and m.notice.get()
        m.update_settings(model='Fantom-X keyboard',device_id=20,input='IN',output='OUT',editor_scale=2)
        m.restore_settings()
        assert m.device.get()=='20' and m.instrument.get()=='Fantom-X keyboard' and not m.notice.get()
        scan.return_value=[]
        m.show_devices()
        assert 'not found' in m.notice.get() and not m.source.get()
        m.setup.reset_mock()
        m.restore_settings()
        assert m.setup.lift.called
        m.instrument.set('Fantom-XR')
        m.save_settings(SimpleNamespace(widget=m.instrument))
        assert m.read_settings()==dict(model='Fantom-XR',device_id=20,input='IN',output='OUT',editor_scale=2)
    print('Mode buttons, dropdowns, selection addresses, XR and keyboard reads, 16 channels and MIDI settings passed')
if __name__=='__main__':test()
