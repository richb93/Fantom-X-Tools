"""Fantom-X SVD container and packed bank records."""
from pathlib import Path
import gzip
import json
import struct

from protocol import digits

P_FORMAT = [('common',56),('mfx',78),('chorus',42),('reverb',42),('tmt',32)]+[('tone',99)]*4
R_FORMAT = [('kit',14),('kit_mfx',78),('kit_chorus',42),('kit_reverb',42)]+[('key',122)]*88
WIDTHS = {b'PATa':664,b'RHYa':10928,b'MLSa':779}

def write_container(groups):
    offset = 16*(1+len(groups))
    directory = bytearray(struct.pack('>H4s10x',offset-2,b'SVD1'))
    payload = bytearray()
    for tag,records in groups:
        width = WIDTHS[tag]
        if any(len(record)!=width for record in records):
            raise ValueError('Invalid SVD record size')
        chunk = struct.pack('>4I',len(records),width,16,0)+b''.join(records)
        directory.extend(struct.pack('>4s4sII',tag,b'FANS',offset+len(payload),len(chunk)))
        payload.extend(chunk)
    return bytes(directory+payload)

def directory(data):
    if len(data)<16 or data[2:6]!=b'SVD1':
        raise ValueError('Expected SVD1 header')
    end=int.from_bytes(data[:2],'big')+2
    if not 16<=end<=len(data) or end%16:
        raise ValueError('Invalid SVD directory')
    result=[]
    for pos in range(16,end,16):
        tag,family,off,size=struct.unpack_from('>4s4sII',data,pos)
        if off<end or off+size>len(data) or size<16:
            raise ValueError('Invalid SVD chunk')
        count,width,begin,_=struct.unpack_from('>4I',data,off)
        if begin<16 or begin+count*width>size:
            raise ValueError('Invalid SVD record table')
        result.append((tag,family,count,width))
    return result

def packed(raw, fields, size):
    result=bytearray(size)
    accumulator=0
    for byte,(offset,width,bit,base,default,low,high) in zip(raw,fields,strict=True):
        if -8<width<0:
            accumulator=(accumulator|byte)<<-width
            continue
        value=accumulator|byte
        accumulator=0
        bits=abs(width)
        bias=64-base if low<base<64 else 0
        value-=bias
        if not 0<=value<1<<bits:
            value=default
        if not bits:
            continue
        length=(bits+bit+7)//8
        shift=length*8-bits-bit
        word=int.from_bytes(result[offset:offset+length],'big')
        mask=((1<<bits)-1)<<shift
        result[offset:offset+length]=((word&~mask)|((value<<shift)&mask)).to_bytes(length,'big')
    return result

class Sounds:
    def __init__(self):
        with gzip.open(Path(__file__).with_name('formats.json.gz'),'rt') as f:
            self.layout=json.load(f)
        self.patches=[]
        self.kits=[]
        self.multis=[]

    def blocks(self,fmt):
        return [bytearray.fromhex(self.layout[key]['initial']) for key,size in fmt]

    def finish(self,blocks,fmt,width):
        data=b''.join(packed(block,self.layout[key]['fields'],size)
                      for block,(key,size) in zip(blocks,fmt,strict=True))
        if len(data)>width:
            raise ValueError('Packed record exceeds its allocated size')
        return data.ljust(width,b'\0')

    def add_patch(self,name,layers):
        blocks=self.blocks(P_FORMAT)
        blocks[0][:12]=name
        for i,layer in enumerate(layers):
            enabled=any(layer)
            blocks[4][5+9*i]=int(enabled)
            if not enabled:
                continue
            multi_name=name if i==0 else name[:10]+f'-{i+1}'.encode()
            title=0
            for c in multi_name:
                title=(title<<7)|c
            record=(title<<4).to_bytes(11,'big')
            record+=b''.join(struct.pack('>HHH',2 if n else 0,n,0) for n in layer)
            self.multis.append(record)
            tone=blocks[5+i]
            tone[39]=3
            tone[40:44]=digits(2,4,4)
            tone[44:48]=digits(len(self.multis),4,4)
            tone[48:52]=bytes(4)
            tone[52]=3
        self.patches.append(self.finish(blocks,P_FORMAT,WIDTHS[b'PATa']))

    def add_kit(self,name,layers):
        blocks=self.blocks(R_FORMAT)
        blocks[0][:12]=name
        for key,tone in enumerate(blocks[4:],21):
            for i,layer in enumerate(layers):
                n=layer[key]
                pos=33+29*i
                tone[pos]=int(bool(n))
                if n:
                    tone[pos+1]=2
                    tone[pos+2:pos+6]=digits(2,4,4)
                    tone[pos+6:pos+10]=digits(n,4,4)
                    tone[pos+10:pos+14]=bytes(4)
        self.kits.append(self.finish(blocks,R_FORMAT,WIDTHS[b'RHYa']))

    def dump(self):
        return write_container([(b'PATa',self.patches),(b'RHYa',self.kits),(b'MLSa',self.multis)])
