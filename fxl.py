import struct
from dataclasses import dataclass, field

KINDS = ('Patch','Performance','Rhythm','Arpeggio','Rhythm pattern','Chord','Rhythm group')
SIGNATURE = b'FantomXLibrarianFile0000'.ljust(32,b' ')

@dataclass
class Bank:
    header: bytes = SIGNATURE + bytes(128)
    rows: list = field(default_factory=lambda: [[] for _ in KINDS])
    tail: bytes = b''
    svd_template: bytes | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, data):
        if len(data)<160 or data[:32]!=SIGNATURE:
            raise ValueError('Unrecognised Fantom-X library header')
        bank = cls(data[:160])
        pos = 160
        for rows,count in zip(bank.rows,struct.unpack_from('>7I',data,32)):
            for _ in range(count):
                if pos+4>len(data):
                    raise ValueError('Truncated FXL record length')
                size = struct.unpack_from('>I',data,pos)[0]
                pos+=4
                if not size or pos+size>len(data):
                    raise ValueError('Invalid FXL record length')
                rows.append(data[pos:pos+size])
                pos+=size
        bank.tail = data[pos:]
        return bank

    def dump(self):
        head = bytearray(self.header)
        struct.pack_into('>7I',head,32,*(len(rows) for rows in self.rows))
        return bytes(head)+b''.join(struct.pack('>I',len(row))+row for rows in self.rows for row in rows)+self.tail

def first_name(row):
    size = int.from_bytes(row[:4], 'big')
    return row[4:4+min(size,12)].decode('ascii','replace').strip(' \0') or '(unnamed)'

def record_blocks(row, count):
    pos = 0
    result = []
    for _ in range(count):
        if pos+4>len(row):
            raise ValueError('Incomplete FXL parameter block')
        size = int.from_bytes(row[pos:pos+4],'big')
        pos+=4
        if pos+size>len(row):
            raise ValueError('Truncated FXL parameter block')
        result.append(row[pos:pos+size])
        pos+=size
    return result

def make_record(blocks):
    """Encode the parameter blocks followed by four empty memo fields."""
    return b''.join(struct.pack('>I',len(block))+block for block in blocks)+bytes(4)

# The original serializers write four zero-terminated memo strings after the blocks.
BLOCK_COUNTS = (9,55,92,17,17,1,1)
NAME_FIELDS = ((0,12),(0,12),(0,12),(2,16),(2,16),(128,16),(0,16))
SLOT_COUNTS = (256,64,32,128,256,64,32)

def initial_bank():
    import gzip
    from pathlib import Path
    template=Bank.load(gzip.decompress(Path(__file__).with_name('initial.fxl.gz').read_bytes()))
    return Bank(rows=[records*count for records,count in zip(template.rows,SLOT_COUNTS,strict=True)])

def sound_name(row,kind):
    start,width=NAME_FIELDS[kind]
    data=record_blocks(row,1)[0][start:start+width]
    return data.decode('ascii','replace').strip(' \0')

def memo_fields(row,kind):
    blocks=record_blocks(row,BLOCK_COUNTS[kind])
    pos=sum(len(block)+4 for block in blocks)
    fields=row[pos:].split(b'\0',4)
    if len(fields)!=5:
        raise ValueError('Incomplete FXL memo fields')
    return pos,fields[:4],fields[4]

def edit_memo(row,kind,index,text):
    pos,memos,tail=memo_fields(row,kind)
    if '\0' in text:raise ValueError('Memo contains a null character')
    memos[index]=text.encode('cp1252')
    return row[:pos]+b'\0'.join([*memos,tail])
