"""Non-destructive local PCM sample workbench."""
from array import array
from dataclasses import dataclass,field
from pathlib import Path
import json,math,sys,wave,struct,subprocess,shutil,tempfile,os

def clip(v):return max(-32768,min(32767,round(v)))

@dataclass
class Sound:
    name:str
    data:array
    rate:int=44100
    channels:int=1
    params:dict=field(default_factory=dict)
    def __post_init__(self):
        if not self.frames:raise ValueError('Empty sample')
        self.params.setdefault('startIndex',0)
        self.params.setdefault('loopIndex',0)
        self.params.setdefault('endIndex',self.frames-1)
        self.params.setdefault('bpm',12000)
        self.params.setdefault('originalKey',60)
        self.params.setdefault('level',127)
        self.params.setdefault('fineTune',64)
    @property
    def frames(self):return len(self.data)//self.channels
    @classmethod
    def load(cls,path):
        with wave.open(str(path),'rb') as src:
            channels=src.getnchannels()
            if channels not in (1,2) or src.getsampwidth()!=2:raise ValueError('Choose 16-bit mono or stereo PCM WAV files.')
            samples=array('h',src.readframes(src.getnframes()))
            if sys.byteorder!='little':samples.byteswap()
            sound=cls(Path(path).stem[:16],samples,src.getframerate(),channels)
        # Editor-specific RIFF chunk. Standard WAV decoders skip unknown chunks.
        with open(path,'rb') as f:
            f.seek(12)
            while len(header:=f.read(8))==8:
                tag,size=struct.unpack('<4sI',header)
                if tag==b'FXED' and size<8192:
                    info=json.loads(f.read(size))
                    if not isinstance(info,dict) or not isinstance(info.get('params'),dict):raise ValueError('Invalid sample settings')
                    from editor_samples import ranges,marks
                    for key,(lo,hi) in {**ranges,**dict.fromkeys(marks,(0,sound.frames-1))}.items():
                        v=info['params'].get(key)
                        if type(v) is int and lo<=v<=hi:sound.params[key]=v
                    p=sound.params
                    if not p['startIndex']<=p['loopIndex']<=p['endIndex']:raise ValueError('Invalid sample markers')
                    sound.name=str(info.get('name',sound.name))[:16]
                    break
                f.seek(size+(size%2),1)
        return sound
    def save(self,path,start=0,end=None):
        pcm=self.data[start*self.channels:(self.frames if end is None else end)*self.channels]
        if sys.byteorder!='little':pcm.byteswap()
        with wave.open(str(path),'wb') as out:
            out.setparams((self.channels,2,self.rate,0,'NONE','not compressed'))
            out.writeframes(pcm.tobytes())
        if start==0 and end is None:
            data=json.dumps(dict(name=self.name,params=self.params)).encode()
            with open(path,'r+b') as f:
                f.seek(0,2)
                f.write(struct.pack('<4sI',b'FXED',len(data))+data+bytes(len(data)%2))
                size=f.tell()-8
                f.seek(4)
                f.write(struct.pack('<I',size))
    def modify(self,op,v,points=()):
        p=self.params.copy()
        c=self.channels
        data=self.data
        def part(a,b):
            q={**p,'startIndex':0,'loopIndex':max(0,min(b-a-1,p['loopIndex']-a)),'endIndex':b-a-1}
            return Sound(self.name,data[a*c:b*c],self.rate,c,q)
        if op=='Truncate':return [part(p['startIndex'],p['endIndex']+1)]
        if op=='Chop':
            edges=[0]+sorted({x for x in points if 0<x<self.frames})+[self.frames]
            if len(edges)<3:raise ValueError('Set at least one chop point.')
            return [part(a,b) for a,b in zip(edges,edges[1:])]
        if op=='Normalize':
            gain=32767/max(1,max(map(abs,data)))
            out=array('h',(clip(x*gain) for x in data))
        elif op=='Emphasis':
            out=array('h')
            prev=[0.0]*c
            for i,x in enumerate(data):
                j=i%c
                if v('emphasis.type'):y=(x+.85*prev[j])/1.85
                else:y=1.85*x-.85*prev[j]
                prev[j]=y if v('emphasis.type') else x
                out.append(clip(y))
        elif op=='Amp':
            env=sorted((v(f'amp.envAddress{i}'),v(f'amp.envRate{i}')/100) for i in range(1,5))
            if not v('amp.point'):env=[(0,v('amp.envRate1')/100)]
            env=[(-1,env[0][1])]+env+[(self.frames,env[-1][1])]
            out=array('h')
            j=0
            for i,x in enumerate(data):
                frame=i//c
                while frame>=env[j+1][0]:j+=1
                a,g=env[j];b,h=env[j+1]
                out.append(clip(x*(g+(h-g)*(frame-a)/(b-a))))
        elif op=='TimeStretch':
            # Overlap-add grains at the original pitch, with a triangular crossfade.
            ratio=v('timeStretch.rate')/100000
            length=max(1,round(self.frames*ratio))
            hop=max(1,min(self.frames//4,int(self.rate*(.005+.002*v('timeStretch.type')))))
            out=array('h',[0])*(length*c)
            for dest in range(-hop,length,hop):
                src=round(dest/ratio)
                if dest>=0 and ratio!=1 and hop>8:
                    radius=max(1,hop*v('timeStretch.adjust')//40)
                    def cost(pos):
                        return sum(abs(out[(dest+i)*c]-data[clamped*c]*(1-i/hop))
                                   for i in range(0,min(hop,length-dest),max(1,hop//16))
                                   for clamped in [max(0,min(self.frames-1,pos+i))])
                    src=min(range(src-radius,src+radius+1,max(1,radius//10)),key=cost)
                for i in range(max(0,-dest),min(2*hop,length-dest)):
                    gain=1-abs(i-hop)/hop
                    pos=max(0,min(self.frames-1,src+i))
                    for ch in range(c):
                        ix=(dest+i)*c+ch
                        out[ix]=clip(out[ix]+gain*data[pos*c+ch])
            for k in ('startIndex','loopIndex','endIndex'):p[k]=min(length-1,round(p[k]*ratio))
            p['bpm']=max(500,min(30000,round(p['bpm']/ratio)))
        else:raise ValueError(op)
        return [Sound(self.name,out,self.rate,c,p)]

class Player:
    def __init__(self):
        self.process=None
        self.tmp=None
    def active(self):
        if sys.platform=='win32' and self.tmp:
            import time
            return time.monotonic()<self.until
        return self.process is not None and self.process.poll() is None
    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait()
        if self.tmp:
            if sys.platform=='win32':
                import winsound
                winsound.PlaySound(None,0)
            self.tmp.cleanup()
            self.tmp=None
    def play(self,sound,start,end):
        self.stop()
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)/'preview.wav'
        sound.save(path,start,end)
        if sys.platform=='win32':
            import winsound
            import time
            self.until=time.monotonic()+(end-start)/sound.rate
            winsound.PlaySound(str(path),winsound.SND_FILENAME|winsound.SND_ASYNC)
        else:
            player=next((shutil.which(cmd) for cmd in ('afplay','paplay','aplay') if shutil.which(cmd)),None)
            if not player:raise ValueError('Install paplay or aplay for local WAV playback.')
            self.process=subprocess.Popen([player,str(path)])
