"""Roland S-7xx CD image reader. Offsets refer to cooked image bytes."""
from pathlib import Path
import re
import struct

CLUSTER = 9216
DATA = 0x2B5800
RATES = (48000, 44100, 24000, 22000, 30000, 15000, 32000, 16000)


class Disc:
    def __init__(self, path):
        self.path = Path(path)
        with self.path.open('rb') as f:
            header = f.read(2352)
        self.raw = header[20:30] == b'S770 MR25A' and header[15] == 1
        header = header[16:] if self.raw else header
        if header[4:14] != b'S770 MR25A' or len(header) < 512:
            raise ValueError('Expected a cooked S-7xx image or a MODE1/2352 BIN.')
        size = self.path.stat().st_size
        self.size = size // 2352 * 2048 if self.raw else size
        self.count = struct.unpack_from('<H', header, 0x11c)[0]
        if self.count > 8192 or self.size < DATA:
            raise ValueError('Invalid or truncated S-7xx image')
        self.samples = []
        with self.path.open('rb') as f:
            directory = self.read(f, 0xcd800, 32 * 8192)
            params = self.read(f, 0x255800, 48 * 8192)
            self.fat = struct.unpack('<65536H', self.read(f, 0x80800, 131072))
        for idx in range(8192):
            entry = directory[idx * 32:(idx + 1) * 32]
            if entry[16] == 0x44:
                name = entry[:16].replace(b'\x7f', b'-').decode('ascii', 'replace').rstrip(' \0')
                cluster, count = struct.unpack_from('<HH', entry, 28)
                self.samples.append((idx, name, cluster, count, params[idx*48:(idx+1)*48]))
        if len(self.samples) != self.count:
            raise ValueError('Sample directory and header counts disagree')

    def read(self, f, offset, size):
        if offset < 0 or offset + size > self.size:
            raise ValueError('Region outside the disc image')
        result = bytearray()
        while size:
            sector, pos = divmod(offset, 2048)
            step = min(size, 2048-pos) if self.raw else size
            f.seek(sector*2352+16+pos if self.raw else offset)
            block = f.read(step)
            if len(block) != step:
                raise ValueError('Truncated disc image')
            result.extend(block)
            offset += step
            size -= step
        return bytes(result)

    def export(self, sample, folder):
        idx, name, cluster, count, param = sample
        rate = RATES[param[44]] if param[44] < 8 else 48000
        start, sustain, end, release, release_end = (x >> 8 for x in struct.unpack_from('<5I', param, 16))
        limit = min(max(end, release, release_end)+1, count*CLUSTER//2)
        if start >= limit or param[45] > 127:
            raise ValueError(f'Invalid playback range or key in {name}')
        seen = set()
        pcm = bytearray()
        with self.path.open('rb') as f:
            for _ in range(count):
                if cluster in seen or not 2 <= cluster < 0xfff6:
                    raise ValueError(f'Invalid allocation chain in {name}')
                seen.add(cluster)
                pcm.extend(self.read(f, DATA+(cluster-2)*CLUSTER, CLUSTER))
                cluster = self.fat[cluster]
        if cluster < 0xfff6:
            raise ValueError(f'Unterminated allocation chain in {name}')
        audio = pcm[2*start:2*limit]
        mode = param[36]
        loop = b''
        if mode in (0, 1, 3, 4) and start <= sustain < end < limit:
            loop = struct.pack('<6I', 0, int(mode == 4), sustain-start, end-start, 0, 0)
        sampler = struct.pack('<9I', 0, 0, round(1e9/rate), param[45], 0, 0, 0, bool(loop), 0)+loop
        def chunk(tag, data):
            return tag + struct.pack('<I', len(data)) + data + bytes(len(data)%2)
        common=bytearray(184)
        common[:16]=name.encode('ascii','replace')[:16].ljust(16,b' ')
        loop_end=min(max(end-start,0),limit-start-1)
        loop_start=min(max(sustain-start,0),loop_end)
        struct.pack_into('<3I',common,16,0,loop_start,loop_end)
        common[173]=param[20]
        common[175]={2:1,5:3,6:2}.get(mode,0)
        common[176]=param[38]
        common[177]=param[45]
        struct.pack_into('<BBH',common,180,4,2,12000)
        effects=bytearray(416)
        effects[2]=127
        roland=chunk(b'RLND',b'roif'+chunk(b'xvmc',common)+chunk(b'xvfs',effects))
        body = (b'WAVE'  + chunk(b'fmt ', struct.pack('<HHIIHH', 1, 1, rate, rate*2, 2, 16))
                + roland + chunk(b'smpl', sampler) + chunk(b'data', audio))
        safe = re.sub(r'[^a-zA-Z0-9._ -]', '_', name).strip(' .') or 'Sample'
        target = folder / f'{idx+1:04d}-{safe}.wav'
        with target.open('xb') as f:
            f.write(chunk(b'RIFF', body))
        return target

    def patches(self):
        with self.path.open('rb') as f:
            entries=self.read(f,1324*512,1024*32)
        return [(i,entries[i*32:i*32+16].decode('ascii','replace').strip(' \0'))
                for i in range(1024) if entries[i*32+16]==0x42]

    def convert(self, selected, folder, as_kit=False):
        from svd import Sounds
        sounds=Sounds()
        sample_by_id={s[0]:s for s in self.samples}
        numbers={}
        folder.mkdir()
        with self.path.open('rb') as f:
            partials=self.read(f,0x1d5800,4096*128)
            for idx,name in selected:
                patch=self.read(f,0x155800+512*idx,512)
                keys=struct.unpack_from('<88H',patch,256)
                layers=[[0]*128 for _ in range(4)]
                for note in range(128):
                    part=keys[min(max(note-21,0),87)]
                    if part==65535:
                        continue
                    if part>=4096:
                        raise ValueError('Invalid partial number')
                    for i in range(4):
                        sample_id=struct.unpack_from('<H',partials,part*128+16*(i+1))[0]
                        if sample_id==65535:
                            continue
                        if sample_id not in sample_by_id:
                            raise ValueError(f'{name}: missing sample {sample_id}')
                        if sample_id not in numbers:
                            numbers[sample_id]=len(numbers)+1
                            output=self.export(sample_by_id[sample_id],folder)
                            output.rename(folder/f'SMPL{numbers[sample_id]:04d}.DAT')
                        layers[i][note]=numbers[sample_id]
                if not any(any(layer) for layer in layers):
                    raise ValueError(f'{name} has no mapped samples')
                title=name.encode('ascii','replace')[:12].ljust(12,b' ')
                if as_kit:
                    sounds.add_kit(title,layers)
                else:
                    sounds.add_patch(title,layers)
        (folder/'IMPORT.SVD').write_bytes(sounds.dump())
