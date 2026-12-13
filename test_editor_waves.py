"""Verify rendered wave hit boxes, menu commands, stereo pairs and linked tones."""
from types import SimpleNamespace
from unittest.mock import Mock,patch
from skin_editor import Editor,Layout,waves
from protocol import number,split_dump

class Popup:
    def __init__(self,*a,**kw):self.entries=[]
    def add_command(self,**kw):self.entries.append(kw['command'])
    def add_cascade(self,**kw):self.entries.append(kw['menu'])
    def configure(self,**kw):self.post=kw['postcommand']
    def index(self,*a):return None
    def add_separator(self):pass
    def tk_popup(self,*a):pass
    def grab_release(self):pass
    def destroy(self):pass

def check():
    root=Mock()
    root.winfo_screenwidth.return_value=1920
    root.winfo_screenheight.return_value=1080
    midi=Mock(reading=False)
    midi.device.get.return_value='17'
    midi.read_settings.return_value={}
    midi.dest.get.return_value='test'
    e=Editor(root,midi,Mock())
    L=e.layout
    e.canvas.canvasx.side_effect=e.canvas.canvasy.side_effect=lambda x:x
    e.canvas.winfo_rootx.return_value=e.canvas.winfo_rooty.return_value=0
    calls=0
    for scale in (1,2):
        e.set_scale(scale)
        for entity,page in [(1,'Main'),(1,'PatchWG'),(2,'Main'),(2,'RhythmKeyWMT')]:
            e.page=next(p for p in L.windows if p['type']==page)
            L.values.update({'vs.control.mode':1,'vs.control.entityType':entity,'vs.control.partId':16,'vs.control.partEntityType[16]':entity})
            L.memory.clear()
            e.draw()
            hits=[hit for hit in e.hits if hit[4]['type'] in (waves.GROUP,waves.INDEX)]
            assert hits,(entity,page)
            for x,y,w,h,c in hits:
                event=SimpleNamespace(x=scale*(x+w-5),y=scale*(y+h//2),state=0)
                assert e.hit_at(*e.pointer(event))[-1]==c,(entity,page,c)
                e.press(event)
                e.release(event)
                if c['type']==waves.GROUP:
                    e.wave_popup.entries[1]()
                    assert waves.group_of(L,c)==(0,2)
                    e.press(event);e.release(event)
                    e.wave_popup.entries[0]()
                    assert waves.group_of(L,c)==(0,1)
                else:
                    leaf=e.wave_popup.entries[2]
                    leaf.post()
                    leaf.entries[4]()
                    assert L.value(c['valueRef'])==5
                    msg=midi.send.call_args.args[0]
                    split_dump(msg)
                    assert number(msg[6:10])==L.refs[L.key(c['valueRef'])][0]
                    assert msg[10:-2]==bytes([0,0,0,5])
                    e.set_parameter(c['complementValueRef'],10)
                    e.double_press(event)
                    assert L.value(c['valueRef'])==10-int(c['complementDirection'])
                calls+=1
    print(calls,'wave clicks and stereo/group checks passed')
    L.values.update({'vs.control.patchToneStateValue':5,'vs.control.rhythmWMTStateValue':5})
    for ref in ['fa.pat[16].tone[0].waveNumberL','fa.rhy[16].tone[0].wmtWaveNumberR[0]']:
        midi.send.reset_mock()
        e.set_parameter(ref,123)
        assert midi.send.call_count==2
        assert all(L.value(k)==123 for k in e.linked_refs(ref))
    print('Linked edits passed')

if __name__=='__main__':
    with patch('skin_editor.tk.Canvas'),patch('skin_editor.ttk.Frame'),patch('skin_editor.ttk.Scrollbar'),patch('skin_editor.ImageTk.PhotoImage',lambda im:im),patch('editor_waves.tk.Menu',Popup):
        check()
