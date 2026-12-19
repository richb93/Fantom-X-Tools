"""Edit the 256 PATa slots in a complete FANS.SVD, retaining the container."""
import struct
from functools import lru_cache

from fxl import initial_bank, Bank, make_record, record_blocks, SLOT_COUNTS
from svd import Sounds, P_FORMAT, WIDTHS, packed

COUNT = SLOT_COUNTS[0]
WIDTH = WIDTHS[b'PATa']


def patch_offset(data):
    if len(data) < 32 or data[2:6] != b'SVD1':
        raise ValueError('Expected a Fantom-X SVD1 file.')
    end = int.from_bytes(data[:2], 'big') + 2
    if not 32 <= end <= len(data) or end % 16:
        raise ValueError('Invalid SVD directory length.')
    chunks = []
    start = None
    for pos in range(16, end, 16):
        tag, family, offset, size = struct.unpack_from('>4s4sII', data, pos)
        if not size:
            continue
        if offset < end or offset + size > len(data):
            raise ValueError('Invalid or incomplete SVD chunk.')
        chunks.append((offset, offset + size))
        if tag != b'PATa':
            continue
        if start is not None or family != b'FANS' or size < 16:
            raise ValueError('Expected one Fantom-X patch bank.')
        count, width, begin, _ = struct.unpack_from('>4I', data, offset)
        if (count, width) != (COUNT, WIDTH) or begin < 16 or begin + count * width > size:
            raise ValueError('Expected 256 complete Fantom-X user patches.')
        start = offset + begin
    chunks.sort()
    if any(b > c for (_, b), (c, _) in zip(chunks, chunks[1:])):
        raise ValueError('Overlapping SVD chunks.')
    if start is None:
        raise ValueError('No Fantom-X user patch bank found.')
    return start


@lru_cache(maxsize=1)
def layout():
    formats = Sounds().layout
    return tuple((formats[key]['fields'], size) for key, size in P_FORMAT)


def decode_patch(raw):
    if len(raw) != WIDTH:
        raise ValueError('Incomplete SVD patch.')
    blocks = []
    pos = 0
    for fields, size in layout():
        word = int.from_bytes(raw[pos:pos + size], 'big')
        pos += size
        block = bytearray()
        for off, width, bit, base, _, low, _ in fields:
            if -8 < width < 0:
                continue  # Next negative 8/16-bit field includes the preceding nibbles.
            bits = abs(width)
            value = word >> (8 * (size - off) - bit - bits) & ((1 << bits) - 1)
            if width < 0:
                block.extend((value >> shift) & 15 for shift in range(bits-4, -1, -4))
            else:
                block.append(value + (64-base if low < base < 64 else 0))
        blocks.append(block)
    return make_record(blocks)


def encode_patch(row):
    blocks = record_blocks(row, len(P_FORMAT))
    result = b''.join(packed(block, fields, size)
                      for block, (fields, size) in zip(blocks, layout(), strict=True))
    result = result.ljust(WIDTH, b'\0')
    if record_blocks(decode_patch(result), len(blocks)) != blocks:
        raise ValueError('Patch contains data that cannot be represented in SVD format.')
    return result


def load(data):
    start = patch_offset(data)
    bank = Bank()
    bank.rows[0] = [decode_patch(data[i:i+WIDTH])
                    for i in range(start, start + COUNT*WIDTH, WIDTH)]
    bank.svd_template = data
    return bank


# Fixed section sizes, including chunk headers, in the 256-slot user file.
SECTIONS = (
    (b'PRFa', 78096), (b'PATa', 170000), (b'RHYa', 349712),
    (b'SEQa', 22), (b'SMPa', 18), (b'SYSa', 368), (b'VLKa', 28),
    (b'SYNa', 33), (b'PNLa', 19), (b'ARPa', 69520), (b'CHDa', 1936),
    (b'PTNa', 139024), (b'PGPa', 2480), (b'VIPa', 208), (b'VIFa', 208),
    (b'MLSa', 99728),
)
# Extension after the nine FXL blocks, identical in all 1,024 reference slots.
EXTENSION = bytes.fromhex('0100ff2a3c99107a3938e000003232008000')


@lru_cache(maxsize=1)
def blank_svd():
    offset = 16 * (1 + len(SECTIONS))
    data = bytearray(offset + sum(size for _, size in SECTIONS))
    struct.pack_into('>H4s', data, 0, offset - 2, b'SVD1')
    for index, (tag, size) in enumerate(SECTIONS, 1):
        struct.pack_into('>4s4sII', data, 16*index, tag, b'FANS', offset, size)
        if tag == b'PATa':
            struct.pack_into('>4I', data, offset, COUNT, WIDTH, 16, 0)
            record = encode_patch(initial_bank().rows[0][0])
            record = record[:-len(EXTENSION)] + EXTENSION
            data[offset+16:offset+size] = record * COUNT
        offset += size
    return bytes(data)


def validate_count(count):
    if count > COUNT:
        raise ValueError(f'This library has {count:,} patches. An SVD can hold up to {COUNT}. '
                         'Copy 256 patches or fewer into a new library and save that library as SVD.')


def dump(bank, template=None):
    validate_count(len(bank.rows[0]))
    if template is None:
        template = bank.svd_template if bank.svd_template is not None else blank_svd()
    start = patch_offset(template)
    output = bytearray(template)
    # Fully reset unused records, including any extension data from old slots.
    blank = blank_svd()
    init_start = patch_offset(blank)
    init_record = blank[init_start:init_start+WIDTH]
    count = len(bank.rows[0])
    output[start+count*WIDTH:start+COUNT*WIDTH] = init_record * (COUNT-count)
    for slot, row in enumerate(bank.rows[0]):
        pos = start + slot*WIDTH
        original = template[pos:pos+WIDTH]
        previous = decode_patch(original)
        if row == previous:
            continue
        try:
            before, after = encode_patch(previous), encode_patch(row)
        except ValueError as exc:
            raise ValueError(f'Patch {slot + 1} — {exc}') from exc
        # Toggle only changed parameter bits. Keep padding and unmodelled bytes.
        output[pos:pos+WIDTH] = bytes(a ^ b ^ c for a,b,c in zip(original,before,after,strict=True))
    return bytes(output)
