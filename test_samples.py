"""Exercise full sample panels, WAV edits, FAX serialization and offline MIDI."""
from array import array
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from types import SimpleNamespace
from pathlib import Path
import gzip,json
from skin_editor import Editor,Layout,SKIN,ROOT
from editor_samples import V,M,Z,Sound,spans
from editor_tools import initialize,synchronize
from fax import FaxLayout
from protocol import split_dump,number

def run():
    model=json.loads(gzip.decompress((ROOT/'model.json.gz').read_bytes()))
    fax=FaxLayout(model['fax_sections'])
    raw=gzip.decompress((SKIN/'initial.fax.gz').read_bytes())
    root=Mock()
    root.winfo_screenwidth.return_value=1920
    root.winfo_screenheight.return_value=1080
    midi=Mock(reading=False,writing=False)
    midi.device.get.return_value='17'
    midi.dest.get.return_value=''
    midi.read_settings.return_value={}
    e=Editor(root,midi,Mock(),Layout(model),draw_initial=False)
    e.canvas.canvasx.side_effect=e.canvas.canvasy.side_effect=lambda x:x
    L=e.layout
    L.memory=fax.read_memory(raw,L.groups.values())
    s=e.samples
    s.document=(fax,raw)
    sound=Sound('Demo',array('h',[-500,200,100,-150])*700,44100,2)
    s.bank[1]=sound
    s.select(1)
    s.marker('startIndex',10)
    s.marker('endIndex',100)
    s.marker('loopIndex',30)
    s.set_points([200,400])
    v=lambda k:L.value(M+k)
    assert sound.modify('Truncate',v)[0].frames==91
    assert max(map(abs,sound.modify('Normalize',v)[0].data))==32767
    assert sound.modify('Amp',v)[0].data==sound.data
    assert sound.modify('Emphasis',v)[0].data!=sound.data
    assert sound.modify('TimeStretch',v)[0].data==sound.data
    L.values[M+'timeStretch.rate']=150000
    assert sound.modify('TimeStretch',v)[0].frames==2100
    assert [p.frames for p in sound.modify('Chop',v,s.points)]==[200,200,1000]
    with TemporaryDirectory() as d:
        path=Path(d)/'smpl0001.wav'
        sound.save(path)
        copy=Sound.load(path)
        assert copy==sound
    for bank in (0,1):
        L.values[Z+'currentMultisampleBank']=bank
        L.values[Z+'currentMultisampleIndex']=127
        s.choose_key(60)
        s.zone('Assign',[],root)
        try:s.zone('ShiftCurrentZone',[1,-1],root)
        except ValueError:pass
        else:raise AssertionError('Shrank a single-note zone')
        s.choose_key(65,True)
        s.zone('Assign',[],root)
        s.zone('ShiftCurrentZone',[0,1],root)
        assert [61,66,(2,1,0)] in spans(s.notes())
        output=fax.dump(raw,L.memory)
        s.document=(fax,output)
        L.memory=fax.read_memory(output,L.groups.values())
        assert [61,66,(2,1,0)] in spans(s.notes())
    for scale in (1,2):
        e.scale=scale
        for page in L.windows:
            if not page['type'].startswith(('Sample','Multisample')):continue
            e.page=page
            e.draw()
            assert e.hits
            for x,y,w,h,c in e.hits:
                assert w>0 and h>0,c
            if page['type']=='SampleView':
                x,y,w,h,c=next(hit for hit in e.hits if hit[-1].get('valueRef','').endswith('.level') and hit[-1]['type']=='slider')
                event=SimpleNamespace(x=(x+w//2)*scale,y=(y+h//2)*scale,state=0)
                e.press(event)
                e.release(event)
                assert 60<=sound.params['level']<=68
    assert not midi.send.called
    e.page=L.windows[0]
    e.redraw=Mock()
    with patch('tkinter.messagebox.askokcancel',return_value=True),patch('studio.TransferProgress'):
        for model_id in [0,1]:
            L.values['vs.control.targetModel']=model_id
            midi.dest.get.return_value=''
            for name in ('Patch','Performance','Rhythm Set','Rhythm Set Key'):initialize(e,name)
            midi.dest.get.return_value='test'
            midi.send.reset_mock()
            queue=[]
            root.after.side_effect=lambda ms,fn:queue.append(fn)
            synchronize(e)
            while queue:queue.pop(0)()
            assert not midi.writing and midi.send.call_count>100
            for call in midi.send.call_args_list:
                msg=call.args[0]
                split_dump(msg)
                addr=number(msg[6:10])
                assert addr in {row[0] for row in L.groups.values()}
                assert addr<0x4000000
            assert midi.read_blocks.called
            print('XR' if model_id else 'X',midi.send.call_count,'temporary packets')
    print('Sample and document checks passed.')

if __name__=='__main__':
    with patch('skin_editor.tk.Canvas'),patch('skin_editor.ttk.Frame'),patch('skin_editor.ttk.Scrollbar'),patch('skin_editor.ImageTk.PhotoImage',lambda im:im):run()
