"""Native Fantom-X 1.01 editor documents."""
from bisect import bisect_right


class FaxLayout:
    def __init__(self, sections):
        offset = 256
        entries = []
        for address, size in sections:
            entries.append((address, size, offset))
            offset += size
        self.size = offset
        self.entries = sorted(entries)
        self.starts = [entry[0] for entry in self.entries]

    def validate(self, document):
        signature = b'KoaDataFile00001' + b'fa'.ljust(64) + b'Fantom-X1.01'.ljust(16)
        if not document.startswith(signature) or len(document) != self.size:
            raise ValueError('Expected a complete Fantom-X 1.01 Editor (.fax) document')

    def offset(self, address):
        index = bisect_right(self.starts, address) - 1
        if index >= 0:
            start, size, offset = self.entries[index]
            if address < start + size:
                return offset + address - start
        raise ValueError(f'Address {address:#x} is outside the Editor document')

    def read_memory(self, document, groups):
        self.validate(document)
        memory = {}
        for address, _, size in groups:
            offset = self.offset(address)
            memory.update(enumerate(document[offset:offset + size], address))
        return memory

    def dump(self, document, memory):
        self.validate(document)
        output = bytearray(document)
        for address, value in memory.items():
            output[self.offset(address)] = value
        return bytes(output)
