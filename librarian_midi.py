"""User-bank addresses decoded from the Fantom-X Librarian address and size tables."""
from fxl import BLOCK_COUNTS,SLOT_COUNTS,record_blocks
from protocol import packet

# Linear base-128 addresses. A single MIDI address digit has 128 possible values.
BANKS=((0x6000000,0x4000),(0x4000000,0x4000),(0x8000000,0x40000),
       (0xa200000,0x4000),(0xb200000,0x4000),(0xa000000,0x100),(0xb000000,0x80))

def user_sections(kind,slot,model,template):
    if not 0<=slot<SLOT_COUNTS[kind]:
        raise ValueError('Outside the instrument user bank')
    base,stride=BANKS[kind]
    start=base+stride*slot
    widths=[len(block) for block in record_blocks(template,BLOCK_COUNTS[kind])]
    if kind<3:
        target=('Patch keyboard','Performance','Rhythm keyboard')[kind]+'/'
        addresses=[v[0] for k,v in model['groups'].items() if k.startswith(target)]
        offsets=[address-addresses[0] for address in addresses]
    elif kind in (3,4):
        offsets=[0]+[0x800+128*i for i in range(16)]
    else:
        offsets=[0]
    return [(start+offset,None,width) for offset,width in zip(offsets,widths,strict=True)]

# The XR omits the 16 keyboard zones between part 16 and the controller.
# FXL files still contain those blocks, so keep file and transport layouts separate.
def transfer_indices(kind, xr):
    return [i for i in range(BLOCK_COUNTS[kind]) if not (xr and kind == 1 and 38 <= i < 54)]

def received_record(kind, indices, received, original):
    from fxl import make_record, memo_fields
    blocks = record_blocks(original, BLOCK_COUNTS[kind])
    for index, data in zip(indices, received, strict=True):
        if len(data) != len(blocks[index]):
            raise ValueError('Unexpected MIDI block length')
        blocks[index] = data
    memo_start, _, _ = memo_fields(original, kind)
    return make_record(blocks)[:-4] + original[memo_start:]

def record_messages(record,sections,device,indices=None):
    blocks=record_blocks(record,len(sections))
    if indices is None:
        indices = range(len(sections))
    for index in indices:
        block = blocks[index]
        address,_,width = sections[index]
        if len(block)!=width:
            raise ValueError('FXL parameter block length differs from the instrument map')
        # Keep each mapped section intact. A 128-byte cut splits MFX
        # parameter 28 (offsets 125..128) across two DT1 messages.
        if width > 256:
            raise ValueError('Oversized section needs parameter-aligned segmentation')
        yield packet(device,address,block)

def import_user_messages(messages,bank,model,templates):
    """Assemble complete captured records before modifying any user slots."""
    from bisect import bisect_right
    from fxl import make_record,memo_fields
    from protocol import number,split_dump
    ordered=sorted((base,kind,stride) for kind,(base,stride) in enumerate(BANKS))
    starts=[entry[0] for entry in ordered]
    fragments={}
    for msg in messages:
        split_dump(msg)
        address=number(msg[6:10])
        i=bisect_right(starts,address)-1
        if i<0:continue
        base,kind,stride=ordered[i]
        slot=(address-base)//stride
        if slot>=SLOT_COUNTS[kind]:continue
        payload=msg[10:-2]
        if (address-base)%stride+len(payload)>stride:
            raise ValueError('MIDI message extends outside its user slot')
        memory=fragments.setdefault((kind,slot),{})
        memory.update((address+i,b) for i,b in enumerate(payload))
    replacements={}
    for (kind,slot),memory in fragments.items():
        plan=user_sections(kind,slot,model,templates.rows[kind][0])
        try:
            blocks=[bytes(memory[a+i] for i in range(size)) for a,_,size in plan]
        except KeyError as exc:
            raise ValueError(f'Incomplete user slot {slot+1}') from exc
        old=bank.rows[kind][slot]
        pos,_,_=memo_fields(old,kind)
        replacements[kind,slot]=make_record(blocks)[:-4]+old[pos:]
    if not replacements:raise ValueError('No Fantom-X user-bank records found in this file')
    for (kind,slot),record in replacements.items():bank.rows[kind][slot]=record
    return len(replacements)

TEMP_BASES=(0x3e00000,0x2000000,0x3e40000,0x3c44000,0x3c00000,0x3c48000,0x3c4c000)

def temporary_sections(kind,model,template):
    delta=TEMP_BASES[kind]-BANKS[kind][0]
    return [(address+delta,name,size) for address,name,size in user_sections(kind,0,model,template)]
