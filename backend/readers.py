"""Read-only tabular input. No files are created or normalized in place."""
import array
import csv
import io
import math
from pathlib import Path
import re
import sys


_SEPARATORS = {"comma": ",", "tab": "\t", "semicolon": ";", "space": None}
_DTYPES = {
    "float32": "f", "float64": "d", "int8": "b", "uint8": "B",
    "int16": "h", "uint16": "H", "int32": "i", "uint32": "I",
    "int64": "q", "uint64": "Q",
}
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_INTEGER = re.compile(r"^[+-]?\d+$")


def _names(values):
    out = [str(v).strip() for v in values]
    if not out or any(not v for v in out):
        raise ValueError("列名不能为空。")
    if len(set(out)) != len(out):
        raise ValueError("列名必须唯一，请检查表头或二进制列定义。")
    return out


def _cell(raw):
    value = raw.strip()
    if not value:
        return None
    if _NUMBER.fullmatch(value):
        if _INTEGER.fullmatch(value):
            # Preserve leading zeros for sample identifiers, e.g. 001.
            digits = value.lstrip("+-")
            if len(digits) > 1 and digits[0] == "0":
                return value
            return int(value)
        number = float(value)
        return number if math.isfinite(number) else None
    return value


def _text(stream, options):
    sep = options.get("delimiter", "auto")
    if sep == "auto":
        sample = stream.read(32768)
        stream.seek(0)
        nonempty = [r for r in sample.splitlines() if r.strip()]
        if not nonempty:
            raise ValueError("数据为空。")
        try:
            delimiter = csv.Sniffer().sniff("\n".join(nonempty[:25]), delimiters=",;\t").delimiter
        except csv.Error:
            # If a row is malformed, retain delimiter from first line so that
            # a column-count error is reported at the actual data row.
            candidates = [(nonempty[0].count(c), c) for c in [",", ";", "\t"]]
            count, delimiter = max(candidates)
            if not count:
                delimiter = None
    elif sep in _SEPARATORS:
        delimiter = _SEPARATORS[sep]
    else:
        raise ValueError("不支持的分隔符。")
    if delimiter is None:
        rows = ((i, r.strip().split()) for i, r in enumerate(stream, 1))
    else:
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        rows = ((reader.line_num, r) for r in reader)
    columns = None
    count = 0
    for rownum, row in rows:
        if not row or (len(row) == 1 and not row[0].strip()):
            continue
        if columns is None:
            if options.get("header", True):
                columns = {k: [] for k in _names(row)}
                continue
            columns = {f"col{i+1}": [] for i in range(len(row))}
        if len(row) != len(columns):
            raise ValueError(f"第 {rownum} 行有 {len(row)} 列，应为 {len(columns)} 列；请检查分隔符。")
        for values, raw in zip(columns.values(), row):
            values.append(_cell(raw))
        count += 1
    if not count:
        raise ValueError("没有可绘制的数据行。")
    return columns


def _binary(path, config):
    if not isinstance(config, dict) or not isinstance(config.get("names"), (list, tuple)):
        raise ValueError("二进制导入需要指定列名、类型、端序和排列方式。")
    names = _names(config["names"])
    dtype = config.get("dtype", "float64")
    if dtype not in _DTYPES:
        raise ValueError(f"不支持的二进制类型：{dtype}")
    endian = config.get("byteOrder", "little")
    layout = config.get("layout", "row")
    if endian not in {"little", "big"} or layout not in {"row", "column"}:
        raise ValueError("无效的端序或二进制排列方式。")
    raw_offset = config.get("offset", 0)
    if isinstance(raw_offset, bool) or not re.fullmatch(r"\d+", str(raw_offset)):
        raise ValueError("二进制起始偏移必须为非负整数字节。")
    offset = int(raw_offset)
    col_count = len(names)
    code = _DTYPES[dtype]
    itemsize = array.array(code).itemsize
    result = {k: [] for k in names}
    with path.open("rb") as f:
        size = f.seek(0, 2) - offset
        if size <= 0 or size % (itemsize * col_count):
            raise ValueError("偏移后的文件长度不是完整记录长度的整数倍，或没有数据。")
        f.seek(offset)
        nrow = size // (itemsize * col_count)
        def take(n):
            chunk = array.array(code)
            chunk.fromfile(f, n)
            if endian != sys.byteorder and itemsize > 1:
                chunk.byteswap()
            return chunk
        if layout == "row":
            step = max(1, 32768 // col_count)
            for start in range(0, nrow, step):
                block = take(min(step, nrow - start) * col_count)
                for i, k in enumerate(names):
                    result[k].extend(block[i::col_count])
        else:
            for k in names:
                for start in range(0, nrow, 32768):
                    result[k].extend(take(min(32768, nrow-start)))
    # Preserve missing locations as None for JSON and for rendering as gaps.
    if code in {"f", "d"}:
        for xs in result.values():
            for i, value in enumerate(xs):
                if not math.isfinite(value):
                    xs[i] = None
    return result


def _sample():
    # Each (x,y) occurs once. The optional signal column gives a smooth trace,
    # while z spans the full grid for 2D heatmaps and 3D surfaces.
    out = {k: [] for k in ("x", "y", "z", "y2", "group")}
    for j in range(8):
        for i in range(41):
            x, y = i / 4, j + 1
            z = math.sin(0.65*x + 0.4*y) + 0.12*y
            y2 = 12*math.cos(0.37*x+0.25*y) + y
            for name, val in zip(out, (x, y, z, y2, f"G{j+1:02}")):
                out[name].append(val)
    return out


def read_source(source, options=None):
    """Read columns from a file, pasted text, or deterministic bundled example."""
    options = options or {}
    if not isinstance(source, dict) or sum(k in source for k in ("sample", "path", "text")) != 1:
        raise ValueError("请选择一个输入源。")
    if source.get("sample") is True:
        return _sample()
    if "text" in source:
        data = source["text"]
        if not isinstance(data, str):
            raise ValueError("粘贴的数据必须是文本。")
        return _text(io.StringIO(data.lstrip("\ufeff"), newline=""), options)
    path_value = source.get("path")
    if not isinstance(path_value, str) or not path_value:
        raise ValueError("缺少数据文件路径。")
    path = Path(path_value)
    if options.get("binary") and path.suffix.lower() not in {".csv", ".tsv", ".txt", ".dat-text"}:
        return _binary(path, options["binary"])
    if path.suffix.lower() in {".bin", ".raw"}:
        raise ValueError("导入二进制文件前请填写列名和二进制布局。")
    encoding = options.get("encoding", "utf-8-sig")
    if encoding not in {"utf-8", "utf-8-sig", "gb18030"}:
        raise ValueError("不支持的文本编码；请选择 UTF-8 或 GB18030。")
    with path.open("r", encoding="utf-8-sig" if encoding == "utf-8" else encoding, newline="") as stream:
        return _text(stream, options)
