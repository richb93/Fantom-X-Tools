"""Offline round-trip checks and reproducible example files."""
import math
from pathlib import Path
import struct
import sys
import tempfile
import wave
from disc import Disc, DATA, CLUSTER
from fxl import Bank, first_name, record_blocks, make_record
from protocol import packet, split_dump
from svd import Sounds, P_FORMAT, directory


def examples(folder):
    folder.mkdir(exist_ok=True)
    image = bytearray(DATA + CLUSTER)
    image[4:14] = b'S770 MR25A'
    struct.pack_into('<H', image, 0x11c, 1)
    for offset, name, kind in [(0xcd800, b'Sine C4', 0x44), (1324*512, b'Test keys', 0x42)]:
        image[offset:offset+16] = name.ljust(16, b' ')
        image[offset+16] = kind
    struct.pack_into('<HH', image, 0xcd800+28, 2, 1)
    struct.pack_into('<H', image, 0x80800+4, 0xffff)
    for offset in [32, 48, 64]:
        struct.pack_into('<H', image, 0x1d5800+offset, 0xffff)
    struct.pack_into('<5I', image, 0x255800+16, 0, 0, 4095<<8, 0, 0)
    image[0x255800+44:0x255800+46] = bytes([1, 60])
    for i in range(4096):
        struct.pack_into('<h', image, DATA+2*i, round(12000*math.sin(i*2*math.pi*24/4096)))
    (folder/'demo.img').write_bytes(image)
    bank = Bank()
    for name in [b'Test keys', b'Second keys']:
        blocks = Sounds().blocks(P_FORMAT)
        blocks[0][:12] = name.ljust(12, b' ')
        bank.rows[0].append(make_record(blocks))
    (folder/'demo.fxl').write_bytes(bank.dump())
    (folder/'demo.syx').write_bytes(packet(17, 0x1f*128**3, b'Test keys   '))


def check_fax():
    import gzip
    import json
    from fax import FaxLayout
    root = Path(__file__).resolve().parent
    with gzip.open(root / 'model.json.gz', 'rt') as stream:
        model = json.load(stream)
    layout = FaxLayout(model['fax_sections'])
    raw = gzip.decompress((root / 'skin' / 'initial.fax.gz').read_bytes())
    memory = layout.read_memory(raw, model['groups'].values())
    assert layout.dump(raw, memory) == raw
    for group, offset in [('Performance/common', 2097498), ('Patch keyboard/common', 2396203),
                          ('Rhythm pads/common', 2415789)]:
        address = model['groups'][group][0]
        assert layout.offset(address) == offset
        edited = layout.dump(raw, {address: ord('Z')})
        assert edited == raw[:offset] + b'Z' + raw[offset + 1:]
        assert layout.read_memory(edited, model['groups'].values())[address] == ord('Z')


def check_performance_transfer():
    from fxl import initial_bank, edit_memo, memo_fields
    from librarian_midi import transfer_indices, received_record, record_messages, user_sections
    from protocol import number
    import gzip
    import json
    with gzip.open(Path(__file__).with_name('model.json.gz'),'rt') as stream:
        model = json.load(stream)
    original = edit_memo(initial_bank().rows[1][0],1,0,'Keep me')
    plan = user_sections(1,0,model,original)
    blocks = record_blocks(original,55)
    for xr in (False,True):
        indices = transfer_indices(1,xr)
        assert len(indices) == (39 if xr else 55)
        assert plan[indices[38]][0] == (0x4003000 if xr else 0x4002800)
        messages = record_messages(original,plan,17,indices)
        addresses = [number(msg[6:10]) for msg in messages]
        assert (0x4002800 in addresses) == (not xr)
        assert 0x4003000 in addresses
        data = [blocks[i] for i in indices]
        data[-1] = bytes([42])+data[-1][1:]
        result = received_record(1,indices,data,original)
        assert record_blocks(result,55) == blocks[:-1]+[data[-1]]
        assert memo_fields(result,1)[1][0] == b'Keep me'


def check():
    check_performance_transfer()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        examples(folder)
        disc = Disc(folder/'demo.img')
        with wave.open(str(disc.export(disc.samples[0],folder))) as audio:
            assert audio.getparams()[:4] == (1, 2, 44100, 4096)
        for kit in (False, True):
            dest = folder/str(kit)
            disc.convert(disc.patches(), dest, kit)
            assert [row[2] for row in directory((dest/'IMPORT.SVD').read_bytes())] == ([0,1,0] if kit else [1,0,1])
            assert (dest/'SMPL0001.DAT').read_bytes() == next(folder.glob('*.wav')).read_bytes()
        raw = (folder/'demo.fxl').read_bytes()
        bank = Bank.load(raw)
        assert bank.dump() == raw and first_name(bank.rows[0][0]) == 'Test keys'
        assert len(record_blocks(bank.rows[0][0],len(P_FORMAT))) == len(P_FORMAT)
        msg = (folder/'demo.syx').read_bytes()
        assert split_dump(msg) == [msg]
        try:
            split_dump(msg[:-2]+bytes([(msg[-2]+1)%128,247]))
        except ValueError:
            pass
        else:
            raise AssertionError('Damaged checksum accepted')


if __name__ == '__main__':
    check()
    check_fax()
    if len(sys.argv)>1:
        examples(Path(sys.argv[1]))
    print('Offline checks passed.')
