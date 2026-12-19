"""Exercise SVD patch editing without requiring a connected instrument."""
import unittest
import fans
from fxl import Bank, initial_bank, record_blocks, make_record
from svd import write_container


class FansTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = initial_bank().rows[0][0]
        record = bytearray(fans.encode_patch(cls.row))
        record[55] |= 7
        record[-18:] = bytes(range(18))
        cls.raw = write_container([(b'MLSa',[bytes(779)]),
                                   (b'PATa',[record]*256),
                                   (b'RHYa',[bytes(10928)])]) + b'private data'

    def test_preserve(self):
        bank = fans.load(self.raw)
        self.assertEqual(bank.rows[0], [self.row]*256)
        self.assertEqual(fans.dump(bank,self.raw), self.raw)
        self.assertEqual(Bank.load(bank.dump()).rows,bank.rows)
        for slot in (0,120,255):
            blocks = record_blocks(self.row,9)
            blocks[0] = b'CUSTOM PATCH' + blocks[0][12:]
            bank.rows[0][slot] = make_record(blocks)
        data = fans.dump(bank,self.raw)
        self.assertEqual(fans.load(data).rows,bank.rows)
        offset = fans.patch_offset(data)
        for i,(a,b) in enumerate(zip(self.raw,data,strict=True)):
            if a!=b:
                slot, pos = divmod(i-offset,664)
                self.assertIn(slot,(0,120,255))
                self.assertLess(pos,11)

    def test_new_and_partial(self):
        blocks = record_blocks(self.row,9)
        blocks[0] = b'CUSTOM PATCH' + blocks[0][12:]
        custom = make_record(blocks)
        for count in (0,1,255,256):
            bank = Bank()
            bank.rows[0] = [custom]*count
            for template in (None,self.raw):
                data = fans.dump(bank,template)
                if template is None:
                    self.assertEqual(len(data),911672)
                else:
                    start = fans.patch_offset(data)
                    end = start + 256*664
                    self.assertEqual(data[:start]+data[end:], self.raw[:start]+self.raw[end:])
                self.assertEqual(fans.load(data).rows[0],[custom]*count+[self.row]*(256-count))
                self.assertEqual(len(bank.rows[0]),count)

    def test_invalid(self):
        for data in (b'',self.raw[:500],self.raw.replace(b'PATa',b'XXXX'),
                     self.raw.replace(b'FANS',b'FAKE'),self.raw.replace(b'RHYa',b'PATa')):
            with self.assertRaises(ValueError):fans.load(data)
        bank = fans.load(self.raw)
        for count in (257,1024):
            bank.rows[0] = [self.row]*count
            with self.assertRaises(ValueError):fans.dump(bank,self.raw)

if __name__ == '__main__':
    unittest.main()
