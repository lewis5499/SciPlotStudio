"""Single-session plotting worker: paths enter only from the trusted main process."""
import sys, os, json, base64, tempfile
from pathlib import Path
# The stdio protocol is configured in main(), not when imported for tests.
os.environ["MPLBACKEND"] = "Agg"
from readers import read_source
from renderer import render
from tabledata import apply_edits, load_snapshot, save_snapshot, summary, table_page, validate_table, without_columns

columns = None

def dispatch(r):
    global columns
    op = r["op"]
    if op == "clear":
        columns = None
        return True
    if op in ("load", "loadTableSnapshot"):
        opts = r.get("options") or {}
        imported = None
        if op == "loadTableSnapshot":
            data = load_snapshot(r["path"])
        elif opts.get("nativeFig") is True:
            if r.get("trustedFig") is not True:
                raise ValueError("需要先确认此原生 FIG 可信。")
            from nativefig_import import read_native_figure
            from imported_scene import scene_table
            data, imported = scene_table(read_native_figure(r["source"]["path"]))
        elif opts.get("legacyFig") is True:
            from legacyfig import read_fig_series
            p = Path(r["source"]["path"])
            if p.suffix.lower() != ".fig":
                raise ValueError("仅支持 FIG 文件。")
            data = read_fig_series(str(p))
        else:
            data = read_source(r["source"], opts)
        validate_table(data)
        data = without_columns(data, r.get("removedColumns", []))
        apply_edits(data, r.get("edits", []))
        columns = data
        info = summary(columns)
        if imported is not None:
            info["importedSpec"] = imported
        return info
    if columns is None:
        raise ValueError("请先导入数据。")
    if op == "tablePage":
        return table_page(columns, r.get("offset"), r.get("limit"))
    if op == "editCells":
        apply_edits(columns, r.get("edits"))
        return summary(columns)
    if op == "removeColumns":
        columns = without_columns(columns, r.get("columns"))
        return summary(columns)
    if op == "saveTableSnapshot":
        save_snapshot(columns, r["path"])
        return True
    if op == "preview":
        with tempfile.TemporaryDirectory(prefix="sciplot-preview-") as tmp:
            file = Path(tmp) / "preview.png"
            meta = render(r["spec"], columns, str(file), "png", preview=True)
            url = "data:image/png;base64," + base64.b64encode(file.read_bytes()).decode("ascii")
            if r.get("includeLegend") is True:
                return {"url":url,"legendNames":meta.get("legendNames",[])}
            return url
    if op == "export":
        if r["fmt"] == "fig":
            from figbridge import export_fig
            export_fig(r["spec"], columns, r["output"])
        elif r["fmt"] in ("svg","pdf","png","tiff"):
            render(r["spec"], columns, r["output"], r["fmt"])
        else:
            raise ValueError("不支持的导出格式。")
        return True
    raise ValueError("未知请求。")

def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        req = {}
        try:
            req = json.loads(line)
            result = {"id":req["id"], "ok":True, "value":dispatch(req)}
        except Exception as exc:
            result = {"id":req.get("id"),"ok":False,"error":str(exc) or type(exc).__name__}
        print(json.dumps(result, ensure_ascii=True, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
