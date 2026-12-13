def digits(value, width, bits=7):
    if not 0 <= value < 1 << (bits*width):
        raise ValueError('Value outside MIDI field')
    return bytes((value >> (i*bits)) & ((1<<bits)-1) for i in reversed(range(width)))

def number(data, bits=7):
    n = 0
    for digit in data:
        if digit >= 1 << bits:
            raise ValueError('Invalid MIDI field')
        n = (n<<bits) + digit
    return n

def packet(device, address, payload, request=False):
    if not 17 <= device <= 32 or not payload or max(payload)>127:
        raise ValueError('Invalid device ID or MIDI data')
    body = digits(address,4)+payload
    return bytes((240,65,device-1,0,107,17 if request else 18))+body+bytes((-sum(body)%128,247))

def split_dump(data):
    parts = data.split(b'\xf7')
    if parts.pop() or not parts:
        raise ValueError('Incomplete Fantom-X SysEx dump')
    for p in parts:
        if (len(p)<12 or p[:2]!=b'\xf0\x41' or p[3:6]!=b'\x00\x6b\x12'
                or max(p[1:])>127 or sum(p[6:])%128):
            raise ValueError('Invalid Fantom-X DT1 message or checksum')
    return [p+b'\xf7' for p in parts]

def encode(field, text):
    _, width, bits, lo, hi = field
    if not bits:
        raw = text.encode('ascii')
        if len(raw)>width or any(x<32 or x>126 for x in raw):
            raise ValueError(f'Enter up to {width} printable ASCII characters')
        return raw.ljust(width,b' ')
    value = int(text)
    if not lo<=value<=hi:
        raise ValueError(f'Enter a value between {lo} and {hi}')
    return digits(value,width,bits)

def memory_packets(memory,device):
    packets=[]
    start=None
    payload=bytearray()
    for address in sorted(memory):
        if start is None or address!=start+len(payload) or len(payload)==128:
            if payload:
                packets.append(packet(device,start,payload))
            start=address
            payload=bytearray()
        payload.append(memory[address])
    if payload:
        packets.append(packet(device,start,payload))
    return packets

def import_smf(path):
    import mido
    midi=mido.MidiFile(path)
    return split_dump(b''.join(bytes(event.bytes()) for event in mido.merge_tracks(midi.tracks)
                              if event.type=='sysex'))

def export_smf(messages):
    import io
    import mido
    output=mido.MidiFile(type=0,ticks_per_beat=480)
    track=output.add_track()
    previous=0
    for data in messages:
        split_dump(data)
        event=mido.Message.from_bytes(data)
        event.time=previous
        track.append(event)
        previous=round(960*(0.025+len(data)/3125))
    if not previous:
        raise ValueError('Read the buffer or open a dump before exporting it.')
    stream=io.BytesIO()
    output.save(file=stream)
    return stream.getvalue()
