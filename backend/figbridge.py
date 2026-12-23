"""Convert native scene geometry into editable MATLAB graphics, never screenshots."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import matplotlib as mpl
from matplotlib.colors import to_hex
import numpy as np

import renderer


class _Arrays:
    def __init__(self, file):
        self.file = file

    def put(self, values):
        arr = np.asarray(np.ma.filled(np.ma.asarray(values, dtype=float), np.nan), dtype="<f8")
        if arr.ndim == 1:
            arr = arr[:, None]
        desc = {"offset": self.file.tell(), "shape": list(arr.shape)}
        self.file.write(arr.tobytes(order="F"))
        return desc


def _axis(ax, name):
    axis = getattr(ax, name+"axis")
    lower, upper = getattr(ax, f"get_{name}lim")()
    lo,hi = sorted((float(lower),float(upper)))
    is_log = axis.get_scale() == "log"
    ticks = list(axis.get_major_ticks())
    if is_log:
        # In a short log interval (e.g. 1..7), many *labelled* ticks are minor.
        # Acquire artist/position pairs together rather than zipping separate arrays.
        ticks += list(axis.get_minor_ticks())
    labelled = {}
    for tick in ticks:
        v = float(tick.get_loc())
        if not np.isfinite(v) or not np.nextafter(lo,-np.inf) <= v <= np.nextafter(hi,np.inf):
            continue
        texts=[label.get_text() for label in (tick.label1,tick.label2) if label.get_visible()]
        if not texts or (is_log and not texts[0]):
            continue
        text=texts[0]
        if is_log and text.startswith(r"$\mathdefault{"):
            text=f"{v:.8g}"
        labelled.setdefault(v,text)
    valid = sorted(labelled.items())
    return {"limits": [float(min(lower,upper)), float(max(lower,upper))],
            "reverse": bool(lower > upper), "ticks":[v for v,_ in valid],
            "labels":[s for _,s in valid], "label":getattr(ax, f"get_{name}label")(),
            "offset":axis.get_offset_text().get_text(),
            "scale":getattr(ax,f"get_{name}scale")()}


def _scene(spec, columns, file):
    sty = spec.get("style") or {}
    kind = spec.get("kind", "line")
    fig, _ = renderer._build(spec, columns, preview=True)
    a = _Arrays(file)
    try:
        fig.canvas.draw()
        ax = fig.axes[0]
        right = kind == "multi"
        top = kind == "multiX"
        dim3 = kind in {"line3d","scatter3d","surface3d"}
        grid = kind in {"heatmap","surface3d"}
        radar = kind == "radar"
        output = {"kind":kind, "dim3":dim3, "radar":radar, "right":right, "top":top, "grid":grid,
                  "name":str(sty.get("title") or "SciPlot Studio"),
                  "title":ax.get_title(), "width":float(fig.get_figwidth()*2.54),
                  "height":float(fig.get_figheight()*2.54), "font":str(sty.get("font") or "Arial"),
                  "fontSize":float(sty.get("fontSize") or 9), "axesWidth":float(sty.get("axesWidth") or .8),
                  "tickDir":sty.get("tickDirection","out"), "majorGrid":bool(sty.get("grid",True)),
                  "minorGrid":bool(sty.get("minorGrid",False)), "legend":bool(sty.get("legend",True)),
                  "transparent":bool(sty.get("transparent",False)), "x":_axis(ax,"x"), "y":_axis(ax,"y"),
                  "objects":[], "legendNames":[],"legendIds":[]}
        def interpreter(key):
            # Automatic column names, tick labels and legend labels stay literal.
            value=sty.get(key)
            return ("latex" if sty.get("textInterpreter")=="mathtext" and isinstance(value,str)
                    and mpl.cbook.is_math_text(value) else "none")
        output["titleInterpreter"]=interpreter("title")
        output["x"]["interpreter"]=interpreter("xlabel")
        output["y"]["interpreter"]=interpreter("ylabel")
        if right:
            output["y2"] = _axis(fig.axes[1],"y")
            output["y2"]["interpreter"]=interpreter("y2label")
        if top:
            output["x2"] = _axis(fig.axes[1],"x")
            output["x2"]["interpreter"]=interpreter("x2label")
            output["axesPosition"]=list(map(float,ax.get_position().bounds))
            title_xy=ax.transAxes.inverted().transform(ax.title.get_transform().transform(ax.title.get_position()))
            output["titlePos"]=list(map(float,title_xy))
        if dim3:
            output.update(z=_axis(ax,"z"),view=[float(ax.azim)+90., float(ax.elev)])
            output["z"]["interpreter"]=interpreter("zlabel")
        # Unspecified colors keep the native ruler's original appearance.
        for key in ("x","y","x2","y2"):
            value=sty.get(key+"Color")
            if key in output and value:
                output[key]["color"]=to_hex(value)
        palette = sty.get("palette") or renderer.DEFAULT_PALETTE
        marker = renderer._MARKERS.get(sty.get("marker","none"),sty.get("marker","o")) or "o"
        ms = float(sty.get("markerSize") or 4)
        objs = output["objects"]
        legends = []  # indexes for all legend-able chart objects; order follows the renderer
        def add(obj,legend=False):
            objs.append(obj)
            if legend:
                legends.append(len(objs))
        if grid:
            x, _ = renderer._values(columns, spec["x"], axis=True)
            y, _ = renderer._values(columns, spec["y"], axis=True)
            z, _ = renderer._values(columns, spec["z"])
            xs, ys, mat = renderer._matrix(x,y,z)
            ismap = kind == "heatmap"
            mesh = ax.collections[0]
            add({"type":kind, "side":1, "x":a.put(renderer._edges(xs) if ismap else xs),
                 "y":a.put(renderer._edges(ys) if ismap else ys), "z":a.put(mat),
                 "colorLimits":list(map(float,mesh.get_clim())), "colorbar":len(fig.axes)>1,
                 "colorLabel":str(sty.get("colorLabel") or spec["z"]), "colorInterpreter":interpreter("colorLabel"),
                 "missingColor":sty.get("missingColor") or "#e6e6e6",
                 "map":a.put(mesh.get_cmap()(np.linspace(0,1,256))[:,:3])})
        elif kind=="hist":
            for cont in ax.containers:
                bars=list(cont.patches)
                if bars:
                    add({"type":"bars","side":1,
                         "edges":a.put([b.get_x() for b in bars]+[bars[-1].get_x()+bars[-1].get_width()]),
                         "heights":a.put([b.get_height() for b in bars]), "color":to_hex(bars[0].get_facecolor()),
                         "alpha":float(bars[0].get_alpha() or 1),"width":float(bars[0].get_linewidth())},True)
        else:
            seriesaxes = fig.axes[:2] if (right or top) else [ax]
            for side, axis in enumerate(seriesaxes,1):
                if kind=="box":
                    for p in axis.patches:
                        vertices = p.get_path().vertices
                        add({"type":"patch","side":side,"x":a.put(vertices[:,0]), "y":a.put(vertices[:,1]),
                             "color":to_hex(p.get_facecolor()), "edge":to_hex(p.get_edgecolor()),
                             "width":float(p.get_linewidth())},True)
                for lin in axis.lines:
                    if kind=="cdf":
                        xy=lin.get_path().vertices
                        x,y=xy[:,0],xy[:,1]
                    elif dim3:
                        x,y,z=lin.get_data_3d()
                    else:
                        x,y=lin.get_data()
                    obj={"type":"line","side":side,"x":a.put(x),"y":a.put(y),
                         "color":to_hex(lin.get_color()),"width":float(lin.get_linewidth()),
                         "lineStyle":str(lin.get_linestyle()),"marker":str(lin.get_marker()),
                         "markerSize":float(lin.get_markersize())}
                    if dim3:
                        obj["z"]=a.put(z)
                    add(obj,kind!="box")
                for coll in axis.collections:
                    if dim3:
                        x,y,z=coll._offsets3d
                    else:
                        xy=coll.get_offsets()
                        x,y=xy[:,0],xy[:,1]
                    face=coll.get_facecolors()
                    if not len(face):
                        face=coll.get_edgecolors()
                    obj={"type":"scatter","side":side,"x":a.put(x),"y":a.put(y),
                         "marker":marker,"markerSize":ms, "color":to_hex(face[0]) if len(face) else palette[0],
                         "width":float(coll.get_linewidths()[0])}
                    if dim3:
                        obj["z"]=a.put(z)
                    add(obj,True)
        if right or top:
            lhs=[i for i in legends if objs[i-1]["side"]==1]
            rhs=[i for i in legends if objs[i-1]["side"]==2]
            legends=[i for pair in zip(lhs,rhs) for i in pair]
        full_names=fig.sciplot_legend_display_names
        if len(full_names)!=len(legends):
            raise ValueError("FIG 图例与图元不一致，已停止导出，以免丢失系列。")
        visible=fig.sciplot_legend_visible_indices
        output.update(allLegendIds=legends,allLegendNames=full_names,
                      legendNames=[full_names[j] for j in visible],
                      legendIds=[legends[j] for j in visible])
        if not objs:
            raise ValueError("FIG 不含可导出的图元。")
        return output
    finally:
        fig.clear()


def export_fig(spec, columns, output):
    """Call the local MATLAB installation, verify round-trip, copy finished FIG."""
    matlab = shutil.which("matlab")
    if not matlab:
        raise RuntimeError("未找到 MATLAB。原生可编辑 FIG 需要安装 MATLAB 并将 matlab 加入 PATH。")
    with tempfile.TemporaryDirectory(prefix="sciplot-fig-") as temp:
        root=Path(temp)
        with (root/"arrays.bin").open("wb") as stream, mpl.rc_context({"text.parse_math":False}):
            payload=_scene(spec,columns,stream)
        (root/"scene.json").write_text(json.dumps(payload, ensure_ascii=False,allow_nan=False),encoding="utf-8")
        env=os.environ.copy()
        env.update(SCIPLOT_FIG_WORK=str(root), SCIPLOT_MATLAB_HELPERS=str(Path(__file__).resolve().parent))
        args=[matlab]
        if os.name=="nt":
            args.append("-wait")
        args.extend(["-noFigureWindows","-batch",
                     "addpath(getenv('SCIPLOT_MATLAB_HELPERS')); sciplot_write_fig(getenv('SCIPLOT_FIG_WORK'))"])
        try:
            # A MATLAB service may briefly outlive -batch on Windows. Do not
            # hand it the disposable scene folder as its current directory.
            process=subprocess.run(args,cwd=tempfile.gettempdir(),env=env,capture_output=True,timeout=180,check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("MATLAB 超过 180 秒未完成 FIG 导出。") from exc
        target=root/"result.fig"
        if process.returncode!=0 or not target.is_file():
            raw=process.stderr or process.stdout or b""
            try:
                trace=raw.decode("utf-8")
            except UnicodeDecodeError:
                trace=raw.decode("gb18030",errors="replace")
            raise RuntimeError("MATLAB FIG 导出或回读验证失败。"+trace[-1500:])
        shutil.copyfile(target,output)
