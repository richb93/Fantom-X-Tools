"""Compile the model and physical MIDI parameter definitions from Roland's XML."""
import gzip
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

def address(value):
    result = 0
    for byte in bytes.fromhex(value):
        result = result * 128 + byte
    return result

def compile_map(source):
    root = ET.fromstring(source.read_text('cp932'))
    types = {s.findtext('type'): s for s in root.findall('structType')}
    groups, blocks, defaults = {}, {}, {}
    def visit(kind, path, base):
        node = types[kind]
        fields = {}
        for v in node.findall('value'):
            t, name, offset = (v.findtext(k) for k in ('type','name','address'))
            if not offset or not name or ('reserve' in name.lower() and not name.startswith('voiceReserve[')):
                continue
            match = re.fullmatch(r'int(\d)x([47])', t or '')
            if t == 'string':
                width, bits = address(v.findtext('size')), 0
                lo, hi = 0, 0
            elif match:
                width,bits = map(int,match.groups())
                lo,hi = map(int,v.findtext('range', f'0,{2**(width*bits)-1}').split(','))
            else:
                continue
            fields[name] = [address(offset),width,bits,lo,hi]
            default=v.findtext('default')
            if default is not None:
                if not bits:
                    defaults.setdefault(kind,{})[name]=default.rstrip()
                elif re.fullmatch(r'-?\d+',default.strip()):
                    defaults.setdefault(kind,{})[name]=int(default)
        if fields:
            blocks[kind] = fields
            groups[path] = [base,kind,address(node.findtext('size'))]
        for child in node.findall('struct'):
            sub = child.findtext('type')
            offsets = child.findall('address')
            for i,off in enumerate(offsets):
                label = child.findtext('name') + (f' {i+1}' if len(offsets)>1 else '')
                visit(sub, path+'/'+label, base+address(off.text))
    for child in types['Model'].findall('struct'):
        kind = child.findtext('type')
        if kind not in ('Patch','Rhythm','Performance','Setup','SetupAnnex','System'):
            continue
        for i, off in enumerate(child.findall('address')):
            name = child.findtext('name')
            if '[' in name:
                label = kind + (' keyboard' if '[16]' in name else ' pads')
            else:
                label = kind + (f' part {i+1:02d}' if kind in ('Patch','Rhythm') else '')
            visit(kind,label,address(off.text))
    # The Editor serializes leaf buffers in declaration order without MIDI address gaps.
    fax_sections = []
    def add_sections(node, base):
        definition = types[node.findtext('type')]
        children = definition.findall('struct')
        if children:
            for child in children:
                for offset in child.findall('address'):
                    add_sections(child, base + address(offset.text))
        else:
            size = node.findtext('size') or definition.findtext('size')
            fax_sections.append((base, address(size)))
    add_sections(root.find('struct'), 0)
    view_fields = {}
    def add_view(kind, path):
        definition = types[kind]
        for field in definition.findall('value'):
            name = field.findtext('name')
            if field.findtext('type') == 'string':
                view_fields[path+'.'+name] = [0, 0, field.findtext('default', '')]
                continue
            limits = field.findtext('range', '0,127').split(',')
            lo, hi = map(int, limits)
            view_fields[path+'.'+name] = [lo, hi, int(field.findtext('default', str(lo)))]
        for child in definition.findall('struct'):
            sub = child.findtext('type')
            name = child.findtext('name') or types[sub].findtext('name')
            count = max(1, len(child.findall('address')))
            for i in range(count):
                suffix = f'[{i}]' if count > 1 else ''
                add_view(sub, path+'.'+name+suffix)
    add_view('ViewState','vs')
    return {'groups':groups,'blocks':blocks,'defaults':defaults,'fax_sections':fax_sections,'view_fields':view_fields}

if __name__ == '__main__':
    data = compile_map(Path(sys.argv[1]))
    Path(__file__).with_name('model.json.gz').write_bytes(gzip.compress(json.dumps(data).encode(),mtime=0))
