"""Render Roland panel instances and bitmap controls at their authored coordinates."""
import editor_waves as waves
import gzip
import json
import operator
import re
import tkinter as tk
from functools import lru_cache
from pathlib import Path
from tkinter import simpledialog, filedialog, ttk
from xml.etree import ElementTree as ET
from PIL import Image, ImageTk
from protocol import digits, encode, packet, number, split_dump, memory_packets

ROOT = Path(__file__).resolve().parent
SKIN = ROOT/'skin'
OPS = {'==':operator.eq,'!=':operator.ne,'>=':operator.ge,'<=':operator.le,'&&':operator.and_,'||':operator.or_,'+':operator.add,'-':operator.sub}

def fields(node):
    return {x.tag:(x.text or '').strip() for x in node if not len(x)}

def substitute(text, env):
    return re.sub(r'\$([A-Za-z_][\w]*)',lambda m:env.get(m[1],m[0]),text)

def readable_name(identifier):
    name=identifier.rsplit('.',1)[-1]
    name=re.sub(r'Container$', '', name)
    name=re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ', name)
    name=name.replace('All Params','All Parameters').replace('Perform ', 'Performance ')
    return name[:1].upper()+name[1:]

def xy(text):
    try:
        x,y=map(int,text.split(','))
        return x,y
    except (TypeError,ValueError,AttributeError):
        return 0,0

class Layout:
    def __init__(self,model=None):
        root=ET.fromstring(gzip.decompress((SKIN/'layout.gz').read_bytes()))
        self.panels={x.findtext('type'):x for x in root.findall('panelType')}
        self.windows=[fields(x) for x in root.findall('panel')]
        self.maps={k:{x.findtext('name'):fields(x) for x in root.findall(k)}
                   for k in ('bitmap','textWriter','stringTable')}
        self.mfx_names=[readable_name(k.split('-')[0]) for k in self.maps['stringTable']
                        if k.endswith('-destinationTable')]
        self.memory={}
        self.refs={}
        self.defaults={}
        if model is None:
            with gzip.open(ROOT/'model.json.gz','rt') as f:
                model=json.load(f)
        self.groups=model["groups"]
        self.view_fields=model['view_fields']
        self.values={key:field[2] for key,field in self.view_fields.items()}
        for path,(address,kind,_) in model['groups'].items():
            head,*tail=path.split('/')
            prefix={'Performance':'pfm','Setup':'setup','SetupAnnex':'setupAnnex','System':'system'}.get(head)
            if prefix is None:
                family,index=head.split(' ',1)
                prefix=('pat' if family=='Patch' else 'rhy')+'['+str({'keyboard':16,'pads':17}.get(index,int(index[-2:])-1 if index.startswith('part') else 0))+']'
            parts=[re.sub(r' (\d+)$',lambda m:'['+str(int(m[1])-1)+']',s) for s in tail]
            for name,field in model['blocks'][kind].items():
                key='.'.join(['fa',prefix,*parts,name])
                self.refs[key]=(address+field[0],field)
                self.defaults[address+field[0]]=model.get('defaults',{}).get(kind,{}).get(name,field[3] if field[2] else '')
        preview=number(bytes.fromhex('0f 00 20 00'))
        self.refs['fa.utility.command.phrasePreviewSwitch']=(preview,[0,1,7,0,16])

    def key(self,s):
        pattern=r'\[([^\[\]]+)\]'
        def resolve(match):
            inner=match[1]
            if inner.isdigit():return match[0]
            return '['+str(self.enabled(inner))+']'
        return re.sub(pattern,resolve,s)

    def value(self,s):
        key=self.key(s)
        if key in self.refs:
            a,(_,w,b,lo,hi)=self.refs[key]
            if all(i in self.memory for i in range(a,a+w)):
                raw=bytes(self.memory[i] for i in range(a,a+w))
                return number(raw,b) if b else raw.decode('ascii','replace').strip()
            return self.defaults.get(a,lo if b else '')
        return self.values.get(key,0)

    def enabled(self,expr):
        if not expr:return True
        stack=[]
        for token in re.split(r'\s*,\s*(?![^\[\]]*\])',expr.strip()):
            if token in OPS:
                if len(stack)<2:return False
                b=stack.pop();a=stack.pop();stack.append(OPS[token](a,b))
            elif token=='@clip' and len(stack)>=3:
                hi=stack.pop();lo=stack.pop();stack.append(min(hi,max(lo,stack.pop())))
            elif token:
                stack.append(int(token) if token.lstrip('-').isdigit() else self.value(token))
        return stack[-1] if stack else 0

    def walk(self,inst,env=None,origin=(0,0),top=True):
        env=dict(env or {})
        env.update({k:substitute(v,env) for k,v in inst.items()})
        node=self.panels.get(inst['type'])
        if node is None:return
        props={k:substitute(v,env) for k,v in fields(node).items()}
        if not top and not self.enabled(props.get('openCondition','')):return
        dx,dy=xy(props.get('position'))
        x,y=(0,0) if top else (origin[0]+dx,origin[1]+dy)
        if props.get('bitmapRef'):yield x,y,{'type':'background','bitmapRef':props['bitmapRef']}
        for child in node:
            if child.tag=='panel':yield from self.walk(fields(child),env,(x,y),False)
            elif child.tag=='control':
                c={k:substitute(v,env) for k,v in fields(child).items()}
                cx,cy=xy(c.get('position'))
                yield x+cx,y+cy,c

    @lru_cache(maxsize=512)
    def sprite(self,name,state):
        path=SKIN/(name+'.png')
        if not path.is_file():return None
        with Image.open(path) as source:im=source.copy()
        meta=self.maps['bitmap'].get(name,{})
        count=int(meta.get('stateCount',1))
        state=min(max(state,0),count-1)
        w,h=im.size
        if meta.get('direction')=='1':
            w//=count
            return im.crop((state*w,0,(state+1)*w,h))
        h//=count
        return im.crop((0,state*h,w,(state+1)*h))

