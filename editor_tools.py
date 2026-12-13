"""Editor document commands and parameter graphs."""
import math
from tkinter import filedialog,messagebox
from pathlib import Path
from protocol import packet,number,digits,split_dump
from fxl import initial_bank,record_blocks,BLOCK_COUNTS
from librarian_midi import transfer_indices
from editor_sounds import read_user_names

def graph(editor,c,x,y,w,h):
    L=editor.layout
    def val(key):return L.value(c[key+'ValueRef'])
    if c['type']=='bias':
        pivot=val('position')/127
        gain=(val('level')-64)/10
        direction=val('direction')
        def sample(t):
            d=t-pivot
            return gain*(max(-d,0),max(d,0),abs(d),d)[direction%4]
        editor.canvas.create_line(x+pivot*w,y,x+pivot*w,y+h,fill='#367486')
    else:
        shape=val('waveform')
        delay=min(.85,val('delayTime')/160)
        rate=1+val('rate')/19
        offset=(val('offset')-2)*.2
        fade=val('fadeTime')/127
        mode=val('fadeMode')
        def sample(t):
            if t<delay:return offset
            z=(t-delay)*rate
            u=z%1
            a=math.sin(u*math.tau)
            random_value=lambda j:math.sin(j*317.91+1.2)
            step=L.value(c['stepValueRef']+str(1+int(u*16)))
            values=(a,1-4*abs(u-.5),2*u-1,1-2*u,1 if u<.5 else -1,
                    random_value(int(z*16)),2*u*u-1,1-2*u*u,
                    max(-1,min(1,2-8*abs(u-.5))),random_value(int(z*4)),
                    math.sin(z*15+math.sin(z*8)),a*(.7+.3*math.sin(z)),(step-64)/36)
            factor=min(1,(t-delay)/fade) if fade else 1
            return offset+values[shape%len(values)]*(1-factor if mode in (1,3) else factor)
    points=[]
    for i in range(w):
        points.extend((x+i,y+(h-1)*(.5-.48*max(-1,min(1,sample(i/(w-1)))))))
    editor.canvas.create_line(*points,fill='#72def8',width=editor.owner.scale)

def sections(app,kind):
    L=app.layout
    part=L.value('vs.control.partId')
    suffix={16:'keyboard',17:'pads'}.get(part,f'part {part+1:02}')
    head=('Patch '+suffix,'Performance','Rhythm '+suffix)[kind]
    return [v for key,v in L.groups.items() if key.startswith(head+'/')]

def send_sections(app,blocks,done):
    """Pace complete temporary blocks, including the last packet's wire time."""
    from studio import TransferProgress
    midi=app.midi
    if getattr(midi,'reading',False) or getattr(midi,'writing',False):
        raise ValueError('A MIDI transfer is in progress.')
    midi.connect()
    cancelled=False
    def cancel():
        nonlocal cancelled
        cancelled=True
    progress=TransferProgress(app.root,'Sending temporary settings',len(blocks),cancel)
    progress.window.title('Fantom-X Editor')
    midi.writing=True
    def finish():
        midi.writing=False
        progress.close()
    def step(i):
        if cancelled or i==len(blocks):
            finish()
            if cancelled:app.status.set(f'Stopped after {i} temporary blocks.')
            else:done()
            return
        address,data=blocks[i]
        try:
            app.transmit(address,data)
            progress.update(i+1)
            app.root.after(32+len(data)//3,lambda:step(i+1))
        except Exception:
            finish()
            raise
    step(0)

def initialize(app,label):
    L=app.layout
    kind={'Patch':0,'Performance':1,'Rhythm Set':2,'Rhythm Set Key':2}[label]
    plan=sections(app,kind)
    raw=record_blocks(initial_bank().rows[kind][0],BLOCK_COUNTS[kind])
    if kind==1 and len(raw[-1])==87 and plan[-1][2]==31:raw=list(raw[:-1])+[raw[-1][:31]]
    indices=transfer_indices(kind,L.value('vs.control.targetModel'))
    if label=='Rhythm Set Key':indices=[4+L.value('vs.control.rhythmTone')]
    blocks=[(plan[i][0],raw[i]) for i in indices]
    if any(len(raw[i])!=plan[i][2] for i in indices):raise ValueError('Incompatible initial data')
    live=bool(app.midi.dest.get())
    if not messagebox.askokcancel('Initialize '+label,'Reset '+label+' in the document'+
            (' and the connected temporary buffer' if live else '')+'? Unsaved edits will be lost.',parent=app.root):return
    def done():
        app.sync_parts()
        app.redraw()
        app.status.set('Initialized '+label)
    if live:send_sections(app,blocks,done)
    else:
        for a,data in blocks:L.memory.update(enumerate(data,a))
        done()

def synchronize(app):
    L=app.layout
    if not messagebox.askokcancel('Synchronize','Send this document to the temporary edit buffers, then refresh USER names? This replaces unsaved edits on the instrument.',parent=app.root):return
    app.midi.connect(True)
    heads={'Setup','SetupAnnex','Performance'}
    for part in range(18):
        if part==17 and L.value('vs.control.targetModel'):continue
        suffix={16:'keyboard',17:'pads'}.get(part,f'part {part+1:02}')
        heads.add(('Rhythm ' if L.value(f'vs.control.partEntityType[{part}]')==2 else 'Patch ')+suffix)
    blocks=[]
    for key,(a,_,size) in L.groups.items():
        if key.split('/')[0] not in heads:continue
        if L.value('vs.control.targetModel') and key.startswith('Performance/zone '):continue
        blocks.append((a,bytes(L.memory[a+i] for i in range(size))))
    send_sections(app,blocks,lambda:read_user_names(app,(0,1,2),app.root,
                  lambda:app.status.set('Temporary settings sent and USER names refreshed.')))

def import_s(app,initial,show):
    path=filedialog.askopenfilename(parent=app.root,filetypes=[('Fantom-S Editor','*.fas')])
    if not path:return
    data=Path(path).read_bytes()
    if data[:16] not in (b'KoaDataFile00001',b'KoaDataFile00000') or b'Fantom-S' not in data[:256]:
        raise ValueError('Invalid Fantom-S Editor header.')
    if len(data)!=len(initial):
        raise ValueError('This Fantom-S file uses a different buffer layout. Import cancelled to protect the open document.')
    if any(x>127 for x in data[256:]):
        raise ValueError('Fantom-S file contains incompatible MIDI values.')
    if not messagebox.askokcancel('Experimental Fantom-S import','Only the file size and MIDI byte range match. Parameter compatibility is unverified. Open this copy for offline inspection?',parent=app.root):return
    show(initial[:256]+data[256:],None)
    app.status.set('Imported compatible Fantom-S document. Save As to create a Fantom-X file.')
