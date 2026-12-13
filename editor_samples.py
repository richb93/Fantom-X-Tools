"""Sample panels. PCM belongs to local WAV files, zone assignments to the FAX."""
from pathlib import Path
from tkinter import filedialog, simpledialog, messagebox,Menu
import math,re,wave
from protocol import digits,number
from sample_audio import Player,Sound

V='vs.sampleEdit.view.'
M='vs.sampleEdit.modify.'
Z='vs.multisampleEdit.'
A='fa.utility.sample.sampleCommon.'
B='fa.utility.sample.sampleMisc.'
marks=('startIndex','loopIndex','endIndex')
ranges={'startPointFine':(0,255),'loopStartPointFine':(0,255),'loopEndPointFine':(0,255),
        'loopMode':(0,3),'loopTune':(14,114),'originalKey':(0,127),'timeStretchWindowType':(0,9),
        'bpm':(500,30000),'gain':(0,2),'level':(0,127),'fineTune':(14,114)}
def clamp(v,a,b):return max(a,min(b,v))
def spans(notes):
    out=[]
    for n,item in enumerate(notes):
        if not item[1]:continue
        if out and out[-1][1]==n-1 and out[-1][2]==item:out[-1][1]=n
        else:out.append([n,n,item])
    return out

class Samples:
    def __init__(self,app):
        self.app=app
        self.L=app.layout
        self.v=self.L.value
        self.d=self.L.values
        self.banks={2:{},3:{}}
        self.selected=[]
        self.player=Player()
        self.points=[]
        self.document=None
        self.d[V+'sampleState']=3
        for key,(a,b) in ranges.items():self.L.view_fields[B+key]=(a,b,a)
    @property
    def bank(self):return self.banks[self.v(V+'sampleGroupID')]
    @property
    def sound(self):return self.bank.get(self.v(V+'sampleNumberL'))
    def select(self,i,shift=False):
        self.player.stop()
        start=self.selected[0] if shift and self.selected else i
        self.selected=[j for j in range(start,i+(1 if i>=start else -1),1 if i>=start else -1) if j in self.bank]
        self.d[V+'sampleNumberL']=i
        self.d[V+'wholeMemory']=sum(len(sound.data) for sound in self.bank.values())//512
        self.d[V+'remainMemory']='—'
        self.d[Z+'currentSampleNumber']=i
        self.d[V+'viewRangeLo']=0
        self.d[V+'dotSamples']=max(1,math.ceil(self.sound.frames/480)) if self.sound else 1
        self.set_points([])
        self.sync()
    def sync(self):
        s=self.sound
        self.d[V+'sampleState']=0 if s else 3
        self.d[V+'sampleSelectState']=min(len(self.selected),2) if s else 0
        if not s:return
        self.d[A+'sampleName']=s.name
        self.d[A+'absoluteEndIndex']=s.frames-1
        for key in marks:self.d[A+key]=s.params[key]
        for k in ranges:self.d[B+k]=s.params.get(k,64 if k=='loopTune' else 0)
        self.d[V+'viewRangeLo']=clamp(self.v(V+'viewRangeLo'),0,max(0,s.frames-480*self.v(V+'dotSamples')))
    def load(self):
        paths=filedialog.askopenfilenames(parent=self.app.root,title='Load local samples into the selected bank',filetypes=[('PCM WAV','*.wav *.WAV')])
        if not paths:return
        entries={}
        try:
            for path in paths:
                m=re.fullmatch('smpl([0-9]+)',Path(path).stem,re.I)
                i=int(m[1]) if m else 1
                while i in entries or i in self.bank:i+=1
                if not 1<=i<=16383:raise ValueError('Invalid sample slot')
                entries[i]=Sound.load(path)
        except (OSError,EOFError,wave.Error,ValueError) as error:
            return messagebox.showerror('Load samples',str(error),parent=self.app.root)
        self.bank.update(entries)
        self.select(min(entries))
        self.d[V+'listCurRangeLo']=sorted(self.bank).index(min(entries))+1
        self.app.open_window(next(p for p in self.L.windows if p['type']=='SampleView'))
        self.app.redraw()
        self.app.status.set(f'Loaded {len(entries)} local WAV samples. Export edits before closing.')
    def export(self):
        if not self.sound:return self.app.status.set('Choose a local sample first.')
        path=filedialog.asksaveasfilename(parent=self.app.root,initialfile=self.sound.name+'.wav',defaultextension='.wav')
        if path:self.sound.save(path)
    def set_points(self,points):
        self.points=sorted(set(points))[:15]
        for i in range(15):self.d[M+f'chop.chopPoint[{i}].frame']=self.points[i] if i<len(self.points) else 0
        self.d[M+'chop.edit.chopPointCount']=len(self.points)
        key=M+'chop.edit.currentChopId'
        self.d[key]=clamp(self.v(key),0,max(0,len(self.points)-1))
    def auto(self,op):
        s=self.sound
        v=lambda k:self.v(M+'chop.autoChop.'+k)
        if op=='Level':
            threshold=3276*v('level')
            pts=[]
            prev=0
            for i in range(s.frames):
                amp=abs(s.data[i*s.channels])
                if prev<threshold<=amp and i>(pts[-1] if pts else 0)+s.rate//30:pts.append(i)
                prev=amp
                if len(pts)==15:break
        else:
            step=s.frames/v('divide') if op=='Divide' else self.beat()*(1/8,1/6,1/4,1/3,1/2,2/3,1,2,4,8)[v('beat')]
            pts=[round(i*step) for i in range(1,16) if 0<round(i*step)<s.frames]
        self.set_points(pts)
    def beat(self):return round(self.sound.rate*6000/self.sound.params['bpm'])
    def modify(self,op):
        pending={}
        for slot in self.selected:
            parts=self.bank[slot].modify(op,lambda key:self.v(M+key),self.points)
            for s in parts:
                i=slot if self.v(M+op[0].lower()+op[1:]+'.overwrite') else max([0,*self.bank,*pending])+1
                if i>16383:raise ValueError('No empty slots')
                pending[i]=s
        self.bank.update(pending)
        self.select(min(pending))
        self.d[V+'listCurRangeLo']=sorted(self.bank).index(min(pending))+1
        self.app.status.set(f'{op} completed locally. Export WAV to keep changes.')
    def address(self):
        return ((96+8*self.v(Z+'currentMultisampleBank'))<<21)+32768*self.v(Z+'currentMultisampleIndex')
    def read(self,a):
        if self.document is None:return bytes(12)
        fax,raw=self.document
        off=fax.offset(a)
        return bytes(self.L.memory.get(a+i,raw[off+i]) for i in range(12))
    def notes(self):
        rows=[]
        for n in range(128):
            raw=self.read(self.address()+2048+128*n)
            rows.append(tuple(number(raw[i:i+4],4) for i in (0,4,8)))
        return rows
    def store(self,notes):
        for i,(a,b) in enumerate(zip(self.notes(),notes)):
            if a!=b:self.L.memory.update(enumerate(b''.join(digits(j,4,4) for j in b),self.address()+2048+128*i))
    def choose_key(self,n,shift=False):
        n=clamp(n,0,127)
        if not shift:self.d[Z+'currentKey']=n
        lo,hi=sorted([n,self.v(Z+'currentKey')])
        self.d[Z+'keySelectionLowerBound']=lo
        self.d[Z+'keySelectionUpperBound']=hi
    def zone(self,op,args,parent):
        notes=self.notes()
        n=self.v(Z+'currentKey')
        a,b,item=next((r for r in spans(notes) if r[0]<=n<=r[1]),(n,n,notes[n]))
        lo,hi=(self.v(Z+'keySelection'+s+'Bound') for s in ('Lower','Upper'))
        if op=='SelectMultisample':
            i=simpledialog.askinteger('Select multisample','USER 1–128 or CARD 129–256',minvalue=1,maxvalue=256,parent=parent)
            if i:self.d[Z+'currentMultisampleBank'],self.d[Z+'currentMultisampleIndex']=divmod(i-1,128)
            return
        if op=='SampleSelect':
            i=simpledialog.askinteger('Select sample','Local sample number',minvalue=1,maxvalue=16383,parent=parent)
            if i in self.bank:self.select(i)
            elif i:raise ValueError('Load the WAV sample first.')
            return
        if op=='Assign':
            if not self.sound:raise ValueError('Choose a sample first.')
            i=self.v(V+'sampleNumberL')
            notes[lo:hi+1]=[(self.v(V+'sampleGroupID'),i,0)]*(hi-lo+1)
        elif op=='EraseAll':
            if not messagebox.askyesno('Erase all','Clear every zone in this document multisample?',parent=parent):return
            notes=[(0,0,0)]*128
        elif op=='Erase':
            if lo==hi:lo,hi=a,b
            notes[lo:hi+1]=[(0,0,0)]*(hi-lo+1)
        elif op=='ShiftAllZone':
            delta=args[0]
            if notes[-1 if delta>0 else 0][1]:raise ValueError('A zone is at the keyboard limit.')
            notes=[(0,0,0)]+notes[:-1] if delta>0 else notes[1:]+[(0,0,0)]
            self.choose_key(n+delta)
        elif op=='ShiftCurrentZone':
            side,delta=args
            left=a+(delta if side<=0 else 0)
            right=b+(delta if side>=0 else 0)
            if not 0<=left<=right<128:raise ValueError('Zone limit reached.')
            notes[a:b+1]=[(0,0,0)]*(b-a+1)
            if any(row[1] for row in notes[left:right+1]):raise ValueError('Another zone occupies this range.')
            notes[left:right+1]=[item]*(right-left+1)
            self.choose_key(clamp(n+delta,left,right))
        else:
            sound=self.sound if op=='PreviewCurrentSample' else self.banks.get(item[0],{}).get(item[1])
            if not sound:raise ValueError('Load the corresponding local WAV first.')
            if op=='EditCurrentZoneSample':
                k=('originalKey','fineTune','level')[args[0]]
                sound.params[k]=clamp(sound.params[k]+args[1],*ranges[k])
            else:self.player.play(sound,0,sound.frames)
            return
        self.store(notes)
    def rows(self,k):
        if 'ZoneList' in k:return spans(self.notes())
        return sorted(self.bank)
    def window(self,overview=False):
        if overview:return 0,self.sound.frames
        return self.v(V+'viewRangeLo'),min(self.sound.frames,480*self.v(V+'dotSamples'))
    def formatted(self,k,val,c):
        if k=='editBPM':return self.v(B+'bpm')*1000/max(1,val)
        if k=='editTime':return (self.sound.frames/self.sound.rate if self.sound else 0)*val/100000
        return val/int(c.get('divisionValue',1))
    def draw(self,e,x,y,c,w,h):
        k=c['type']
        if k in ('background','picture','staticText','latchButton','combo','slider','incrementButton','edit'):return False
        canvas=e.canvas
        s=self.sound
        def text(dx,dy,t,color='#88f5ff'):
            canvas.create_text(x+dx,y+dy,text=t,anchor='nw',fill=color,font=('Courier',-10*e.owner.scale))
        def rect(dx,dy,r,b,color):
            canvas.create_rectangle(x+dx,y+dy,x+r,y+b,outline='',fill=color)
        if k=='fantomXMultisampleKeyboard':w,h=616,40
        if 'StatusControl' in k:
            n=self.v(Z+'currentKey')
            g,i,_=self.notes()[n]
            sample=self.banks.get(g,{}).get(i)
            p=sample.params if sample else {}
            fields=[n,{2:'USER',3:'CARD'}.get(g,'-'),i,sample.name[:14] if sample else '-',
                    p.get('originalKey','-'),p.get('fineTune',64)-64,p.get('level','-')]
            text(0,0,fields[int(c['column'])],'#122d26')
            return True
        if 'EntityNamePrefix' in k:
            text(0,0,('U','C')[self.v(Z+'currentMultisampleBank')]+f"{self.v(Z+'currentMultisampleIndex')+1:03}")
            return True
        if 'EntityNameEdit' in k:
            text(65,3,self.read(self.address()).decode('ascii','replace').strip(' \0') or 'Untitled')
        elif 'ListControl' in k:
            rows=self.rows(k)
            first=self.v(c['firstVisibleRowValueRef'])-self.v(c['firstRowValueRef'])
            rh=int(c['rowHeight'])
            rect(0,0,w,h,'#101e32')
            text(2,0,'  '.join(c['headerTexts'].replace(chr(92)+'s','').split(',')))
            if not rows:text(3,rh,'Samples menu > Load WAV…' if 'Zone' not in k else 'Select keys and assign a sample')
            for j,row in enumerate(rows[first:first+h//rh-1],1):
                if 'Zone' in k:
                    a,b,(g,i,_)=row
                    sound=self.banks.get(g,{}).get(i)
                    active=a<=self.v(Z+'currentKey')<=b
                    t=f'{a:3} – {b:3}    {g}/{i:04}  '
                else:
                    sound=self.bank[row]
                    active=row in self.selected
                    t=f'{row:04}  '
                if sound:
                    p=sound.params
                    t+=f'{sound.name:16} '
                    if 'Multisample' in k:t+=f"{p['originalKey']:3} "
                    if 'Zone' in k:t+=f"{p['fineTune']-64:+3} {p['level']:3} "
                    t+=f'{sound.channels} {len(sound.data)//512}K'
                if active:rect(0,j*rh,w,(j+1)*rh,'#286485')
                text(2,j*rh,t[:w//6],'#ffffff')
        elif k in ('fantomXOverviewControl','fantomXSampleViewControl','fantomXPreviewControl'):
            rect(0,0,w,h,'#08192c')
            if s:
                start,count=self.window(k!='fantomXSampleViewControl')
                if h>10:
                    scale=1 if 'Overview' in k else self.v(V+'dataScale')
                    for j in range(w):
                        left=start+j*count//w
                        right=start+(j+1)*count//w
                        data=s.data[left*s.channels:max(left+1,right)*s.channels:max(1,(right-left)*s.channels//256)]
                        line=lambda val:clamp(h*.5-val*scale*h/65536,0,h-1)
                        if data:canvas.create_line(x+j,y+line(max(data)),x+j,y+line(min(data))+1,fill='#3ebecd')
                for pos,color in [(s.params[key],col) for key,col in zip(marks,('#61ef74','#ffd147','#ff6356'))]+[(p,'#e88eff') for p in self.points]:
                    dx=(pos-start)*(w-1)/count
                    if 0<=dx<w:rect(dx,0,dx+1,h,color)
        elif k in ('fantomXMultisampleKeyboard','fantomXMultisampleZoneControl','fantomXMultisampleOriginalKeyControl'):
            notes=self.notes()
            for i in range(88):
                n=21+i+12*(self.v(Z+'octaveShift')-64)
                if not 0<=n<=127:continue
                g,j,_=notes[n]
                sound=self.banks.get(g,{}).get(j)
                if 'Original' in k:
                    if sound and sound.params['originalKey']==n:rect(i*7,0,i*7+6,h,'#ff8533')
                elif 'Zone' in k:rect(i*7,0,i*7+7,h,('#427d92' if j%2 else '#755db3') if j else '#203140')
                else:
                    active=self.v(Z+'keySelectionLowerBound')<=n<=self.v(Z+'keySelectionUpperBound')
                    rect(i*7,0,i*7+6,h,'#69d1dc' if active else '#161617' if n%12 in (1,3,6,8,10) else '#fafafa')
        elif k in ('scroll','fantomXWaveScroll'):
            if k=='scroll':
                low=self.v(c['scrollRangeLowerValueRef'])
                ratio=(self.v(c['currentRangeLowerValueRef'])-low)/max(1,len(self.rows(c['currentRangeLowerValueRef'].replace('zoneList','ZoneList')))-1)
                dy=ratio*(h-12)
                rect(0,dy,w,dy+12,'#54c3d4')
            elif s:
                start,count=self.window()
                rect(start*w/s.frames,0,(start+count)*w/s.frames,h,'#54c3d4')
        elif k in ('editDouble','editTime','editBPM'):
            text(0,0,f"{self.formatted(k,self.v(c['valueRef']),c):.{c.get('precision',3)}f}")
        else:return False
        e.hits.append((x,y,w,h,c))
        return True
    def click(self,e,event,hit,px,py):
        x,y,w,h,c=hit
        k=c['type']
        ref=self.L.key(c.get('valueRef',''))
        key=ref.split('.')[-1]
        action=c.get('function','')
        delta=int(c.get('deltaValue',0))
        s=self.sound
        u=clamp((px-x)/max(1,w-1),0,1)
        v=clamp((py-y)/max(1,h-1),0,1)
        shift=getattr(event,'state',0)&1
        if action.startswith('MultisampleEdit'):
            self.zone(action[15:],[int(z) for z in c.get('arguments','').split(',') if z],e.root)
        elif 'EntityNameEdit' in k:
            name=simpledialog.askstring('Multisample','Name',initialvalue=self.read(self.address()).decode('ascii','replace').strip(' \0'),parent=e.root)
            if name is not None:self.L.memory.update(enumerate(name[:12].encode('ascii','replace').ljust(12),self.address()))
        elif 'ListControl' in k:
            rows=self.rows(k)
            j=self.v(c['firstVisibleRowValueRef'])-self.v(c['firstRowValueRef'])+int((py-y)//int(c['rowHeight']))-1
            if 0<=j<len(rows):
                if 'Zone' in k:self.choose_key(rows[j][0]);self.choose_key(rows[j][1],True)
                else:self.select(rows[j],shift)
            elif not rows and 'Zone' not in k:self.load()
        elif k in ('scroll','scrollButton'):
            low=self.v(c['scrollRangeLowerValueRef'])
            field=c['currentRangeLowerValueRef']
            last=low+max(0,len(self.rows(field.replace('zoneList','ZoneList')))-1)
            self.d[field]=clamp(self.v(field)+delta if delta else round(low+(last-low)*v),low,last)
        elif k.startswith('fantomXMultisample'):
            self.choose_key(21+int((px-x)//7)+12*(self.v(Z+'octaveShift')-64),shift)
        elif k=='fantomXSampleViewGroupButton':
            self.d[ref]=int(c['onValue'])
            self.d[V+'listCurRangeLo']=1
            self.select(min(self.bank,default=1))
        elif key=='octaveShift':self.d[ref]=clamp(self.v(ref)+delta,62,66)
        elif key=='modifyView':
            if c.get('onValue')=='0':
                self.d[ref]=0
                e.close_panel()
            elif s:return False
            else:raise ValueError('Load a local sample first.')
        elif not s:raise ValueError('Choose Samples → Load WAV first.')
        elif action=='SampleUnload':
            if messagebox.askokcancel('Unload samples','Discard the selected local copies?',parent=e.root):
                for i in self.selected:self.bank.pop(i,None)
                self.select(min(self.bank,default=1))
                self.d[V+'listCurRangeLo']=1
        elif action.startswith('SampleChopAuto'):self.auto(action[14:])
        elif action.startswith('Sample'):
            self.modify(action[6:])
            self.d[V+'modifyView']=0
            e.close_panel()
        elif k=='fantomXChopPreviewButton':
            pts=[0,*self.points,s.frames]
            j=int(c['onValue'])-1
            if j+1<len(pts):self.player.play(s,pts[j],pts[j+1])
            else:e.status.set('No slice assigned to this pad.')
        elif 'Preview' in k or 'Scrub' in k:
            if 'Scrub' in k:
                pos=s.params[marks[int(c['onValue'])-1]]
                self.player.play(s,max(0,pos-s.rate//8),min(s.frames,pos+s.rate//8))
            elif 'Control' in k:self.player.play(s,round(u*(s.frames-1)),s.frames)
            elif self.player.active():self.player.stop()
            else:self.player.play(s,s.params['startIndex'],s.params['endIndex']+1)
        elif k.startswith('fantomXWaveScroll') or 'Overview' in k:
            start,count=self.window()
            self.d[V+'viewRangeLo']=round(start+delta*count/10 if delta else u*(s.frames-count))
        elif k=='fantomXSampleViewControl':
            start,count=self.window()
            pos=start+round(u*(count-1))
            if e.page['type']=='SampleModifyChop':
                mode=self.v(M+'chop.edit.mode')
                pts=self.points.copy()
                if mode==1 and 0<pos<s.frames:pts.append(pos)
                elif pts:
                    j=min(range(len(pts)),key=lambda i:abs(pts[i]-pos))
                    if mode==2:pts.pop(j)
                    else:self.d[M+'chop.edit.currentChopId']=j
                self.set_points(pts)
            else:self.marker(min(marks,key=lambda t:abs(s.params[t]-pos)),pos)
        elif k=='edit':
            name=simpledialog.askstring('Sample','Name',initialvalue=s.name,parent=e.root)
            if name:s.name=name[:16]
        else:
            val=self.v(ref)
            lo,hi=self.L.view_fields.get(ref,(0,s.frames-1))[:2]
            if key=='dotSamples':hi=max(1,math.ceil(s.frames/480))
            if key.startswith('envAddress'):hi=s.frames-1
            if k=='latchButton':
                on=int(c.get('onValue',1))
                val=int(c.get('offValue',0)) if val==on else on
            elif delta:
                if key=='dotSamples':val=round(val*2**delta)
                elif k=='fantomXTimeIncButton':val+=round(delta*100*s.rate/s.frames)
                else:val+=delta*(self.beat() if c.get('beat')=='1' else 1)
            elif 'Slider' in k or k in ('slider','fantomXScaleScroll'):
                val=round(lo+(hi-lo)*(u if w>h else 1-v))
            elif 'combo' in k.lower():
                labels=self.L.maps['stringTable'].get(c.get('stringTableRef'),{}).get('table','').split(',')
                if labels==[''] and hi-lo<256:labels=[str(i) for i in range(lo,hi+1)]
                if k=='fantomXChopIdCombo':labels=[str(i+1) for i in range(max(1,len(self.points)))]
                menu=Menu(e.root,tearoff=False)
                def choose(n):
                    self.d[ref]=n
                    if ref.startswith(B):s.params[key]=n
                    e.redraw()
                for i,label in enumerate(labels[:hi-lo+1]):menu.add_command(label=label.strip(),command=lambda n=lo+i:choose(n))
                try:menu.tk_popup(*e.popup_position(x,y+h))
                finally:menu.grab_release()
                return True
            elif k in ('editBPM','editTime','editDouble'):
                f=simpledialog.askfloat('Edit',{'editTime':'Seconds','editBPM':'BPM'}.get(k,'BPM' if key=='bpm' else 'Percent'),initialvalue=self.formatted(k,val,c),minvalue=.001,parent=e.root)
                if f is None:return True
                val=round(s.params['bpm']*1000/f if k=='editBPM' else f*s.rate*100000/s.frames if k=='editTime' else f*int(c['divisionValue']))
            else:
                val=simpledialog.askinteger('Edit',key,initialvalue=val,minvalue=lo,maxvalue=hi,parent=e.root)
                if val is None:return True
            val=clamp(val,lo,hi)
            if key in marks:self.marker(key,val)
            elif key=='frame':
                pts=self.points.copy()
                i=self.v(M+'chop.edit.currentChopId')
                pts[i:i+1]=[val] if val else []
                self.set_points(pts)
            elif ref.startswith(B):s.params[key]=val
            else:self.d[ref]=val
        self.sync()
        e.redraw()
        return True
    def marker(self,key,val):
        p=self.sound.params
        if key=='startIndex':p[key]=min(val,p['endIndex'])
        elif key=='endIndex':p[key]=max(val,p['startIndex'])
        else:p[key]=val
        p['loopIndex']=clamp(p['loopIndex'],p['startIndex'],p['endIndex'])
    def read_name(self):
        def received(rows):
            name=rows[0].decode('ascii','replace').strip(' \0')
            self.app.status.set('Current device sample · '+(name or '(empty)'))
        self.app.midi.read_blocks([(number(bytes.fromhex('0f 02 00 00')),None,16)],received,self.app.root,'Reading current sample name')
