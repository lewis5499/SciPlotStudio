"""Extract numeric series from DATA-ONLY MAT v5 FIG structures.

No MATLAB, openfig, pickle, scipy class restoration, callback invocation, or
temporary file. Modern MATLAB MCOS objects are opaque: do not guess their layout.
"""
import io
import math
from pathlib import Path
import struct
import zlib

import numpy as np


_MAX_BYTES = 256 * 1024**2
_MAX_EXPANDED = 128 * 1024**2
_MAX_POINTS = 1_000_000
_NUMERIC = {1:"i1", 2:"u1", 3:"i2", 4:"u2", 5:"i4", 6:"u4", 7:"f4",
            9:"f8", 12:"i8", 13:"u8"}
_WANTED = {"type", "children", "properties", "tag", "xdata", "ydata", "zdata",
           "displayname", "view", "yaxisindex", "kind", "name", "x", "y"}
_OPAQUE = object()
_NATIVE = "此 FIG 没有可安全读取的普通二维数据结构。可信文件可使用 MATLAB 原生打开。"


class _Mat:
    def __init__(self, endian):
        self.endian = endian
        self.nodes = 0

    def tag(self, buf, offset):
        if offset + 8 > len(buf):
            raise ValueError("FIG 的 MAT 元素不完整。")
        flag = struct.unpack_from(self.endian + "I", buf, offset)[0]
        if flag > 0xffff:
            typ, n = struct.unpack_from(self.endian + "HH", buf, offset)
            if not 0 < n <= 4:
                raise ValueError("FIG 的短元素长度无效。")
            return typ, buf[offset+4:offset+4+n], offset+8
        n = struct.unpack_from(self.endian + "I", buf, offset+4)[0]
        start = offset+8
        if start+n > len(buf):
            raise ValueError("FIG 的 MAT 元素超出边界。")
        return flag, buf[start:start+n], start+((n+7)//8)*8

    def header(self, body):
        ft, flags, off = self.tag(body, 0)
        dt, dims, off = self.tag(body, off)
        nt, name, off = self.tag(body, off)
        if ft != 6 or len(flags) != 8 or dt != 5 or len(dims)%4 or len(dims)>128 or nt not in (1, 2):
            raise ValueError("FIG 的 MAT 矩阵头无效。")
        shape = np.frombuffer(dims, dtype=self.endian+"i4").tolist()
        if any(s < 0 for s in shape):
            raise ValueError("FIG 中含有负数组维度。")
        bits = struct.unpack_from(self.endian+"I", flags)[0]
        return bytes(name).decode("ascii", "replace"), bits, shape, off

    def decode(self, body, depth=0):
        self.nodes += 1
        if self.nodes > 100_000 or depth > 32:
            raise ValueError("FIG 数据结构超过安全读取深度或对象数。")
        _, flags, shape, off = self.header(body)
        cls, count = flags & 0xff, math.prod(shape)
        if cls == 2:  # plain MATLAB struct
            if not count:
                return []
            if count > 30_000:
                raise ValueError("FIG struct 数组过大。")
            t, length, off = self.tag(body, off)
            ft, fields, off = self.tag(body, off)
            if t != 5 or len(length) != 4 or ft != 1:
                raise ValueError("FIG 结构字段无效。")
            width = struct.unpack_from(self.endian+"i", length)[0]
            if not 0 < width <= 256 or len(fields)%width or len(fields)//width > 1000:
                raise ValueError("FIG 结构字段数量或宽度无效。")
            fieldnames = [bytes(fields[i:i+width]).split(b"\0", 1)[0].decode("ascii","replace").lower()
                          for i in range(0, len(fields), width)]
            if count * len(fieldnames) > 250_000:
                raise ValueError("FIG 结构字段总数超过读取上限。")
            result = []
            for _ in range(count):
                record = {}
                for field in fieldnames:
                    typ, data, off = self.tag(body, off)
                    if typ != 14:
                        raise ValueError("FIG 结构值不是 MAT 矩阵。")
                    if field in _WANTED:
                        record[field] = self.decode(data, depth+1)
                result.append(record)
            return result
        if cls == 4:  # char only, not MATLAB string objects
            if not count:
                return ""
            if count > 100_000:
                return _OPAQUE
            typ, data, _ = self.tag(body, off)
            encoding = {1:"latin1", 2:"latin1", 16:"utf-8", 3:"utf-16", 4:"utf-16",
                        17:"utf-16", 18:"utf-32"}.get(typ)
            if not encoding:
                return _OPAQUE
            if encoding in ("utf-16", "utf-32"):
                encoding += "-le" if self.endian == "<" else "-be"
            return bytes(data).decode(encoding, errors="replace").rstrip("\x00")
        if 6 <= cls <= 15 and not (flags & 0x800):  # real numeric vector only
            if not count:
                return np.empty(0)
            if sum(n > 1 for n in shape) > 1 or count > _MAX_POINTS:
                return _OPAQUE
            typ, data, _ = self.tag(body, off)
            dtype = _NUMERIC.get(typ)
            if not dtype or len(data) != count * np.dtype(dtype).itemsize:
                raise ValueError("FIG 数值数组大小无效。")
            return np.frombuffer(data, dtype=self.endian+dtype)
        return _OPAQUE


def _roots(fh):
    hdr = fh.read(128)
    if len(hdr) != 128 or hdr[126:128] not in (b"IM", b"MI") or not hdr.startswith(b"MATLAB 5.0 MAT-file"):
        raise ValueError(_NATIVE)
    endian = "<" if hdr[126:128] == b"IM" else ">"
    reader = _Mat(endian)
    fh.seek(0, io.SEEK_END)
    length, pos = fh.tell(), 128
    if length > _MAX_BYTES:
        raise ValueError("只读 FIG 提取限 256 MiB；请用 MATLAB 处理更大的可信文件。")
    scanned = expanded = 0
    found = {}
    while pos < length:
        fh.seek(pos)
        raw = fh.read(8)
        scanned += 1
        if scanned > 4096 or len(raw) != 8:
            raise ValueError("FIG 顶层对象异常。")
        kind, size = struct.unpack(endian+"II", raw)
        if pos+8+size > length or not size or kind not in (14,15):
            raise ValueError("FIG 顶层矩阵格式不支持。")
        prefix = fh.read(min(size, 64*1024))
        if kind == 15:  # inspect name first; do not inflate opaque MCOS data
            decomp = zlib.decompressobj()
            prefix = decomp.decompress(prefix, 512)
            if len(prefix) < 8 or struct.unpack_from(endian+"I",prefix)[0] != 14:
                raise ValueError("FIG 压缩块不是 MAT 矩阵。")
            prefix = prefix[8:]
        name, _, shape, _ = reader.header(memoryview(prefix))
        native = name.startswith("hgS_") and name[4:].isdigit()
        if math.prod(shape) and (native or name == "sciplot_series_v1"):
            fh.seek(pos+8)
            if kind == 15:
                inflate = zlib.decompressobj()
                compressed = fh.read(size)
                data = inflate.decompress(compressed, _MAX_EXPANDED - expanded + 1)
                if len(data) + expanded > _MAX_EXPANDED or not inflate.eof:
                    raise ValueError("FIG 图树解压后过大或不完整。")
                typ, data, _ = reader.tag(memoryview(data), 0)
                if typ != 14:
                    raise ValueError("FIG 压缩块异常。")
            else:
                if expanded+size > _MAX_EXPANDED:
                    raise ValueError("FIG 图树过大。")
                data = memoryview(fh.read(size))
            expanded += len(data)
            if name in found:
                raise ValueError("FIG 出现重复的图树。")
            found[name] = reader.decode(data)
        pos += 8 + (size if kind == 15 else (size+7)//8*8)
    return found


def _children(node):
    children = node.get("children", [])
    if isinstance(children, np.ndarray) and not children.size:
        return []
    if not isinstance(children, list):
        raise ValueError("FIG 含不支持的子对象。")
    return children


def _props(node):
    prop = node.get("properties", [])
    if not prop:
        return {}
    if not isinstance(prop, list) or len(prop) != 1:
        raise ValueError("FIG 属性不是普通数值结构。")
    return prop[0]


def _type(node):
    value = node.get("type")
    if not isinstance(value, str):
        raise ValueError(_NATIVE)
    return value.casefold()


def _series_from_hg(root):
    if not isinstance(root, list) or len(root) != 1 or _type(root[0]) != "figure":
        raise ValueError(_NATIVE)
    axes = []
    for child in _children(root[0]):
        typ = _type(child)
        if typ in ("legend","colorbar","text","uimenu","uitoolbar"):
            continue
        if typ != "axes":
            raise ValueError("FIG 含非普通坐标轴或布局，不自动合并。")
        tag = _props(child).get("tag","")
        if isinstance(tag, str) and tag.casefold() in ("legend","colorbar","scribeoverlay"):
            continue
        axes.append(child)
    if len(axes) != 1:
        raise ValueError("仅支持单个笛卡尔坐标轴的 FIG；不自动合并多个子图。")
    props = _props(axes[0])
    if "view" in props:
        v = props["view"]
        if not isinstance(v, np.ndarray) or len(v) != 2 or not np.allclose(v, [0,90]):
            raise ValueError("FIG 是三维视图，不会按二维数据处理。")
    out = []
    for node in _children(axes[0]):
        typ = _type(node)
        if typ == "text":
            continue
        if typ not in ("line", "lineseries", "graph2d.lineseries","scatter","specgraph.scattergroup"):
            raise ValueError(f"FIG 包含不支持的曲线以外对象 {typ}，没有合并提取。")
        props = _props(node)
        z = props.get("zdata", np.empty(0))
        if not isinstance(z, np.ndarray) or z.size:
            raise ValueError("FIG 含 Z 数据，不会丢弃该维度。")
        yi = props.get("yaxisindex", np.array([1]))
        if not isinstance(yi,np.ndarray) or yi.size != 1 or yi[0] != 1:
            raise ValueError("FIG 含第二 Y 轴，不会混合在一个数据列中。")
        out.append({"kind": "scatter" if "scatter" in typ else "line",
                    "name": props.get("displayname", ""),
                    "x":props.get("xdata"), "y":props.get("ydata")})
    return out


def read_fig_series(path):
    """Return plain {x,y,series} columns; no graphics objects are instantiated."""
    p = Path(path)
    if p.suffix.lower() != ".fig":
        raise ValueError("只接受 .fig 文件。")
    try:
        with p.open("rb") as stream:
            roots = _roots(stream)
    except (struct.error, zlib.error, OverflowError) as exc:
        raise ValueError("FIG 的 MAT 数据不完整或压缩格式无效。") from exc
    if "sciplot_series_v1" in roots:
        runs = roots["sciplot_series_v1"]
    else:
        if len(roots) != 1:
            raise ValueError(_NATIVE)
        runs = _series_from_hg(next(iter(roots.values())))
    if not isinstance(runs, list) or not runs:
        raise ValueError("FIG 没有可提取的二维 line/scatter 数据。")
    result = {"x":[], "y":[], "series":[]}
    used = set()
    for i, r in enumerate(runs):
        if not isinstance(r, dict) or r.get("kind") not in ("line", "scatter"):
            raise ValueError(_NATIVE)
        x, y = r.get("x"), r.get("y")
        if not isinstance(x,np.ndarray) or not isinstance(y,np.ndarray) or not len(x) or len(x)!=len(y):
            raise ValueError("FIG 曲线需要等长、非空的 X/Y 实数向量。")
        if len(result["x"]) + len(x) > _MAX_POINTS:
            raise ValueError("FIG 提取限 100 万个数据点，请用 MATLAB 导出较大的数据。")
        name = r.get("name")
        name = name if isinstance(name,str) and name.strip() else f"Series {i+1}"
        label, k = name, 1
        while label in used:
            k += 1
            label = f"{name} [{k}]"
        used.add(label)
        # JSON cannot represent NaN/Inf; null becomes a gap when re-plotted.
        for key, values in (("x",x),("y",y)):
            result[key].extend(n if np.isfinite(n) else None for n in values.tolist())
        result["series"].extend([label]*len(x))
    return result
