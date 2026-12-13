"""Run without MIDI hardware. Simulate a Fantom that requires the write handshake."""
from types import SimpleNamespace
from unittest.mock import patch
import gzip,json
import studio
from protocol import number,packet,split_dump
from fxl import initial_bank,Bank,KINDS,SLOT_COUNTS,record_blocks,sound_name
from librarian_midi import user_sections,record_messages,transfer_indices

class Clock:
    def __init__(self):
        self.jobs={}
    def after(self,ms,fn):
        self.jobs[fn]=ms
        return fn
    def after_cancel(self,fn):
        self.jobs.pop(fn,None)
    def run(self):
        while self.jobs:
            fn=min(self.jobs,key=self.jobs.get)
            self.jobs.pop(fn)
            fn()

class Window:
    def __init__(self,parent,title,total,cancel):
        self.total=total
        self.label=SimpleNamespace(configure=lambda text:parent.events.append(text))
        parent.cancel=cancel
    def update(self,n):
        assert n<=self.total
    def close(self):pass
    def finishing(self):pass

def simulate(kind,xr,slots,issue=None):
    bank=initial_bank()
    xv=studio.ROOT.parent.parent/'Fantom-X_XV.fxl'
    if kind==0 and xv.exists():
        bank.rows[0]=Bank.load(xv.read_bytes()).rows[0][:256]
    ids=transfer_indices(kind,xr)
    batches,labels,checks=[],[],[]
    for slot in slots:
        row=bank.rows[kind][slot]
        plan=user_sections(kind,slot,model,initial.rows[kind][0])
        blocks=record_blocks(row,len(plan))
        batches.append(list(record_messages(row,plan,17,ids)))
        # The receiver must never need to reassemble a partial parameter.
        assert [(number(msg[6:10]),msg[10:-2]) for msg in batches[-1]] == [
            (plan[i][0],blocks[i]) for i in ids]
        if kind==0 and slot==0:
            mfx=batches[-1][1]
            assert mfx[6:10]==bytes.fromhex('30 00 02 00')
            assert len(mfx[10:-2])==145 and mfx[135:139]==blocks[1][125:129]
        labels.append(f'#{slot+1} {sound_name(row,kind)}')
        checks.append([(plan[i][0],blocks[i]) for i in ids])
    m=studio.Midi.__new__(studio.Midi)
    root=m.root=Clock()
    root.events=[]
    m.stop_preview=lambda:None
    m.status=SimpleNamespace(set=lambda text:setattr(root,'last',text))
    m.device=SimpleNamespace(get=lambda:17)
    m.listen=None
    mode=number(bytes.fromhex('0f 00 7f 00'))
    commit=number(bytes.fromhex('0f 00 10 01'))
    memory={}
    reads={}
    target=checks[0][1 if kind==0 else 0][0]
    if kind==0 and slots[0]==7:
        assert target==number(bytes.fromhex('30 07 02 00'))
    events=[]
    def send(message):
        msg=bytes(message.bytes())
        assert sum(msg[6:-1])%128==0 and msg[:5]==bytes.fromhex('f0 41 10 00 6b')
        a=number(msg[6:10])
        body=msg[10:-2]
        if msg[5]==17:
            if a==mode:
                events.append('check')
                if issue=='timeout':return
                data=bytes([int(issue=='busy')])
            elif a==mode+1:
                assert events[-1] in ('enter','wait')
                data=bytes([int(events[-1]=='wait')])
                events.append('wait')
                attempt=events.count('wait')
                if issue=='silent' or (issue=='retry' and attempt==1):
                    return
                if issue=='cancel_wait':
                    root.cancel()
                    return
                if issue=='busy_silent' and attempt>1:
                    return
                if issue=='busy_forever':
                    data=bytes([0])
            else:
                assert events[-1]=='exit'
                if issue=='verify_timeout':return
                data=bytes(memory[a+i] for i in range(number(body)))
                reads[a]=reads.get(a,0)+1
                if a==target and (issue=='mismatch' or (issue=='stale' and reads[a]<4)):
                    data=data[:-1]+bytes([data[-1]^1])
            for i in range(0,len(data),64):
                m.listen(packet(17,a+i,data[i:i+64]))
        else:
            split_dump(msg)
            if a==mode:
                events.append('enter' if body==b'\1' else 'exit')
            elif a==commit:
                assert body==b'\1'
                events.append('commit')
            else:
                assert events[-1]=='wait'
                if issue=='cancel' and not memory:root.cancel()
                if issue=='disconnect':raise OSError('Disconnected')
                for i,v in enumerate(body):
                    assert a+i not in memory
                    memory[a+i]=v
    m.connect=lambda *args:SimpleNamespace(send=send)
    with patch.object(studio,'TransferProgress',Window),patch.object(studio.messagebox,'showerror') as error:
        m.write_slots(root,'Write',batches,labels,checks)
        root.run()
        assert not m.writing and m.listen is None
        assert error.called==(issue in ('busy','timeout','disconnect','mismatch','busy_silent','busy_forever','verify_timeout')),root.last
    if issue in ('busy','timeout'):
        assert events==['check'] and not memory
        return
    if issue in ('busy_silent','busy_forever','cancel_wait'):
        assert events[-1]=='exit' and 'commit' not in events and not memory
        return
    if issue=='disconnect':
        assert events[-1]=='exit' and 'commit' not in events
        return
    waits=3 if issue=='silent' else 2
    assert events==['check','enter']+['wait']*waits+['commit','exit']
    n=1 if issue=='cancel' else len(slots)
    assert len(memory)==sum(len(b) for check in checks[:n] for _,b in check)
    assert [t.split(' · ')[1] for t in root.events if t.startswith('Writing ')]==labels[:n]
    if issue in ('stale','mismatch'):
        assert reads[target]==4
        assert all(v==1 for k,v in reads.items() if k!=target)
        if issue=='mismatch':assert 'still differs after 4 reads' in root.last
    if issue in (None,'silent','retry','stale'):assert root.last.startswith('Wrote and verified'),root.last

if __name__=='__main__':
    initial=initial_bank()
    model=json.loads(gzip.decompress((studio.ROOT/'model.json.gz').read_bytes()))
    for xr in (True,False):
        for kind,count in enumerate(SLOT_COUNTS):
            for slots in ([count-1],[count-1,0],range(count)):
                simulate(kind,xr,slots)
                simulate(kind,xr,slots,'silent')
                simulate(kind,xr,slots,'retry')
            simulate(kind,xr,[7],'stale')
            simulate(kind,xr,[7,0],'stale')
            simulate(kind,xr,[7],'mismatch')
            print('XR' if xr else 'Keyboard',KINDS[kind],count,'passed')
    for issue in ['cancel','mismatch','busy','timeout','disconnect','cancel_wait','busy_forever','busy_silent','verify_timeout']:
        simulate(0,True,[0,1],issue)
        print(issue,'passed')
