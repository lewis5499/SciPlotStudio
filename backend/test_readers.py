import hashlib
import math
from pathlib import Path
import struct
import tempfile
import unittest

from readers import read_source


class ReaderTests(unittest.TestCase):
    def test_csv_quoting_identifiers_and_gaps(self):
        cols = read_source({"text": '\ufeffid,组别,x,z\r\n001,"A,B",1.2e3,\r\n2,"A,B",-3,0\r\n'})
        self.assertEqual(cols, {"id": ["001", 2], "组别": ["A,B","A,B"], "x": [1200.,-3], "z":[None,0]})

    def test_gb18030_multiline_and_no_writes(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"中文.csv"
            f.write_bytes('日期;说明\r\n2026-01-01;"中文\r\n双行"'.encode("gb18030"))
            before = hashlib.sha256(f.read_bytes()).digest()
            c = read_source({"path": str(f)}, {"encoding":"gb18030","delimiter":"semicolon"})
            self.assertEqual(c["说明"],["中文\r\n双行"])
            self.assertEqual(before, hashlib.sha256(f.read_bytes()).digest())

    def test_headerless_space_and_tab(self):
        for inp in ("2 3\n4 5", "2\t3\n4\t5"):
            self.assertEqual(read_source({"text": inp}, {"header":False}), {"col1":[2,4],"col2":[3,5]})

    def test_bad_text(self):
        for inp in ("a,a\n1,2", "a,b\n1\n", "a,b\n", "a,b\n1,2,3", "a,\n1,2"):
            with self.subTest(inp=inp), self.assertRaises(ValueError):
                read_source({"text":inp})

    def test_binary_endian_layout_offset_and_source_hash(self):
        for endian, prefix in (("little","<"),("big",">")):
            for layout, raw in (("row",(1,10,2,float('nan'))),("column",(1,2,10,float('nan')))):
                with self.subTest(endian=endian,layout=layout), tempfile.TemporaryDirectory() as d:
                    f = Path(d)/"signal.bin"
                    content = b"header" + struct.pack(prefix+"ffff",*raw)
                    f.write_bytes(content)
                    opts = {"binary":{"dtype":"float32","byteOrder":endian,"layout":layout,"names":["x","y"],"offset":6}}
                    self.assertEqual(read_source({"path":str(f)},opts),{"x":[1,2],"y":[10,None]})
                    self.assertEqual(f.read_bytes(),content)
                    f.write_bytes(content+b"\0")
                    with self.assertRaises(ValueError):
                        read_source({"path":str(f)},opts)

    def test_sample_regular_grid(self):
        cols = read_source({"sample":True})
        self.assertEqual(len(set(zip(cols["x"],cols["y"]))),len(set(cols["x"]))*len(set(cols["y"])))
        self.assertGreater(max(cols["z"])-min(cols["z"]),1)


if __name__ == "__main__":
    unittest.main()