class Editor:
    def __init__(self,root,midi,status,layout=None,page=None,owner=None,draw_initial=True):
        self.root,self.midi,self.status=root,midi,status
        self.layout=layout or Layout()
        self.owner=owner or self
        from editor_samples import Samples
        self.samples=owner.samples if owner else Samples(self)
        self.windows={}
        if owner is None:
            self.selection_version=0
            self.user_names={}
            settings=midi.read_settings()
            self.layout.values['vs.control.targetModel']=int(settings.get('model')!='Fantom-X keyboard')
            saved=settings.get('editor_scale')
            self.scale=saved if type(saved) is int and saved in (1,2) else 1
        self.viewport=ttk.Frame(root)
        self.viewport.pack(fill='both',expand=True)
        self.viewport.columnconfigure(0,weight=1)
        self.viewport.rowconfigure(0,weight=1)
        self.canvas=tk.Canvas(self.viewport,highlightthickness=0,background='black')
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.horizontal=ttk.Scrollbar(self.viewport,orient='horizontal',command=self.canvas.xview)
        self.vertical=ttk.Scrollbar(self.viewport,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=self.horizontal.set,yscrollcommand=self.vertical.set)
        self.viewport.bind('<Configure>',self.fit_panel)
        self.page=page or self.layout.windows[0]
        self.photos={}
        self.drag=None
        self.wave_timer=None
        self.canvas.bind('<Double-Button-1>',self.double_press)
        self.canvas.bind('<Up>',lambda event:self.adjust(1))
        self.canvas.bind('<Down>',lambda event:self.adjust(-1))
        self.canvas.bind('<ButtonPress-1>',self.press)
        self.canvas.bind('<ButtonRelease-1>',self.release)
        self.canvas.bind('<B1-Motion>',self.motion)
        if draw_initial:self.draw()
        if owner is None:midi.listen=self.receive

    def fit_panel(self,event=None):
        if not hasattr(self,'panel_size'):return
        w,h=self.panel_size
        available_w=self.viewport.winfo_width()
        available_h=self.viewport.winfo_height()
        horizontal=w>available_w
        vertical=h>available_h
        if vertical:horizontal=w>available_w-self.vertical.winfo_reqwidth()
        if horizontal:vertical=h>available_h-self.horizontal.winfo_reqheight()
        if horizontal:self.horizontal.grid(row=1,column=0,sticky='ew')
        else:self.horizontal.grid_remove()
        if vertical:self.vertical.grid(row=0,column=1,sticky='ns')
        else:self.vertical.grid_remove()

    def set_scale(self,scale):
        if scale==self.scale:return
        self.scale=scale
        for panel in (self,*self.windows.values()):
            panel.stop_note()
            panel.drag=None
            panel.photos.clear()
            panel.draw()
            panel.canvas.xview_moveto(0)
            panel.canvas.yview_moveto(0)
            panel.root.geometry('')
            panel.root.after_idle(panel.fit_panel)
        try:
            self.midi.update_settings(editor_scale=scale)
        except OSError as error:
            from tkinter import messagebox
            messagebox.showerror('Editor size',f'Could not save the new size. {error}',parent=self.root)

    def pointer(self,event):
        scale=self.owner.scale
        return int(self.canvas.canvasx(event.x)//scale),int(self.canvas.canvasy(event.y)//scale)

    def popup_position(self,x,y):
        scale=self.owner.scale
        return (int(self.canvas.winfo_rootx()+x*scale-self.canvas.canvasx(0)),
                int(self.canvas.winfo_rooty()+y*scale-self.canvas.canvasy(0)))

    def open_window(self,page):
        owner=self.owner
        if page['type']=='Main':
            owner.root.lift()
            return
        name=page.get('name',page['type'])
        if name in owner.windows:
            owner.windows[name].root.lift()
            return
        window=tk.Toplevel(owner.root)
        window.title(readable_name(name))
        child=Editor(window,self.midi,self.status,self.layout,page,owner)
        owner.windows[name]=child
        def close(reset=True):
            child.stop_note()
            if page['type'].startswith(('Sample','Multisample')):owner.samples.player.stop()
            if reset and hasattr(child,'trigger'):
                ref,value=child.trigger
                owner.layout.values[ref]=value
            owner.windows.pop(name,None)
            window.destroy()
            if reset:owner.redraw()
        child.close_panel=close
        window.protocol('WM_DELETE_WINDOW',close)

    def redraw(self):
        self.owner.draw()
        for child in self.owner.windows.values():child.draw()

    def message(self,raw):
        text=bytes(raw).hex(' ').upper()
        self.layout.values['vs.midiMessage.midiMessage']=text
        canvas=self.owner.canvas
        canvas.itemconfigure('message',text=text)

    def copy_message(self):
        text=self.layout.value('vs.midiMessage.midiMessage')
        if not text:
            self.status.set('Edit a parameter first to display its MIDI message.')
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status.set('MIDI message copied.')

    def transmit(self,address,data):
        msg=packet(int(self.midi.device.get()),address,data)
        if self.midi.dest.get():self.midi.send(msg)
        self.apply(msg)
        self.message(msg)

    def linked_refs(self,ref):
        L=self.layout
        key=L.key(ref)
        yield key
        for prefix,pattern in (('patchTone',r'^fa\.pat\[\d+\]\.tone\[(\d+)\]\.'),
                               ('rhythmWMT',r'^fa\.rhy\[\d+\]\.tone\[\d+\]\.wmtWave\w+\[(\d+)\]$')):
            match=re.match(pattern,key)
            if not match:continue
            selected=L.value('vs.control.'+prefix+'StateValue')
            index=int(match[1])
            if not selected & (1<<index):return
            for other in range(4):
                if other!=index and selected & (1<<other):
                    target=key[:match.start(1)]+str(other)+key[match.end(1):]
                    if target in L.refs:yield target

    def set_parameter(self,ref,value):
        L=self.layout
        key=L.key(ref)
        if key in L.view_fields:
            if key.startswith('fa.utility.sample.sampleMisc.') and self.samples.sound:
                self.samples.sound.params[key.split('.')[-1]]=value
            L.values[key]=value
        elif key in L.refs:
            for target in self.linked_refs(key):
                address,field=L.refs[target]
                if str(value)!=str(L.value(target)):
                    self.transmit(address,encode(field,str(value)))
        else:
            self.status.set('Unavailable parameter: '+readable_name(key))
            return
        self.redraw()

    def set_group(self,c,code):
        L=self.layout
        from editor_waves import names
        waves=names(L,code)
        for ref in self.linked_refs(c['waveGroupTypeValueRef']):
            address=L.refs[ref][0]
            data=bytes([code[0]])+digits(code[1],4,4)
            # Group, ID and both numbers are contiguous in patch and WMT blocks.
            for side in ('L','R'):
                value=L.value(ref.replace('GroupType','Number'+side))
                if waves and value>len(waves):value=0
                data+=digits(value,4,4)
            self.transmit(address,data)
        self.redraw()

    def select_tone(self,c,shift):
        L=self.layout
        key=L.key(c['stateValueRef'])
        active=L.key(c['activeValueRef'])
        i=int(c['id'])
        mask=1<<i
        if shift:
            mask=(L.value(key)^mask) or mask
            first=L.value(active)
            i=first if mask & (1<<first) else next(j for j in range(4) if mask & (1<<j))
        L.values.update({key:mask,active:i})
        self.redraw()

    def adjust(self,delta):
        ref=getattr(self,'adjust_ref',None)
        if not ref:return
        L=self.layout
        if ref in L.refs:lo,hi=L.refs[ref][1][3:]
        elif ref in L.view_fields:lo,hi=L.view_fields[ref][:2]
        else:return
        self.set_parameter(ref,max(lo,min(hi,L.value(ref)+delta)))

    def double_press(self,event):
        x,y=self.pointer(event)
        hit=self.hit_at(x,y)
        if not hit or hit[-1]['type']!=waves.INDEX:
            return self.press(event)
        self.drag=None
        if self.wave_timer is not None:
            self.canvas.after_cancel(self.wave_timer)
            self.wave_timer=None
        waves.pair(self,hit[-1])
        return 'break'

    def hit_at(self,x,y):
        return next((i for i in reversed(self.hits) if i[0]<=x<i[0]+i[2] and i[1]<=y<i[1]+i[3]),None)

    def receive(self,data):
        if data[:6]!=bytes([240,65,int(self.midi.device.get())-1,0,107,18]):return
        self.apply(data)
        self.message(data)
        self.redraw()

    def apply(self,data):
        for p in split_dump(data):
            start=number(p[6:10])
            self.layout.memory.update((start+i,v) for i,v in enumerate(p[10:-2]))

    def draw(self):
        L=self.layout
        page=L.panels[self.page['type']]
        scale=self.owner.scale
        width,height=xy(page.findtext('size'))
        self.panel_size=(width*scale,height*scale)
        self.canvas.configure(width=min(width*scale,self.root.winfo_screenwidth()-48),
                              height=min(height*scale,self.root.winfo_screenheight()-150),
                              scrollregion=(0,0,*self.panel_size))
        self.canvas.delete('all')
        self.hits=[]
        sample_page=self.page['type'].startswith(('Sample','Multisample'))
        if sample_page:self.samples.sync()
        for x,y,c in L.walk(self.page):
            kind=c['type'];ref=c.get('valueRef','');val=L.value(ref)
            if kind in ('fantomXSwSlider','fantomXSwStaticTextPicture'):
                switch=L.refs.get(L.key(ref))
                minimum=switch[1][3] if switch else 0
                ref=c.get('value1Ref' if val!=minimum else 'value0Ref',ref)
                c={**c,'valueRef':ref}
                val=L.value(ref)
            if kind==waves.GROUP:ref=c['waveGroupTypeValueRef']
            key=L.key(ref)
            field=L.refs.get(key,(0,(0,1,7,0,127)))[1]
            lo,hi=L.view_fields[key][:2] if key in L.view_fields else field[3:]
            ratio=max(0,min(1,(val-lo)/max(1,hi-lo))) if isinstance(val,int) else 0
            name=c.get('bitmapRef','')
            states=int(L.maps['bitmap'].get(name,{}).get('stateCount',1))
            state=round(ratio*(states-1)) if kind=='knob' else int(kind=='latchButton' and val==L.enabled(str(c.get('onValue',1))))*min(2,states-1)
            if kind=='picture' and isinstance(val,int):
                state=min(states-1,max(0,val-lo+L.enabled(str(c.get('offsetIndex',0)))))
            elif kind=='xvToneSelectButton':
                index=int(c['id'])
                selected=L.value(c['stateValueRef']) & (1<<index)
                state=4 if selected and L.value(c['activeValueRef'])==index else 2 if selected else 0
            elif kind=='fantomXSoloPartButton':
                state=2 if val==L.enabled(c['partId'])+1 else 0
            elif kind=='fantomXPreviewButton':
                state=2 if val==L.enabled(c['onValue']) else 0
            im=L.sprite(name,state) if name and '$' not in name else None
            w,h=xy(c.get('size'))
            if sample_page and kind=='combo' and lo>0 and 'offsetValue' in c:c={k:v for k,v in c.items() if k!='offsetValue'}
            if kind=='fantomXScaleScroll' and key.endswith('.dotSamples') and self.samples.sound:
                ratio=(val-1)/max(1,(self.samples.sound.frames+479)//480-1)
            if kind in ('bias','fantomXLfoControl'):
                from editor_tools import graph
                graph(self,c,x,y,w,h)
                continue
            if sample_page and self.samples.draw(self,x,y,c,w,h):continue
            if kind=='fadeRange':
                low,high=map(int,c['displayRange'].split(','))
                left=L.value(c['rangeLowerValueRef'])
                right=L.value(c['rangeUpperValueRef'])
                levels=(left-L.value(c.get('fadeWidthLowerValueRef','')),left,right,
                        right+L.value(c.get('fadeWidthUpperValueRef','')))
                coords=[]
                for note,height in zip(levels,(h-1,0,0,h-1)):
                    coords.extend((x+(min(high,max(low,note))-low)*(w-1)/(high-low),y+height))
                self.canvas.create_line(*coords,fill='#72def8',width=scale)
            if kind=='keyboard':
                self.hits.append((x,y,684,106,c))
                continue
            if kind=='envelope':
                elapsed=[0]
                for i in range(1,5):
                    elapsed.append(elapsed[-1]+1+L.value(c.get(f'T{i}ValueRef','')))
                points=[]
                for i,t in enumerate(elapsed):
                    level=L.value(c.get(f'L{i}ValueRef',''))
                    points.extend((x+t*(w-1)/elapsed[-1],y+h-1-min(127,max(0,level))*(h-1)/127))
                self.canvas.create_line(*points,fill='#72def8',width=scale)
            if im:
                bx,by=xy(c.get('buttonPosition'))
                w=w or im.width;h=h or im.height
                if 'slider' in kind.lower() or kind=='fantomXScaleScroll':
                    if w>h:bx=round((w-im.width)*ratio)
                    else:by=round((h-im.height)*(1-ratio))
                if (name,state) not in self.photos:
                    if scale==2:
                        im=im.resize((im.width*2,im.height*2),Image.Resampling.NEAREST)
                    self.photos[name,state]=ImageTk.PhotoImage(im)
                self.canvas.create_image(x+bx,y+by,image=self.photos[name,state],anchor='nw')
            if c.get('textWriterRef'):
                style=L.maps['textWriter'].get(c['textWriterRef'],{})
                tx,ty=xy(c.get('textPosition'));tw,_=xy(c.get('textSize'))
                table=L.maps['stringTable'].get(c.get('stringTableRef'),{}).get('table','').split(',')
                if isinstance(val,int):
                    val+=int(c.get('offsetValue',0))
                    if 'offsetValue' in c:lo=0
                text=table[val-lo] if len(table)>1 and isinstance(val,int) and 0<=val-lo<len(table) else str(val)
                if kind in (waves.INDEX,waves.GROUP):text=waves.caption(L,c)
                if kind=='fantomXMfxSelectCombo' and isinstance(val,int) and 0<=val<len(L.mfx_names):
                    text=f'{val:02} {L.mfx_names[val]}'
                colors=style.get('fontColor','0,65535,65535').split(',')
                color='#'+''.join(f'{int(v,0)>>8:02x}' for v in colors)
                right=style.get('textAlignmentHorizontal')=='right'
                if c['textWriterRef']=='leftSmallBlueTextVirtical':
                    self.canvas.create_text(x+w//2,y+h-1,text=text,angle=90,anchor='w',fill=color,font=('Arial',-scale*int(style.get('fontHeight',9))))
                    if kind=='fantomXPartPatchNameStaticText':self.hits.append((x,y,w,h,c))
                    continue
                if ref=='vs.midiMessage.midiMessage':
                    self.canvas.create_text(x+tx,y+ty,text=text,anchor='nw',fill=color,
                                            font=('Courier',-8*scale),tags='message')
                    continue
                self.canvas.create_text(x+tx+((tw or w) if right else 0),y+ty,text=text,anchor='ne' if right else 'nw',fill=color,font=('Arial',-scale*int(style.get('fontHeight',9))))
            if sample_page and kind not in ('background','staticText','picture'):
                self.hits.append((x,y,w,h,c))
                continue
            if kind not in ('background','picture','staticText','staticTextPicture','fantomXSwStaticTextPicture') and (ref or 'Button' in kind or c.get('function') or c.get('activeValueRef') or kind=='fantomXEditPartButton'):
                self.hits.append((x,y,w,h,c))

        if scale!=1:self.canvas.scale('all',0,0,scale,scale)

    def press(self,e):
        px,py=self.pointer(e)
        self.drag=self.hit_at(px,py)
        self.canvas.focus_set()
        self.adjust_ref=None
        if self.drag:
            c=self.drag[-1]
            if 'slider' in c['type'].lower() or c['type']=='knob':
                self.adjust_ref=self.layout.key(c.get('valueRef',''))
                if getattr(e,'state',0)&4 and self.adjust_ref in self.layout.refs:
                    address,field=self.layout.refs[self.adjust_ref]
                    self.drag=None
                    return self.set_parameter(self.adjust_ref,self.layout.defaults.get(address,field[3]))

        if self.drag and self.drag[4]['type']=='fantomXMultisampleKeyboard':
            note=21+int((px-self.drag[0])//7)+12*(self.layout.value('vs.multisampleEdit.octaveShift')-64)
            if 0<=note<=127 and self.midi.dest.get():
                import mido
                channel=self.layout.value('vs.multisampleEdit.channel')
                velocity=self.layout.value('vs.multisampleEdit.velocity')
                output=self.midi.connect()
                output.send(mido.Message('note_on',note=note,velocity=velocity,channel=channel))
                self.playing=(output,channel,note)
                self.message([0x90+channel,note,velocity])
        if self.drag and self.drag[4]['type']=='keyboard':
            x,y,_,_,control=self.drag
            column=int((px-x)//19)
            semitone=(0,2,4,5,7,9,11)[column%7]+12*(column//7)
            if py-y<65:
                within=(px-x)%19
                if within<5 and column%7 in (1,2,4,5,6):semitone-=1
                elif within>=12 and column%7 in (0,1,3,4,5) and column<35:semitone+=1
            note=36+semitone+12*(self.layout.value(control['octaveValueRef'])-64)
            if not 0<=note<=127:return
            channel=self.layout.value('vs.utility.keyboardState.channel')
            velocity=self.layout.value(control['onVelocityValueRef'])
            output=None
            if self.midi.dest.get():
                import mido
                output=self.midi.connect()
                output.send(mido.Message('note_on',note=note,velocity=velocity,channel=channel))
            self.message([0x90+channel,note,velocity])
            self.playing=(output,channel,note)
            black=semitone%12 in (1,3,6,8,10)
            left=x+19*column
            if black:left+=12 if within>=12 else -7
            self.canvas.create_rectangle(left+2,y+2 if black else y+66,left+(10 if black else 17),
                                         y+(63 if black else 104),outline='#3c879a',stipple='gray50',
                                         fill='#47a6bd',tags='played-key')
            self.canvas.scale('played-key',0,0,self.owner.scale,self.owner.scale)

    def stop_note(self):
        playing=getattr(self,'playing',None)
        if playing:
            self.playing=None
            output,channel,note=playing
            if output:
                import mido
                output.send(mido.Message('note_off',note=note,velocity=0,channel=channel))
            self.message([0x80+channel,note,0])
            self.canvas.delete('played-key')

    def motion(self,event):
        if not self.drag:return
        kind = self.drag[4]['type'].lower()
        if kind=='fantomxsampleviewcontrol' and self.samples.sound and self.page['type']!='SampleModifyChop':
            from editor_samples import marks
            px,_=self.pointer(event)
            start,count=self.samples.window()
            pos=start+round(max(0,min(1,(px-self.drag[0])/max(1,self.drag[2]-1)))*(count-1))
            if not hasattr(self,'moving_marker'):
                self.moving_marker=min(marks,key=lambda t:abs(self.samples.sound.params[t]-pos))
            self.samples.marker(self.moving_marker,pos)
            self.samples.sync()
            return self.redraw()
        if kind in ('knob','scroll','fantomxwavescroll','fantomxscalescroll','fantomxoverviewcontrol') or 'slider' in kind:
            control = self.drag
            self.release(event)
            self.drag = control

    def release(self,e):
        self.stop_note()
        if hasattr(self,'moving_marker'):
            del self.moving_marker
            self.drag=None
            return
        px,py=self.pointer(e)
        if not self.drag:return
        x,y,w,h,c=self.drag;self.drag=None
        L=self.layout
        ref=L.key(c.get('valueRef',c.get('activeValueRef','')))
        kind=c['type']
        action=c.get('function')
        if self.page['type'].startswith(('Sample','Multisample')):
            if self.samples.click(self,e,(x,y,w,h,c),px,py):return
        if kind in (waves.GROUP,waves.INDEX):
            def show_waves():
                self.wave_timer=None
                waves.popup(self,c,self.popup_position(x,y+h))
            if self.wave_timer is not None:self.canvas.after_cancel(self.wave_timer)
            if kind==waves.INDEX and px<x+w-12:
                self.wave_timer=self.canvas.after(400,show_waves)
            else:show_waves()
            return
        if action in ('SelectPatch','SelectPerformance','SelectPatchByCategory'):
            from editor_sounds import selector
            part=None if action=='SelectPerformance' else sum(int(L.enabled(t)) for t in c.get('arguments','16').split(','))
            if part is not None and not 0<=part<18:return
            return selector(self,part is None,part,action=='SelectPatchByCategory',self.popup_position(x,y+h))
        if action=='SelectRhythmKey':
            menu=tk.Menu(self.root,tearoff=False)
            def select_key(tone):
                L.values['vs.control.rhythmTone']=tone
                self.redraw()
            for tone in range(88):
                note=tone+21
                label=('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')[note%12]+str(note//12-1)
                menu.add_command(label=label,columnbreak=tone>0 and tone%22==0,command=lambda t=tone:select_key(t))
            try:menu.tk_popup(*self.popup_position(x,y+h))
            finally:menu.grab_release()
            return
        if c.get('function')=='Read':
            return self.read()
        if kind=='fantomXEditPartButton':
            part=L.enabled(c['partId'])
            L.values['vs.control.partId']=part
            entity=L.value(f'vs.control.partEntityType[{part}]')
            L.values['vs.control.entityType']=entity
            page_type='PerformRhythmEdit' if entity==2 else 'PerformPatchEdit'
            self.open_window(next(page for page in L.windows if page['type']==page_type))
            self.redraw()
            return
        if kind=='fantomXPartPatchNameStaticText':
            from editor_sounds import selector
            part=int(re.search(r'part\[(\d+)\]',L.key(c['msbValueRef']))[1])
            return selector(self,False,part,False,self.popup_position(x,y+h))
        if ref=='vs.multisampleEdit.view':
            wave=('fa.rhy[vs.control.partId].tone[vs.control.rhythmTone].wmtWave' if L.value('vs.control.entityType')==2
                  else 'fa.pat[vs.control.partId].tone[vs.control.patchToneActiveValue].wave')
            suffix='[vs.control.rhythmWMTActiveValue]' if 'rhy' in wave else ''
            L.values['vs.multisampleEdit.isCurrentWaveMultisample']=1
            if L.value(wave+'GroupType'+suffix)==3:
                L.values['vs.multisampleEdit.currentMultisampleBank']=int(L.value(wave+'GroupID'+suffix)==2)
                L.values['vs.multisampleEdit.currentMultisampleIndex']=max(0,min(127,L.value(wave+'NumberL'+suffix)-1))
        if ref=='vs.control.mode':
            return self.change_mode(int(c['onValue']))
        if 'Button' in kind and (kind not in ('latchButton','unlatchButton','incrementButton','fantomXSoloPartButton','fantomXPreviewButton','xvToneSelectButton') or ref.startswith('fa.utility.sample')):
            self.status.set(readable_name(action or kind.replace('fantomX',''))+' is not implemented yet.')
            return
        if not ref:
            if action:self.status.set(readable_name(action)+' is not implemented yet.')
            return
        val=L.value(ref)
        a,field=L.refs.get(ref,(None,[0,1,7,0,127]))
        lo,hi=field[3:] if a is not None else L.view_fields.get(ref,[0,127,0])[:2]
        if kind=='latchButton':new=L.enabled(str(c.get('offValue',0) if val==L.enabled(str(c.get('onValue',1))) else c.get('onValue',1)))
        elif kind=='fantomXSoloPartButton':
            part=L.enabled(c['partId'])+1
            new=0 if val==part else part
        elif kind=='fantomXPreviewButton':
            part=L.enabled(c['onValue'])
            new=0 if val==part else part
        elif kind=='xvToneSelectButton':
            return self.select_tone(c,getattr(e,'state',0)&1)
        elif 'increment' in kind.lower():new=min(hi,max(lo,val+int(c.get('deltaValue',1))))
        elif 'slider' in kind.lower() or kind=='knob':
            ratio=(px-x)/max(1,w-1) if w>h else 1-(py-y)/max(1,h-1)
            new=round(lo+(hi-lo)*max(0,min(1,ratio)))
        elif kind in ('combo','fantomXMfxSelectCombo') and (a is not None or ref in L.view_fields) and (kind=='fantomXMfxSelectCombo' or c.get('stringTableRef') in L.maps['stringTable']):
            menu=tk.Menu(self.root,tearoff=False)
            labels=L.mfx_names if kind=='fantomXMfxSelectCombo' else L.maps['stringTable'][c['stringTableRef']]['table'].split(',')
            for index,label in enumerate(labels[:hi-lo+1]):
                menu.add_command(label=label.strip(),command=lambda value=lo+index:self.set_parameter(ref,value))
            try:menu.tk_popup(*self.popup_position(x,y+h))
            finally:menu.grab_release()
            return
        elif a is not None and kind in ('combo','edit','fantomXMfxSelectCombo'):
            new=simpledialog.askstring('Edit parameter',readable_name(ref),initialvalue=val,parent=self.root)
            if new is None:return
        else:return
        if a is not None:
            return self.set_parameter(ref,new)
        elif ref.startswith('vs.'):
            L.values[ref]=new
            if ref=='vs.control.partId':
                self.sync_parts()
            for page in L.windows[1:]:
                cond=substitute(L.panels[page['type']].findtext('openCondition',''),page).strip()
                if not cond.startswith(ref+','):continue
                name=page.get('name',page['type'])
                if L.enabled(cond):
                    self.open_window(page)
                    self.owner.windows[name].trigger=(ref,L.enabled(str(c.get('offValue',0))))
                elif name in self.owner.windows:
                    self.owner.windows[name].close_panel(reset=False)
        self.redraw()

    def model_changed(self):
        xr=self.midi.instrument.get()=='Fantom-XR'
        self.layout.values['vs.control.targetModel']=int(xr)
        if xr and self.layout.value('vs.control.partId')==17:
            self.layout.values['vs.control.partId']=16
            self.layout.values['vs.control.entityType']=self.layout.value('vs.control.partEntityType[16]')
        self.selection_version+=1
        self.user_names.clear()
        self.redraw()

    def sound_ref(self,part):
        if part is None:return 'fa.setup.performanceBankSelectMsb'
        if part==16:return 'fa.setup.kbdPatchBankSelectMsb'
        if part==17:return 'fa.setup.padPatchBankSelectMsb'
        return f'fa.pfm.part[{part}].patchBankSelectMsb'

    def sound_code(self,part):
        address=self.layout.refs[self.sound_ref(part)][0]
        return tuple(self.layout.memory.get(address+i,0) for i in range(3))

    def sync_parts(self):
        L=self.layout
        for part in range(18):
            msb=self.sound_code(part)[0]
            L.values[f'vs.control.partEntityType[{part}]']=2 if msb in (86,120) else 1
        if L.value('vs.control.mode'):
            L.values['vs.control.entityType']=L.value('vs.control.partEntityType[vs.control.partId]')

    def send_setup(self,ref,data):
        if getattr(self.midi,'reading',False):
            self.status.set('Wait for the current MIDI read to finish.')
            return False
        address=self.layout.refs[ref][0]
        message=packet(int(self.midi.device.get()),address,bytes(data))
        if self.midi.dest.get():self.midi.send(message)
        self.apply(message)
        self.message(message)
        self.owner.selection_version+=1
        return True

    def change_mode(self,mode):
        # Panel order is Perform/Patch, the setup byte is Patch/Perform.
        if not self.send_setup('fa.setup.soundMode',[1-mode]):return
        self.layout.values.update({'vs.control.mode':mode,'vs.control.partId':16 if mode else 0,
                                   'vs.control.entityType':mode})
        self.sync_parts()
        self.status.set(('Patch' if mode else 'Performance')+
                        (' mode sent.' if self.midi.dest.get() else ' mode · offline'))
        self.redraw()

    def choose_sound(self,part,kind,code,name,category):
        if not self.send_setup(self.sound_ref(part),code):return
        L=self.layout
        self.sync_parts()
        if part is None:
            ref='fa.pfm.common.performanceName'
        elif kind==2:
            ref=f'fa.rhy[{part}].common.rhythmName'
        else:
            ref=f'fa.pat[{part}].common.patchName'
            L.memory[L.refs[f'fa.pat[{part}].common.patchCategory'][0]]=category
        address,field=L.refs[ref]
        L.memory.update(enumerate(encode(field,name or f'USER {code[1]*128+code[2]+1:03}'),address))
        self.redraw()
        if self.midi.dest.get() and self.midi.source.get():
            owner=self.owner
            version=owner.selection_version
            def refresh():
                if version==owner.selection_version and not getattr(self.midi,'reading',False):
                    owner.read_sound(part,kind)
            owner.root.after(300,refresh)
            self.status.set('Sound selected. Waiting for the temporary buffer…')
        else:
            self.status.set('Selection only. Connect both MIDI ports and use Read to load the sound parameters.')

    def read_sound(self,part,kind):
        from librarian_midi import transfer_indices
        buf='Performance'
        if part is not None:
            suffix={16:'keyboard',17:'pads'}.get(part,f'part {part+1:02}')
            buf=('Rhythm' if kind==2 else 'Patch')+' '+suffix
        groups=[v for k,v in self.layout.groups.items() if k.startswith(buf+'/')]
        indices=transfer_indices(kind,bool(self.layout.value('vs.control.targetModel')))
        sections=[groups[i] for i in indices]
        def done(blocks):
            for (a,_,_),raw in zip(sections,blocks,strict=True):
                self.layout.memory.update(enumerate(raw,a))
            self.sync_parts()
            self.redraw()
            self.status.set(f'Read {buf} from the Fantom.')
        self.midi.read_blocks(sections,done,self.owner.root,f'Reading {buf}')

    def read(self):
        L=self.layout
        part=L.value('vs.control.partId')
        if not L.value('vs.control.mode') and self.page['type'] not in ('PerformPatchEdit','PerformRhythmEdit'):
            return self.read_sound(None,1)
        self.read_sound(part,2 if L.value('vs.control.entityType')==2 else 0)


def main():
    from studio import Midi,save_as
    from tkinter import ttk,messagebox
    root=tk.Tk();root.withdraw();root.title('Fantom-X Editor')
    root.report_callback_exception=lambda t,e,b:messagebox.showerror('Fantom-X Editor',str(e))
    setup=tk.Toplevel(root);setup.title('Set Up MIDI Devices');setup.withdraw();setup.protocol('WM_DELETE_WINDOW',setup.withdraw)
    status=tk.StringVar(value='');midi=Midi(root,setup,status,librarian_mode=True)
    toolbar=ttk.Frame(root)
    toolbar.pack(fill='x')
    with gzip.open(ROOT/'model.json.gz','rt') as stream:
        model=json.load(stream)
    app=Editor(root,midi,status,layout=Layout(model),draw_initial=False)
    midi.on_model_change=app.model_changed
    status_bar=ttk.Label(root,textvariable=status,anchor='w')
    status_bar.pack(side='bottom',fill='x',before=app.viewport)
    def toggle_toolbar():
        if toolbar.winfo_manager():toolbar.pack_forget()
        else:toolbar.pack(before=app.viewport,fill='x')
    def toggle_status():
        if status_bar.winfo_manager():status_bar.pack_forget()
        else:status_bar.pack(side='bottom',fill='x',before=app.viewport)
    def about():
        from native_layout import show_about
        show_about(root,'Editor')
    bar=tk.Menu(root);root.configure(menu=bar)
    def menu(name):
        sub=tk.Menu(bar,tearoff=False);bar.add_cascade(label=name,menu=sub);return sub
    from fax import FaxLayout
    from native_layout import menus,open_manual,toolbar_button
    from protocol import import_smf,export_smf
    from studio import save_bytes
    groups=model['groups']
    fax=FaxLayout(model['fax_sections'])
    initial_document=gzip.decompress((SKIN/'initial.fax.gz').read_bytes())
    document=initial_document
    document_path=None
    def show_document(raw,path):
        nonlocal document,document_path
        memory=fax.read_memory(raw,groups.values())
        document,document_path=raw,path
        app.layout.memory=memory
        app.samples.document=(fax,raw)
        app.layout.values['vs.control.mode']=int(app.layout.value('fa.setup.soundMode')==0)
        mode=app.layout.values['vs.control.mode']
        app.layout.values.update({'vs.control.entityType':mode,'vs.control.partId':16 if mode else 0})
        app.selection_version+=1
        app.sync_parts()
        root.title('Fantom-X Editor - '+(path.name if path else 'Untitled'))
        app.redraw()
    show_document(document,None)
    def load():
        selected=filedialog.askopenfilename(parent=root,filetypes=[('Fantom-X Editor','*.fax'),('SysEx','*.syx')])
        if selected:
            path=Path(selected)
            raw=path.read_bytes()
            if path.suffix.lower()=='.syx':
                split_dump(raw)
                show_document(initial_document,None)
                app.apply(raw)
                app.redraw()
            else:
                show_document(raw,path)
    def save(choose=False):
        nonlocal document_path,document
        path=document_path
        if choose or path is None:
            selected=filedialog.asksaveasfilename(parent=root,defaultextension='.fax',filetypes=[('Fantom-X Editor','*.fax')])
            if not selected:return
            path=Path(selected)
        raw=fax.dump(document,app.layout.memory)
        save_bytes(path,raw)
        document_path,document=path,raw
        root.title('Fantom-X Editor - '+path.name)
    def load_midi():
        path=filedialog.askopenfilename(filetypes=[('Standard MIDI files','*.mid *.midi')])
        if path:
            app.apply(b''.join(import_smf(path)))
            app.redraw()
    def export_buffers(names):
        messages=[]
        for key,(address,_,size) in groups.items():
            if key.split('/')[0] in names:
                data=bytes(app.layout.memory[address+i] for i in range(size))
                if app.layout.value('vs.control.targetModel') and key.startswith(('Performance/zone ','Patch pads/','Rhythm pads/')):continue
                messages.append(packet(int(midi.device.get()),address,data))
        if not messages:
            status.set('Pad exports require the Fantom-X keyboard model.')
            return
        save_as(export_smf(messages), '.mid')
    selections={'Performance...':['Performance'],'Keyboard Patch...':['Patch keyboard'],
                'Keyboard Rhythm Set...':['Rhythm keyboard'],'Pad Patch...':['Patch pads'],
                'Pad Rhythm Set...':['Rhythm pads'],'Performance + Patch/Rhythm Set...':
                ['Performance']+[f'{family} part {i:02d}' for family in ('Patch','Rhythm') for i in range(1,17)]}
    exports={label:lambda names=names:export_buffers(names) for label,names in selections.items()}
    copied=None
    def edit_sections(label):
        part_id=app.layout.value('vs.control.partId')
        location=('keyboard' if part_id==16 else 'pads' if part_id==17 else f'part {part_id+1:02d}')
        patch='Patch '+location
        rhythm='Rhythm '+location
        active=rhythm if app.layout.value('vs.control.entityType')==2 else patch
        effects=active if app.layout.value('vs.control.entityType') else 'Performance'
        if label.startswith('Performance Part '):
            index=label.split()[-1]
            parts=('midi','part') if app.layout.value('vs.control.targetModel') else ('midi','part','zone')
            return [groups[f'Performance/{section} {index}'] for section in parts]
        if label.startswith('Patch Tone '):
            key=patch+'/tone '+label.split()[-1]
        elif label=='Rhythm Set Key':
            key=rhythm+'/tone '+str(1+app.layout.value('vs.control.rhythmTone'))
        elif label.startswith('Performance MFX '):
            key='Performance/mfx'+label[-1]
        elif label=='Patch/Rhythm Set MFX':
            key=active+'/mfx'
        else:
            key=effects+('/cho' if label.endswith('Chorus') else '/rev')
        return [groups[key]]
    def copy_section(label):
        nonlocal copied
        copied=[(kind,bytes(app.layout.memory[address+i] for i in range(size)))
                for address,kind,size in edit_sections(label)]
        status.set('Copied '+label)
    def paste_section(label):
        sections=edit_sections(label)
        if copied is None or [(kind,size) for _,kind,size in sections]!=[(kind,len(data)) for kind,data in copied]:
            status.set('Copy a matching part, tone, or effect first.')
            return
        changed={}
        for (address,_,_),(_,data) in zip(sections,copied):
            changed.update(enumerate(data,address))
        app.layout.memory.update(changed)
        app.redraw()
        status.set('Pasted '+label)
        if midi.dest.get():
            for (address,_,_),(_,data) in zip(sections,copied):
                app.transmit(address,data)
    labels=([f'Performance Part {i}' for i in range(1,17)]+[f'Patch Tone {i}' for i in range(1,5)]+
            [f'Performance MFX {i}' for i in range(1,4)]+['Rhythm Set Key','Patch/Rhythm Set MFX',
            'Performance/Patch/Rhythm Set Chorus','Performance/Patch/Rhythm Set Reverb'])
    edits={('Edit',action,label):lambda label=label,callback=callback:callback(label)
           for action,callback in [('Copy',copy_section),('Paste',paste_section)] for label in labels}
    toolbar.images=[]
    for index,action in ((1,load),(2,save),(9,lambda:open_manual(root,'Editor'))):
        toolbar_button(toolbar,index,action,5 if index==9 else 0)
    zoom_buttons={}
    def zoom(factor):
        app.set_scale(factor)
        for size,button in zoom_buttons.items():
            button.state(['selected' if size==app.scale else '!selected'])
    for factor in (2,1):
        zoom_buttons[factor]=toolbar_button(toolbar,9+factor,lambda f=factor:zoom(f),0,side='right')
    zoom(app.scale)
    import editor_tools
    actions={('Edit','Initialize',label):lambda k=label:editor_tools.initialize(app,k)
             for label in ('Performance','Patch','Rhythm Set','Rhythm Set Key')}
    actions['Synchronize']=lambda:editor_tools.synchronize(app)
    actions['Import Fantom-S Editor File...']=lambda:editor_tools.import_s(app,initial_document,show_document)
    actions['Read Sample Names']=app.samples.read_name
    bar=menus(root,'Fantom-XEditor3072',{**actions,**exports,**edits,'Copy MIDI Message to Clipboard':app.copy_message,'Tool Bar':toggle_toolbar,'Status Bar':toggle_status,'Import SMF...':load_midi,'Open...':load,'Save As...':lambda:save(True),'Save':save,'Exit':root.destroy,'Set Up MIDI Devices...':midi.show_devices})
    local=menu('Samples')
    local.add_command(label='Load WAV…',command=app.samples.load)
    local.add_command(label='Export selected WAV…',command=app.samples.export)
    view=menu('Window')
    def select(page):
        app.open_window(page)
    for page in app.layout.windows:
        view.add_command(label=readable_name(page.get('name',page['type'])),command=lambda p=page:select(p))
    def parameter_editor():
        from studio import main as original
        original('Editor')
    view.add_command(label='Parameter list…',command=parameter_editor)
    root.update_idletasks()
    root.deiconify()
    midi.poll();root.mainloop()
    app.samples.player.stop()
