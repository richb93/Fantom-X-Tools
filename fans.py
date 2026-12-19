"""Edit the 256 PATa slots in a complete FANS.SVD, retaining the container."""
import struct
from functools import lru_cache

from fxl import Bank, make_record, record_blocks, SLOT_COUNTS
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


def dump(bank, template):
    if len(bank.rows[0]) != COUNT:
        raise ValueError('FANS.SVD needs exactly 256 patches. Use Replace to fill slots or save as FXL.')
    start = patch_offset(template)
    output = bytearray(template)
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
