"""Data-only MAT5 fixtures; callbacks are represented by inert string fields."""
from pathlib import Path
import os
import struct
import tempfile
import unittest
import zlib
from hashlib import sha256

from legacyfig import read_fig_series


def elem(t, b):
    return struct.pack("<II",t,len(b)) + b + b"\x00"*((-len(b))%8)


def mat(name, obj):
    if isinstance(obj, str):
        cls, shape, payload = 4, (1,len(obj)), elem(16,obj.encode("utf8"))
    elif isinstance(obj, list) and obj and isinstance(obj[0],dict):
        cls, shape = 2, (1,len(obj))
        keys = list(dict.fromkeys(k for row in obj for k in row))
        width = max(map(len,keys))+1
        payload = elem(5,struct.pack("<i",width))
        payload += elem(1,b"".join(k.encode().ljust(width,b"\x00") for k in keys))
        payload += b"".join(mat("",row.get(k,[])) for row in obj for k in keys)
    else:
        cls, shape, payload = 6, (1,len(obj)), elem(9,struct.pack("<"+"d"*len(obj),*obj))
    header = elem(6,struct.pack("<II",cls,0))+elem(5,struct.pack("<ii",*shape))+elem(1,name.encode())
    return elem(14,header+payload)


def filebytes(objects, compressed=True):
    hdr = b"MATLAB 5.0 MAT-file, test".ljust(116,b" ")+b"\0"*8+b"\0\x01IM"
    for name, obj in objects:
        data = mat(name,obj)
        if compressed:
            data = zlib.compress(data)
            hdr += struct.pack("<II",15,len(data)) + data
        else:
            hdr += data
    return hdr


def hg(axes):
    return [{"type":"figure","properties":[{"CreateFcn":"error('must not run')"}],"children":axes}]


def axis(children):
    return {"type":"axes","properties":[{"View":[0,90]}],"children":children}


def line(name,x,y,**more):
    return {"type":"line","properties":[dict(DisplayName=name,XData=x,YData=y,**more)],"children":[]}


class LegacyTests(unittest.TestCase):
    def run_file(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"example.fig"
            path.write_bytes(data)
            before = sha256(path.read_bytes()).digest()
            try:
                return read_fig_series(path)
            finally:
                self.assertEqual(before, sha256(path.read_bytes()).digest())

    def test_hg_struct_only_compressed_and_uncompressed(self):
        fig = hg([axis([line("A",[1,2],[8,9]),line("A",[3,4],[float("nan"),7])])])
        for compressed in (False,True):
            with self.subTest(compressed=compressed):
                out = self.run_file(filebytes([("hgS_070000",fig)],compressed))
                self.assertEqual(out,{"x":[1,2,3,4],"y":[8,9,None,7],"series":["A","A","A [2]","A [2]"]})

    def test_data_extension_only_and_duplicate_series(self):
        plain = [{"kind":"line","name":"A","x":[1,2],"y":[3,4]},
                 {"kind":"scatter","name":"","x":[5],"y":[6]}]
        out = self.run_file(filebytes([("hgM_080000",[]),("sciplot_series_v1",plain)]))
        self.assertEqual(out["series"],["A","A","Series 2"])

    def test_opaque_mcos_only_is_refused(self):
        with self.assertRaisesRegex(ValueError,"原生打开"):
            self.run_file(filebytes([("hgM_080000",[])]))

    def test_multiaxes_or_z_are_not_silently_dropped(self):
        a = axis([line("A",[1],[2])])
        with self.assertRaisesRegex(ValueError,"多个子图"):
            self.run_file(filebytes([("hgS_070000",hg([a,a]))]))
        with self.assertRaisesRegex(ValueError,"Z 数据"):
            self.run_file(filebytes([("hgS_070000",hg([axis([line("A",[1],[2],ZData=[3])])]))]))

    def test_invalid_input(self):
        with self.assertRaisesRegex(ValueError,"原生打开"):
            self.run_file(b"not a MATLAB figure")

    @unittest.skipUnless(os.environ.get("SCIPLOT_MATLAB_TEST")=="1","requires MATLAB integration opt-in")
    def test_native_matlab_line_export_is_safely_readable(self):
        from figbridge import export_fig
        spec={"kind":"line","x":"x","y":"y","group":"g","style":{"width":12,"height":8,"legend":True}}
        values={"x":[1,3,2,4],"y":[2,4,6,8],"g":["a","a","b","b"]}
        with tempfile.TemporaryDirectory(prefix="sciplot-native-check-") as directory:
            path=Path(directory)/"line.fig"
            export_fig(spec, values, path)
            before=sha256(path.read_bytes()).digest()
            self.assertEqual(read_fig_series(path),{"x":values["x"],"y":values["y"],"series":values["g"]})
            self.assertEqual(before,sha256(path.read_bytes()).digest())


if __name__ == "__main__":
    unittest.main()
