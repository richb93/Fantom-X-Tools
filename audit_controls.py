"""Exercise each XML definition once with mocked MIDI and GUI endpoints."""
from skin_editor import *
from types import SimpleNamespace
from collections import Counter,defaultdict
from unittest.mock import Mock,patch
import csv

class Menu:
    def __init__(self,*args,**kw):self.entries=[]
    def add_command(self,**kw):self.entries.append(kw['command'])
    def tk_popup(self,*args):
        if self.entries:self.entries[0 if self.reverse else min(1,len(self.entries)-1)]()
    def grab_release(self):pass

def purpose(c,ref):
    k=c['type']
    if c.get('function'):return readable_name(c['function'])
    if ref=='vs.midiMessage.midiMessage':return 'Show last MIDI message in hex for copying'
    if ref.endswith('.detail'):return 'Open or close '+readable_name(ref.split('.')[-2])+' details'
    if ref=='vs.control.mode':return 'Switch device and panel to '+('Performance' if c['onValue']=='0' else 'Patch')
    label=readable_name(ref)
    return {'slider':'Adjust '+label,'knob':'Adjust '+label,'staticText':'Display '+label,
        'incrementButton':'Change '+label+' by '+c.get('deltaValue','1'),
        'latchButton':'Toggle '+label,'combo':'Choose '+label,'edit':'Edit '+label,
        'fantomXEditPartButton':'Open part editor','fantomXPartPatchNameStaticText':'Show and select part sound',
        'fantomXPreviewButton':'Toggle preview','fantomXSoloPartButton':'Solo or un-solo part',
        'xvToneSelectButton':'Select tone or WMT, Shift to link edits',
        'fantomXSwSlider':'Adjust active parameter according to sync switch',
        'fantomXSwStaticTextPicture':'Display switched value','fantomXMfxSelectCombo':'Select MFX algorithm',
        'keyboard':'Play and release note',waves.GROUP:'Choose wave source',
        waves.INDEX:'Select '+label+' or double-click to pair stereo waves'}.get(k,readable_name(k.replace('fantomX',''))+' '+label)

