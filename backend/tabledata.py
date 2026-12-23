"""Current worksheet operations. Raw input paths are never opened for writing."""
import gzip
import io
import json
import math
from pathlib import Path

from readers import _cell, _NUMBER

_CHUNK = 2048
_JS_SAFE_INTEGER = 2**53 - 1


def validate_table(columns):
    if not isinstance(columns, dict) or not columns:
        raise ValueError("数据没有列。")
    n = len(next(iter(columns.values())))
    if not n or any(len(v) != n for v in columns.values()):
        raise ValueError("数据为空或各列长度不等。")
    return n


def _display_cell(v):
    if isinstance(v, int) and abs(v) > _JS_SAFE_INTEGER:
        # Never route uint64 IDs through JavaScript's lossy Number.
        return str(v)
    return v


def table_page(data, offset, limit):
    count = len(next(iter(data.values())))
    if type(offset) is not int or not 0 <= offset <= count:
        raise ValueError("数据起始行超出范围。")
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("单次读取的行数应为 1 到 500 之间的整数。")
    keys = list(data)
    rows = [[_display_cell(col[i]) for col in data.values()]
            for i in range(offset, min(offset + limit, count))]
    return {"columns":keys, "offset":offset, "rows":rows, "count":count}


def summary(data):
    page = table_page(data, 0, 30)
    del page["offset"]
    return page


def _edited_value(s):
    if not s.strip():
        return None
    # Interpret the final input like an import, irrespective of earlier edits.
    # IDs with leading zeros and category text retain their exact spelling.
    parsed = _cell(s)
    if parsed is None and _NUMBER.fullmatch(s.strip()):
        raise ValueError("输入的数值超出浮点表示范围。")
    return s if isinstance(parsed, str) else parsed


def apply_edits(data, edits):
    if not isinstance(edits, list):
        raise ValueError("单元格修改应为列表。")
    n = len(next(iter(data.values())))
    updates = {}
    for cell in edits:
        if not isinstance(cell, dict):
            raise ValueError("单元格修改格式无效。")
        r, c, raw = (cell.get(k) for k in ("row", "column", "value"))
        if type(r) is not int or not 0 <= r < n or not isinstance(c, str) or c not in data:
            raise ValueError("要修改的行或字段不存在。")
        if not isinstance(raw, str):
            raise ValueError("单元格输入应为文本。")
        updates[c,r] = _edited_value(raw)
    # Validate the whole batch before mutating the working columns.
    for (c, r), value in updates.items():
        data[c][r] = value


def without_columns(data, names):
    if not isinstance(names, list) or any(not isinstance(c, str) or c not in data for c in names):
        raise ValueError("要移除的字段不存在。")
    removed = set(names)
    if len(names) != len(removed):
        raise ValueError("要移除的字段重复。")
    if len(removed) == len(data):
        raise ValueError("移除全部字段请使用清空工作表。")
    return {c:v for c,v in data.items() if c not in removed}


def save_snapshot(data, path):
    """Exclusive-create a new caller-selected internal backup. Never replace a file."""
    n = validate_table(data)
    path = Path(path)
    raw = path.open("xb")
    try:
        with raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=3) as packed:
            with io.TextIOWrapper(packed, encoding="utf-8", newline="\n") as out:
                def line(v):
                    out.write(json.dumps(v,ensure_ascii=True,allow_nan=False,separators=(",",":")))
                    out.write("\n")
                line({"format":"sciplot-worksheet","version":1,"columns":list(data),"count":n})
                for col in data.values():
                    for i in range(0, n, _CHUNK):
                        line(col[i:i+_CHUNK])
    except BaseException:
        path.unlink(missing_ok=True)  # we hold the exclusive creation of this path
        raise


def load_snapshot(path):
    def fail():
        raise ValueError("工作表备份格式无效或内容不完整。")
    with gzip.open(path, "rt", encoding="utf-8") as inp:
        head = json.loads(inp.readline())
        if not isinstance(head,dict) or head.get("format") != "sciplot-worksheet" or head.get("version") != 1:
            fail()
        keys, n = head.get("columns"), head.get("count")
        if (type(n) is not int or n < 1 or not isinstance(keys,list) or not keys or
            any(not isinstance(c,str) or not c for c in keys) or len(keys) != len(set(keys))):
            fail()
        result = {}
        for c in keys:
            col = []
            while len(col) < n:
                block = json.loads(inp.readline())
                if not isinstance(block,list) or not 1 <= len(block) <= min(n-len(col),_CHUNK):
                    fail()
                if any(v is not None and type(v) not in (int,float,str) or
                       type(v) is float and not math.isfinite(v) for v in block):
                    fail()
                col.extend(block)
            result[c] = col
        if inp.read(1):
            fail()
    return result
