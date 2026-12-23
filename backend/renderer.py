"""Stateless, file-format-agnostic scientific plotting.

All inputs are read-only. No GUI libraries, instrument conventions, file loading,
or implicit fitting/aggregation are used here. X/Y grid plots accept long tables.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgba
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter, date2num
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator, FixedLocator, LogFormatter, MultipleLocator


KINDS = frozenset("line curve log scatter hist box heatmap radar multi multiX scatter3d line3d surface3d cdf".split())
DEFAULT_PALETTE = ["#E07A5F", "#3D405B", "#81B29A", "#F2CC8F", "#547B92", "#AB6863"]
_MISSING = {"", "na", "nan", "n/a", "null", "none"}
_DATE = re.compile(r"^\d{4}-\d\d-\d\d(?:$|[ T])")
_DIM3 = {"line3d", "scatter3d", "surface3d"}
_GRID = {"heatmap", "surface3d"}
_MARKERS = {"": "", "none": "", "circle": "o", "square": "s", "triangle": "^", "plus": "+",
            "dot": ".", "diamond": "D", **{k: k for k in ["o", "v", "^", "s", "D", "d", "*", "+", "x", ".", "<", ">"]}}
_LINES = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-.", "none": "",
          "-": "-", "--": "--", ":": ":", "-.": "-.", "": ""}


def _empty(value):
    return value is None or (isinstance(value, str) and value.strip().casefold() in _MISSING) or (
        isinstance(value, (float, np.floating)) and np.isnan(value))


def _optional(style, key):
    v = style.get(key)
    if v is None or v == "":
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{key} 必须是有限数值。") from None
    if not math.isfinite(n):
        raise ValueError(f"{key} 必须是有限数值。")
    return n


def _number(style, key, default, low, high):
    value = _optional(style, key)
    if value is None:
        value = default
    if not low <= value <= high:
        raise ValueError(f"{key} 须在 {low:g} 到 {high:g} 之间。")
    return value


def _get_column(columns, name):
    if not name or name not in columns:
        raise ValueError(f"未选择有效数据列：{name or '（空）'}。")
    a = columns[name]
    if isinstance(a, (str, bytes)) or not len(a):
        raise ValueError(f"列 {name} 没有可绘制的数据。")
    if np.ndim(a) != 1:
        raise ValueError(f"列 {name} 必须是一维数组。")
    return a


def _values(columns, name, axis=False):
    a = _get_column(columns, name)
    # Only create new arrays when needed; category labels use input order.
    try:
        vals = np.asarray(a, dtype=float)
    except (ValueError, TypeError):
        vals = np.empty(len(a), dtype=float)
        labels, kinds = {}, set()
        for i, v in enumerate(a):
            if _empty(v):
                vals[i] = np.nan
                continue
            try:
                vals[i] = float(v)
                kinds.add("number")
            except (ValueError, TypeError):
                if not axis:
                    raise ValueError(f"列 {name} 第 {i + 1} 行不是有效数值：{str(v)[:50]}。") from None
                kinds.add("text")
        if "text" in kinds:
            # ISO dates have a physical separation; don't compress missing periods
            # to equal-width categories. Mixed labels are categorical, not dates.
            all_dates = all(_empty(v) or _DATE.match(str(v).strip()) for v in a)
            if all_dates:
                try:
                    for i, v in enumerate(a):
                        if not _empty(v):
                            dt = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
                            if dt.tzinfo is not None:
                                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
                            vals[i] = date2num(dt)
                    return vals, "date"
                except ValueError:
                    pass
            for i, v in enumerate(a):
                if not _empty(v):
                    val = str(v)
                    vals[i] = labels.setdefault(val, len(labels))
            if len(labels) > 1000:
                raise ValueError(f"列 {name} 有超过 1000 个非数值类别，请检查列类型或改用 ISO 日期。")
            return vals, tuple(labels)
    # Matplotlib treats NaN as a break; never bridge missing observations in a line.
    if np.any(np.isinf(vals)):
        vals = np.where(np.isfinite(vals), vals, np.nan)
    return vals, None


def _groups(columns, group, n):
    if not group:
        return [("", slice(None))]
    raw = _get_column(columns, group)
    if len(raw) != n:
        raise ValueError("分组列与绘图列长度不一致。")
    buckets = {}
    for i, v in enumerate(raw):
        label = "（空）" if _empty(v) else str(v)
        buckets.setdefault(label, []).append(i)
    if len(buckets) > 512:
        raise ValueError("分组超过 512 个，请检查是否把连续数值列误作分组列。")
    return [(label, np.asarray(indices, dtype=np.intp)) for label, indices in buckets.items()]


def _edges(centers):
    if len(centers) == 1:
        return centers + np.array([-0.5, 0.5])
    half = np.diff(centers) / 2
    return np.r_[centers[0] - half[0], centers[:-1] + half, centers[-1] + half[-1]]


def _matrix(x, y, z):
    valid = np.isfinite(x) & np.isfinite(y)
    if not np.any(valid):
        raise ValueError("网格中没有有效的 X/Y 坐标。")
    xs, ix = np.unique(x[valid], return_inverse=True)
    ys, iy = np.unique(y[valid], return_inverse=True)
    if xs.size * ys.size > 4_000_000:
        raise ValueError("规则网格超过 400 万个单元；非网格采样请改用三维散点图。")
    index = iy * xs.size + ix
    if np.unique(index).size != index.size:
        raise ValueError("网格含重复的 (X, Y) 坐标；每个坐标须对应一个值，工具不会自动取平均。")
    mat = np.full((ys.size, xs.size), np.nan)
    mat[iy, ix] = z[valid]
    return xs, ys, mat


def _limits(ax, axis, style, scale_log=False):
    lo, hi, step = [_optional(style, axis + key) for key in ("Min", "Max", "Step")]
    limits = getattr(ax, "get_" + axis + "lim")()
    lo = min(limits) if lo is None else lo
    hi = max(limits) if hi is None else hi
    if hi <= lo:
        raise ValueError(f"{axis.upper()} 轴上限须大于下限。")
    if scale_log and lo <= 0:
        raise ValueError(f"对数 {axis.upper()} 轴下限必须大于零。")
    if step is not None:
        if scale_log:
            raise ValueError("对数轴使用对数刻度，不接受线性步长。")
        if step <= 0 or (hi - lo) / step > 500:
            raise ValueError(f"{axis.upper()} 轴步长须为正且不能超过 500 个主刻度。")
        getattr(ax, axis + "axis").set_major_locator(MultipleLocator(step))
    if _optional(style, axis + "Min") is not None or _optional(style, axis + "Max") is not None:
        getattr(ax, "set_" + axis + "lim")(lo, hi)


def _labels(ax, axis, metadata):
    target = getattr(ax, axis + "axis")
    if metadata == "date":
        locator = AutoDateLocator(minticks=3, maxticks=8)
        target.set_major_locator(locator)
        target.set_major_formatter(ConciseDateFormatter(locator))
    elif isinstance(metadata, tuple):
        indices = np.arange(len(metadata))
        if len(indices) > 30:
            indices = indices[::int(np.ceil(len(indices) / 30))]
        getattr(ax, "set_" + axis + "ticks")(indices, [metadata[i] for i in indices])


class _PlainLogFormatter(LogFormatter):
    """Keep Matplotlib's log tick selection, but don't emit TeX into text artists."""
    def _num_to_string(self, x, vmin, vmax):
        if 1e-3 <= x < 1e4:
            return f"{x:.8g}"
        coefficient, exponent = f"{x:.7e}".split("e")
        coefficient = coefficient.rstrip("0").rstrip(".")
        exponent = str(int(exponent)).translate(str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹"))
        return ("" if coefficient == "1" else coefficient + "×") + "10" + exponent


def _set_log(ax, axis, meta):
    if meta is not None:
        raise ValueError("对数轴不能使用分类或日期列。")
    target = getattr(ax, axis + "axis")
    if not np.isfinite(target.get_minpos()):
        raise ValueError(f"对数 {axis.upper()} 轴没有正值可绘制。")
    getattr(ax, "set_" + axis + "scale")("log", nonpositive="mask")
    for setter in (target.set_major_formatter, target.set_minor_formatter):
        setter(_PlainLogFormatter())


def _plot_line(ax, x, y, xlog, ylog, options):
    """Do not connect across log-invalid data or hide a series at a single location."""
    valid = np.isfinite(x) & np.isfinite(y)
    if xlog or ylog:
        if xlog:
            valid &= x > 0
        if ylog:
            valid &= y > 0
        if not valid.all():
            x, y = np.where(valid, x, np.nan), np.where(valid, y, np.nan)
    if options["linestyle"] and not options["marker"] and np.any(valid):
        xv, yv = x[valid], y[valid]
        if xv.min() == xv.max() and yv.min() == yv.max():
            options = {**options, "marker": "o"}
    handle, = ax.plot(x, y, **options)
    return handle


def _caption(setter, style, key, fallback=""):
    authored = style.get(key) is not None
    label = style[key] if authored else fallback
    math_text = authored and style.get("textInterpreter") == "mathtext"
    artist = setter(str(label or ""), parse_math=math_text)
    # Validate at creation time so preview and native FIG report the same error.
    if math_text and mpl.cbook.is_math_text(artist.get_text()):
        from matplotlib.mathtext import MathTextParser
        try:
            MathTextParser("path").parse(artist.get_text(), prop=artist.get_fontproperties())
        except ValueError as err:
            raise ValueError(f"{key} 公式格式错误：{err}") from None


def _dimensions(style, preview):
    w = _number(style, "width", 14, 2, 100)
    h = _number(style, "height", 9, 2, 100)
    dpi = _number(style, "dpi", 300, 36, 1200)
    if preview:
        target = _optional(style, "_previewLongEdge")
        dpi = (min(dpi, 140, 1400 / max(w / 2.54, h / 2.54)) if target is None
               else min(1200, max(480, min(2560, target)) / max(w / 2.54, h / 2.54)))
    return w / 2.54, h / 2.54, dpi


def _axis_colors(ax, right, top, style):
    """Color only each physical ruler, not its grid, series, or the color bar."""
    rulers = [(ax, "x", "bottom", "xColor"), (ax, "y", "left", "yColor")]
    if right is not None:
        rulers.append((right, "y", "right", "y2Color"))
    if top is not None:
        rulers.append((top, "x", "top", "x2Color"))
    for owner, axis, side, key in rulers:
        color = style.get(key)
        if color in ("", None):
            continue
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"{key} 必须是 #RRGGBB 格式的颜色。")
        ruler = getattr(owner, axis + "axis")
        ruler.set_tick_params(which="both", colors=color)
        ruler.label.set_color(color)
        ruler.get_offset_text().set_color(color)
        if owner.name == "3d":
            ruler.line.set_color(color)
        elif owner.name == "polar":
            # A full circle has an angular rim, but no unique radial baseline.
            if axis == "x":
                owner.spines["polar"].set_edgecolor(color)
        else:
            # twinx/twiny paint two overlapping frames. Match the same physical
            # side on both frames so the last-drawn spine can't mask its color.
            for frame in (ax, right, top):
                if frame is not None:
                    frame.spines[side].set_edgecolor(color)


def _build(spec, columns, preview=False):
    if spec.get("kind") == "importedFig":
        from imported_scene import build_scene
        return build_scene(spec, columns, preview)
    style = spec.get("style") or {}
    kind = spec.get("kind", "line")
    if kind not in KINDS:
        raise ValueError(f"不支持的图型：{kind}。")
    if kind in _GRID and spec.get("group"):
        raise ValueError("热图和曲面每次绘制一个数值场，请清空分组列。")
    w, h, dpi = _dimensions(style, preview)
    fontsize = _number(style, "fontSize", 9, 3, 80)
    lw = _number(style, "lineWidth", 1.4, .05, 25)
    aw = _number(style, "axesWidth", .8, .05, 15)
    ms = _number(style, "markerSize", 4, .1, 60)
    palette = style.get("palette") or DEFAULT_PALETTE
    if not isinstance(palette, (list, tuple)) or len(palette) > 256:
        raise ValueError("配色应为 1–256 项颜色的列表。")
    for color in palette:
        to_rgba(color)
    marker_key = str(style.get("marker", "none")).lower()
    marker_key = "D" if style.get("marker") == "D" else marker_key
    if marker_key not in _MARKERS:
        raise ValueError("不支持的点型：" + str(style.get("marker")))
    marker = _MARKERS[marker_key]
    ls = _LINES.get(style.get("lineStyle", "solid"))
    if ls is None:
        raise ValueError("不支持的线型：" + str(style.get("lineStyle")))
    fig = Figure(figsize=(w, h), dpi=dpi, layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(projection="polar" if kind == "radar" else "3d" if kind in _DIM3 else None)
    xname = spec.get("x")
    yname = spec.get("y")
    zname = spec.get("z")
    yn2 = spec.get("y2")
    xn2 = spec.get("x2")
    xmeta = ymeta = x2meta = None
    xlog = bool(style.get("xLog"))
    ylog = bool(style.get("yLog")) or (kind == "log" and not xlog)
    x2log = kind == "multiX" and bool(style.get("x2Log"))
    handles, names = [], []
    right = top = None
    value_name = (yname or xname) if kind == "box" else (xname or yname)
    if kind in {"hist", "cdf", "box"}:
        vals, _ = _values(columns, value_name)
        n = len(vals)
    elif kind == "radar":
        raw = _get_column(columns, xname)
        vals, _ = _values(columns, yname)
        if len(raw) != len(vals):
            raise ValueError("雷达轴列与半径列行数不同。")
        n = len(raw)
    else:
        x, xmeta = _values(columns, xname, axis=True)
        y, ymeta = _values(columns, yname, axis=kind in _GRID)
        n = len(x)
        if n != len(y):
            raise ValueError("X 和 Y 列长度不一致。")
        if kind in _DIM3 or kind == "heatmap":
            z, _ = _values(columns, zname)
            if len(z) != n:
                raise ValueError("Z 与 X/Y 列长度不一致。")
            if not np.any(np.isfinite(x) & np.isfinite(y) & np.isfinite(z)):
                raise ValueError("X/Y/Z 没有共同有效的观测。")
        elif not np.any(np.isfinite(x) & np.isfinite(y)):
            raise ValueError("X/Y 没有共同有效的观测。")
    groups = _groups(columns, spec.get("group"), n)

    if kind in _GRID:
        xs, ys, matrix = _matrix(x, y, z)
        cmap = mpl.colormaps[style.get("colormap") or "viridis"].with_extremes(
            bad=style.get("missingColor") or "#e6e6e6")
        vlo, vhi = _optional(style, "colorMin"), _optional(style, "colorMax")
        if vlo is not None and vhi is not None and vlo >= vhi:
            raise ValueError("色标上限须大于下限。")
        if kind == "heatmap":
            mesh = ax.pcolormesh(_edges(xs), _edges(ys), np.ma.masked_invalid(matrix),
                                 cmap=cmap, vmin=vlo, vmax=vhi, shading="flat")
        else:
            if len(xs) < 2 or len(ys) < 2:
                raise ValueError("三维曲面需要至少两个不同的 X 和 Y。")
            if matrix.size > 250_000:
                raise ValueError("三维曲面超过 25 万个网格单元，请先选择较小的数据集。")
            X, Y = np.meshgrid(xs, ys)
            mesh = ax.plot_surface(X, Y, matrix, cmap=cmap, vmin=vlo, vmax=vhi, linewidth=0,
                                   rstride=1, cstride=1)
        if style.get("colorbar", True):
            cb = fig.colorbar(mesh, ax=ax, shrink=.85)
            # Matplotlib otherwise stores its continuous colorbar as a bitmap in SVG/PDF.
            if cb.solids is not None:
                cb.solids.set_rasterized(False)
            _caption(cb.ax.set_ylabel, style, "colorLabel", zname)
    elif kind == "radar":
        cats = list(dict.fromkeys(str(v) for v in raw if not _empty(v)))
        if not 3 <= len(cats) <= 256:
            raise ValueError("雷达图需要 3–256 个分类轴。")
        index = {c: i for i, c in enumerate(cats)}
        angles = 2 * np.pi * np.arange(len(cats)) / len(cats)
        ax.set_xticks(angles, cats)
        raw = np.asarray(raw, dtype=object)
        if not np.any(np.isfinite(vals)):
            raise ValueError("没有有效的雷达半径。")
        if np.any(vals[np.isfinite(vals)] < 0):
            raise ValueError("雷达图半径不能为负数。")
        for j, (label, ids) in enumerate(groups):
            c = palette[j % len(palette)]
            if style.get("radarMode", "polygon") == "points":
                points = [(angles[index[str(v)]], val) for v, val in zip(raw[ids], vals[ids])
                          if not _empty(v) and np.isfinite(val)]
                if not points:
                    continue
                handle = ax.scatter(*zip(*points), s=ms**2, color=c, marker=marker or "o")
            else:
                radii = np.full(len(cats), np.nan)
                seen = set()
                for v, val in zip(raw[ids], vals[ids]):
                    if _empty(v):
                        continue
                    key = index[str(v)]
                    if key in seen:
                        raise ValueError("同系列在一个雷达轴上有多个数值，请选择散点雷达或设置分组。")
                    seen.add(key)
                    radii[key] = val
                handle, = ax.plot(np.r_[angles, angles[0]], np.r_[radii, radii[0]],
                                  color=c, linewidth=lw, linestyle=ls, marker=marker, markersize=ms)
            handles.append(handle)
            names.append(label or yname)
        ax.set_ylim(bottom=0)
    elif kind in {"hist", "box", "cdf"}:
        finite = vals[np.isfinite(vals)]
        if not len(finite):
            raise ValueError(f"列 {value_name} 没有有效数值。")
        if kind == "hist":
            raw_bins = _number(style, "bins", 20, 1, 5000)
            if raw_bins != int(raw_bins):
                raise ValueError("直方图分箱数必须是整数。")
            bins = np.histogram_bin_edges(finite, bins=int(raw_bins))
        positions, ticknames = [], []
        for j, (label, ids) in enumerate(groups):
            sample = vals[ids]
            sample = sample[np.isfinite(sample)]
            if not len(sample):
                continue
            c = palette[j % len(palette)]
            if kind == "hist":
                _, _, patches = ax.hist(sample, bins=bins, color=c, alpha=.70, edgecolor=c,
                                        linewidth=min(lw, .8))
                handle = patches[0]
            elif kind == "box":
                boxes = ax.boxplot(sample, positions=[j+1], widths=.55, patch_artist=True,
                                   manage_ticks=False, showfliers=bool(style.get("showFliers", True)),
                                   medianprops={"color": "#252525", "linewidth": lw},
                                   boxprops={"facecolor": c, "linewidth": lw})
                handle = boxes["boxes"][0]
                positions.append(j+1)
                ticknames.append(label or value_name)
            else:
                values, counts = np.unique(sample, return_counts=True)
                probs = 100 * np.cumsum(counts) / len(sample)
                handle, = ax.step(np.r_[finite.min(), values, finite.max()],
                                  np.r_[0., probs, 100.], where="post", color=c,
                                  linewidth=lw, linestyle=ls)
            names.append(label or value_name)
            handles.append(handle)
        if kind == "box":
            ax.set_xticks(positions, ticknames)
        elif kind == "cdf":
            ax.set_ylim(0, 100)
    else:
        extra_y = []
        if kind in {"line", "curve", "log", "scatter"}:
            selected = spec.get("ys") or []
            if not isinstance(selected, (list, tuple)) or len(selected) > 128:
                raise ValueError("额外 Y 轴列应为最多 128 项的列名列表。")
            for name in dict.fromkeys(selected):
                if name == yname:
                    continue
                data, _ = _values(columns, name)
                if len(data) != n or not np.any(np.isfinite(x) & np.isfinite(data)):
                    raise ValueError(f"Y 列 {name} 与 X 长度不一致或没有共同有效值。")
                extra_y.append((name, data))
        if kind == "multi":
            y2, _ = _values(columns, yn2)
            if len(y2) != n or not np.any(np.isfinite(x) & np.isfinite(y2)):
                raise ValueError("第二 Y 轴与 X 列长度不一致或没有共同有效值。")
            right = ax.twinx()
        elif kind == "multiX":
            x2, x2meta = _values(columns, xn2, axis=True)
            if len(x2) != n or not np.any(np.isfinite(x2) & np.isfinite(y)):
                raise ValueError("第二 X 轴与 Y 列长度不一致或没有共同有效值。")
            top = ax.twiny()
        for j, (label, ids) in enumerate(groups):
            xx, yy = x[ids], y[ids]
            c = palette[j % len(palette)]
            kwargs = dict(color=c, linewidth=lw, linestyle=ls, marker=marker, markersize=ms)
            if kind == "curve":
                order = np.argsort(xx, kind="stable")
                xx, yy = xx[order], yy[order]
            if kind in {"scatter", "scatter3d"}:
                coords = (xx, yy, z[ids]) if kind == "scatter3d" else (xx, yy)
                handle = ax.scatter(*coords, color=c, marker=marker or "o", s=ms**2, linewidths=min(lw, 1))
            elif kind == "line3d":
                handle, = ax.plot(xx, yy, z[ids], **kwargs)
            else:
                handle = _plot_line(ax, xx, yy, xlog, ylog, kwargs)
            handles.append(handle)
            field = xname if top is not None else yname
            paired = right is not None or top is not None or bool(extra_y)
            names.append(f"{label} · {field}" if label and paired else label or field)
            for k, (name, data) in enumerate(extra_y, start=1):
                color = palette[(j + k * len(groups)) % len(palette)]
                values = data[ids]
                if kind == "curve":
                    values = values[order]
                if kind == "scatter":
                    extra = ax.scatter(xx, values, color=color, s=ms**2,
                                       marker=marker or "o", linewidths=min(lw, 1))
                else:
                    extra = _plot_line(ax, xx, values, xlog, ylog, dict(kwargs, color=color))
                handles.append(extra)
                names.append(f"{label} · {name}" if label else name)
            if right is not None:
                rc = palette[(j + len(groups)) % len(palette)]
                secondary = _plot_line(right, xx, y2[ids], xlog, False,
                                       dict(kwargs, color=rc, linestyle="--"))
                handles.append(secondary)
                names.append(f"{label} · {yn2}" if label else yn2)
            elif top is not None:
                tc = palette[(j + len(groups)) % len(palette)]
                secondary = _plot_line(top, x2[ids], yy, x2log, ylog,
                                       dict(kwargs, color=tc, linestyle="--" if ls == "-" else ls))
                handles.append(secondary)
                names.append(f"{label} · {xn2}" if label else xn2)

    default_x = "" if kind in {"box", "radar"} else value_name if kind in {"hist", "cdf"} else xname
    default_y = {"hist": "Count", "cdf": "Cumulative probability (%)", "box": value_name,
                 "radar": ""}.get(kind, yname)
    _caption(ax.set_xlabel, style, "xlabel", default_x)
    _caption(ax.set_ylabel, style, "ylabel", default_y)
    if kind in _DIM3:
        _caption(ax.set_zlabel, style, "zlabel", zname)
        ax.view_init(elev=_number(style, "elevation", 25, -180, 180),
                     azim=_number(style, "azimuth", -60, -1080, 1080))
    if right is not None:
        _caption(right.set_ylabel, style, "y2label", yn2)
    if top is not None:
        _caption(top.set_xlabel, style, "x2label", xn2)
        _labels(top, "x", x2meta)
        if x2log:
            _set_log(top, "x", x2meta)
        _limits(top, "x", {"x"+k: style.get("x2"+k) for k in ("Min", "Max", "Step")}, x2log)
    if style.get("title"):
        _caption(ax.set_title, style, "title")
    _labels(ax, "x", xmeta)
    _labels(ax, "y", ymeta)
    if (xlog or ylog) and kind == "radar":
        raise ValueError("雷达轴不支持此对数选项。")
    for axis, enabled, meta in (("x", xlog, xmeta), ("y", ylog, ymeta)):
        if enabled:
            _set_log(ax, axis, meta)
        if axis == "x" and kind == "radar":
            continue
        _limits(ax, axis, style, scale_log=enabled)
    if style.get("reverseY"):
        ax.invert_yaxis()
    if kind in _DIM3:
        _limits(ax, "z", style)
    if right is not None and any(style.get(k) not in (None, "") for k in ("y2Min", "y2Max", "y2Step")):
        _limits(right, "y", {k.replace("y2", "y", 1):v for k,v in style.items() if k.startswith("y2")})
    grid = bool(style.get("grid", True))
    minor = bool(style.get("minorGrid", False))
    if kind in _DIM3:
        ax.grid(grid)
    else:
        ax.set_axisbelow(True)
        axis_kw = {"color": "#dddddd", "linewidth": .6, "alpha": .8}
        ax.grid(grid, **(axis_kw if grid else {}))
        if minor and kind != "radar":
            for axis, meta, logscale in ((ax.xaxis, xmeta, xlog), (ax.yaxis, ymeta, ylog)):
                if meta is None and not logscale and not isinstance(axis.get_major_locator(), FixedLocator):
                    axis.set_minor_locator(AutoMinorLocator(2))
            ax.grid(True, which="minor", color="#eeeeee", linestyle=":", linewidth=.5)
    tickdir = style.get("tickDirection", "out")
    if tickdir not in {"in", "out", "inout"}:
        raise ValueError("刻度方向只能为 in、out 或 inout。")
    for axes in fig.axes:
        axes.tick_params(labelsize=fontsize, width=aw, direction=tickdir)
        for spine in axes.spines.values():
            spine.set_linewidth(aw)
    _axis_colors(ax, right, top, style)
    # Some overlaid series may legitimately share a field name. Give the
    # editor distinct keys without modifying their default printed labels.
    from collections import Counter
    raw_names = [str(name) for name in names]
    freq, seen, reserved = Counter(raw_names), Counter(), set(raw_names)
    keys = []
    for name in raw_names:
        if freq[name] == 1:
            keys.append(name)
            continue
        seen[name] += 1
        key = f"{name} [{seen[name]}]"
        while key in reserved:
            key += "*"
        reserved.add(key)
        keys.append(key)
    fig.sciplot_legend_names = keys
    aliases = style.get("legendAliases") or {}
    display = [aliases.get(key) or name for key, name in zip(keys, raw_names)]
    fig.sciplot_legend_display_names = display
    hidden = style.get("legendHidden", [])
    if not isinstance(hidden, list) or any(not isinstance(key, str) for key in hidden):
        raise ValueError("隐藏的图例项目须为系列名称列表。")
    hidden = set(hidden)
    visible = [i for i, key in enumerate(keys) if key not in hidden] if style.get("legend", True) else []
    fig.sciplot_legend_visible_indices = visible
    if visible:
        legend = ax.legend([handles[i] for i in visible], [display[i] for i in visible],
                           frameon=False, fontsize=max(3, fontsize - .5))
        for entry in legend.get_texts():
            entry.set_parse_math(False)
    return fig, dpi


def render(spec, columns, output, fmt, preview=False):
    """Render a chart to a path or writable stream and return output metadata.

    Formats are explicit, no extension guessing. `output` is the caller's
    selected destination; the caller mediates paths and source-file protection.
    """
    fmt = str(fmt).lower().lstrip(".")
    if fmt == "tif":
        fmt = "tiff"
    if fmt not in {"png", "tiff", "svg", "pdf"}:
        raise ValueError("此渲染器支持 PNG、TIFF、SVG、PDF。")
    s = spec.get("style") or {}
    w, h, dpi = _dimensions(s, preview)
    if fmt in {"png", "tiff"} and (w * h * dpi * dpi > 64_000_000 or max(w,h) * dpi > 32768):
        raise ValueError("位图尺寸过大（上限 6400 万像素、单边 32768 像素），请减小尺寸或 DPI。")
    size = _number(s, "fontSize", 9, 3, 80)
    custom = str(s.get("font") or "Arial")
    fonts = list(dict.fromkeys([custom, "Microsoft YaHei", "DejaVu Sans"]))
    with mpl.rc_context({"font.family": fonts, "font.size": size, "axes.unicode_minus": True,
                         "svg.fonttype": "none", "pdf.fonttype": 42, "text.parse_math": False,
                         "axes.formatter.use_mathtext": False}):
        fig, dpi = _build(spec, columns, preview)
        try:
            if fmt in {"svg", "pdf"}:
                # Color bars with many levels are otherwise rasterized automatically.
                # Keep editable paths; genuine image artists remain raster images.
                for axes in fig.axes:
                    for collection in axes.collections:
                        if collection.get_rasterized():
                            collection.set_rasterized(False)
            options = {"pil_kwargs":{"compression":"tiff_lzw"}} if fmt == "tiff" else {}
            fig.savefig(output, format=fmt, dpi=dpi, transparent=bool(s.get("transparent", False)), **options)
        finally:
            fig.clear()
    return {"format": fmt, "width_cm": round(w * 2.54, 6), "height_cm": round(h * 2.54, 6), "dpi": dpi,
            "legendNames": fig.sciplot_legend_names}