def audit():
    L=Layout()
    defs={}
    for panel,p in L.panels.items():
        for i,node in enumerate(p.findall('control'),1):
            key=f'{panel}/{i}'
            defs[key]=fields(node)
            ET.SubElement(node,'audit_id').text=key
    found={}
    views=defaultdict(set)
    def scan(model,mode,part,entity,isolated=False):
        state={'vs.control.targetModel':model,'vs.control.mode':mode,'vs.control.partId':part,
               'vs.control.entityType':entity,f'vs.control.partEntityType[{part}]':max(1,entity)}
        L.values.update(state)
        for page in L.windows:
            for x,y,c in L.walk(page):
                if 'audit_id' in c:
                    key=c['audit_id']
                    views[key].add(page.get('name',page['type']))
                    found.setdefault(key,(state,page,x,y,c,isolated))
    for m in (0,1):
        for args in [(0,0,0),(0,1,1),(0,9,2),(1,16,1),(1,16,2),(1,17,2)]:
            if not (m and args[1]==17):scan(m,*args)
    conditions=[]
    for p in L.panels.values():
        for cond in p.findall('openCondition'):
            conditions.append((p,cond))
            p.remove(cond)
    scan(0,1,16,1,True)
    for panel,cond in conditions:panel.append(cond)
    base=L.values.copy()
    root=Mock()
    root.winfo_screenwidth.return_value=1920
    root.winfo_screenheight.return_value=1080
    midi=Mock(reading=False)
    midi.device.get.return_value='17'
    midi.read_settings.return_value={}
    midi.dest.get.return_value='test'
    status=Mock()
    e=Editor(root,midi,status,L,draw_initial=False)
    e.canvas.canvasx.side_effect=e.canvas.canvasy.side_effect=lambda x:x
    e.canvas.winfo_rootx.return_value=e.canvas.winfo_rooty.return_value=0
    e.redraw=Mock()
    from array import array
    from sample_audio import Sound
    from fax import FaxLayout
    from editor_samples import V,M
    e.samples.document=(FaxLayout(json.loads(gzip.decompress((ROOT/'model.json.gz').read_bytes()))['fax_sections']),gzip.decompress((SKIN/'initial.fax.gz').read_bytes()))
    e.samples.player=Mock(tmp=None)
    e.close_panel=Mock()
    def opening(page):e.windows[page.get('name',page['type'])]=Mock()
    e.open_window=Mock(side_effect=opening)
    rows=[]
    for key,raw in defs.items():
        kind=raw['type']
        result='Not instantiated'
        detail=''
        ref=raw.get('valueRef',raw.get('waveGroupTypeValueRef',raw.get('activeValueRef','')))
        scope='Not reached'
        if key in found:
            state,page,x,y,c,isolated=found[key]
            scope='Conditional template' if isolated else 'Panel instance'
            L.values={**base,**state}
            L.memory.clear()
            sample=page['type'].startswith(('Sample','Multisample'))
            e.samples.d=L.values
            if sample:
                e.samples.bank.clear()
                e.samples.bank[1]=Sound('Test',array('h',[10,-500])*512)
                e.samples.select(1)
                e.samples.set_points([64*i for i in range(1,16)])
                e.samples.choose_key(63,True)
                e.samples.zone('Assign',[],root)
                e.samples.player.reset_mock()
                e.close_panel.reset_mock()
            if page['type'] in ('PerformPatchEdit','PerformRhythmEdit'):
                L.values.update({'vs.control.mode':0,'vs.control.partId':0,
                                 'vs.control.entityType':1 if page['type']=='PerformPatchEdit' else 2})
            if key.startswith('MFXDestination/'):
                c={**c,'stringTableRef':'equalizer-destinationTable'}
                scope='Conditional template (Equalizer)'
            e.windows.clear()
            e.page=page
            L.walk=lambda inst:[(x,y,c)]
            for obj in (midi,e.canvas,e.open_window,status,e.redraw):obj.reset_mock()
            try:
                e.draw()
                if kind in ('staticText','picture','envelope','fadeRange','staticTextPicture','fantomXSwStaticTextPicture'):
                    result='Display drawn' if any([e.canvas.create_text.called,e.canvas.create_image.called,e.canvas.create_line.called]) else 'Display missing'

                elif kind in ('bias','fantomXLfoControl'):result='Graph drawn' if e.canvas.create_line.called else 'Graph missing'
                elif not e.hits and sample and ('StatusControl' in kind or 'NamePrefix' in kind):
                    result='Display drawn' if e.canvas.create_text.called else 'Display missing'
                elif not e.hits:result='No click target'
                elif sample:
                    xx,yy,w,h,hit=e.hits[-1]
                    assert w>0 and h>0,'Empty hit area'
                    Menu.reverse=False
                    event=SimpleNamespace(x=x+w//2,y=y+(int(c['rowHeight'])+1 if 'rowHeight' in c else h//2),state=0)
                    with patch('editor_samples.Menu',Menu),patch('tkinter.simpledialog.askstring',return_value='TEST'),patch('tkinter.simpledialog.askinteger',return_value=1),patch('tkinter.simpledialog.askfloat',return_value=1.),patch('tkinter.messagebox.askokcancel',return_value=True),patch('tkinter.messagebox.askyesno',return_value=True):
                        e.press(event)
                        e.release(event)
                    result='Local sample callback ran' if e.redraw.called else 'No action observed'
                    if e.samples.player.play.called:result='Local playback requested'
                    if e.open_window.called:result='Window requested'
                    if status.set.called:detail=status.set.call_args.args[0]
                elif kind in (waves.GROUP,waves.INDEX):
                    if kind==waves.GROUP:e.set_group(c,(0,2))
                    else:e.set_parameter(c['valueRef'],5)
                    assert midi.send.called
                    result='Wave edit sent'
                elif kind=='keyboard':
                    e.press(SimpleNamespace(x=x+8,y=y+78,state=0))
                    e.stop_note()
                    assert midi.connect.return_value.send.call_count==2
                    result='Note on and off'
                else:
                    xx,yy,w,h,hit=e.hits[-1]
                    target=L.key(hit.get('valueRef',hit.get('activeValueRef','')))
                    if w<=0 or h<=0:raise ValueError('No clickable area')
                    if kind=='incrementButton' and target in L.refs:
                        a,f=L.refs[target]
                        L.memory.update(enumerate(encode(f,str((f[3]+f[4])//2)),a))
                    with patch('editor_sounds.selector') as sounds,patch('skin_editor.simpledialog.askstring',return_value='TEST'):
                        for u,v in [(0,0),(w-1,h-1)]:
                            Menu.reverse=bool(u or v)
                            event=SimpleNamespace(x=x+u,y=y+v,state=0)
                            e.press(event)
                            e.release(event)
                            if midi.send.called or sounds.called or midi.read_blocks.called or e.open_window.called or status.set.called:break
                        if sounds.called:result='Sound selector requested'
                        elif midi.read_blocks.called:result='Read requested'
                        elif e.open_window.called:result='Window requested'
                        elif midi.send.called:
                            msg=midi.send.call_args.args[0]
                            split_dump(msg)
                            if target in L.refs:assert number(msg[6:10])==L.refs[target][0],target
                            result='MIDI edit sent'
                        elif status.set.called:
                            detail=status.set.call_args.args[0]
                            result='Unsupported'
                        elif raw.get('function')=='SelectRhythmKey' and e.redraw.called:result='Key selector ran'
                        elif target.startswith('vs.') and e.redraw.called:result='View handler ran'
                        elif target.startswith('fa.utility.sample'):result='Missing sample data'
                        else:result='No action observed'
                for call in midi.send.call_args_list:split_dump(call.args[0])
            except Exception as exc:
                result='Error'
                detail=str(exc)
        rows.append((key,', '.join(sorted(views[key])),raw.get('position'),kind,ref or raw.get('function',''),purpose(raw,ref),scope,result,detail))
    return rows

if __name__=='__main__':
    with patch('skin_editor.tk.Canvas'),patch('skin_editor.ttk.Frame'),patch('skin_editor.ttk.Scrollbar'),patch('skin_editor.ImageTk.PhotoImage',lambda im:im),patch('skin_editor.tk.Menu',Menu):
        rows=audit()
    print(len(rows),Counter(row[7] for row in rows))
    with (ROOT.parent/'Editor-Control-Audit.csv').open('w',encoding='utf-8-sig',newline='') as out:
        writer=csv.writer(out)
        writer.writerow(['XML panel / control','Window','Position','Type','Reference or command','Intended function','Coverage','Offline result','Notes'])
        writer.writerows(rows)
