"""Editable worksheet model for an imported, data-only MATLAB figure scene.

The layout stores no sample vectors. Figure artists are always recreated from
the current worksheet; the source FIG is neither opened nor modified here.
"""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import math

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg, RendererAgg
from matplotlib.colors import is_color_like, to_rgba
from matplotlib.font_manager import FontProperties, findfont
from matplotlib.figure import Figure
from matplotlib.patches import Polygon
from matplotlib.ticker import AutoMinorLocator


_S = {"line","scatter","stairs","stair","reference","patch"}
_MAX_ROWS = 2_000_000
_AX_KEYS = ("id name title kind position xlabel ylabel xlim ylim xdir ydir xscale yscale xticks yticks "
            "xticklabels yticklabels grid visible xcolor ycolor color background fontsize fontname linewidth "
            "box tickdir minorgrid xminortick yminortick xminorgrid yminorgrid gridcolor gridalpha "
            "gridlinestyle xaxislocation yaxislocation rlim rticks rticklabels thetaticks thetaticklabels "
            "thetalim thetadir thetazerolocation raxislocation rdir legend thetacolor rcolor "
            "thetaaxisunits titlefontsize labelfontsize width titlefontweight xlabelsize ylabelsize xrotation yrotation "
            "dataaspectratiomode dataaspectratio").split()
_SER_KEYS = ("id name kind color width linestyle marker markersize markerfacecolor markeredgecolor "
             "facecolor edgecolor facealpha edgealpha alpha visible showlegend filled "
             "sizedata markerfacealpha markeredgealpha").split()
_LG_KEYS = ("position labels names strings seriesids ids ncolumns numcolumns columns box fontsize fontname "
            "textcolor color visible location orientation axisid axis title").split()
_TX_KEYS = ("text x y units fontsize color halign valign rotation fontname fontweight visible").split()
_MARKERS = {"none":"","":"", "square":"s","diamond":"D","pentagram":"p","hexagram":"h","pentagon":"p",
            "circle":"o","plus":"+","asterisk":"*","point":".","cross":"x","v":"v","^":"^",
            ">":">","<":"<","_":"_","|":"|","o":"o","+":"+","*":"*",".":".","x":"x",
            "s":"s","d":"D","p":"p","h":"h","D":"D"}
_STYLES = {"solid":"-","dashed":"--","dotted":":","dashdot":"-.","none":"",
           "-":"-","--":"--",":":":","-.":"-.","":""}


def _lookup(source, key, fallback=None):
    if key in source:
        return source[key]
    target = key.casefold()
    return next((v for k,v in source.items() if k.casefold()==target), fallback)


def _pick(source, keys):
    # Drop unrecognized data-heavy arrays and opaque metadata.
    return {k:deepcopy(v) for k in keys if (v:=_lookup(source,k)) is not None}


def _list(val):
    if val is None:
        return []
    return val if isinstance(val,list) else [val]


def _seq(x):
    if x is None:
        return []
    if isinstance(x,np.ndarray):
        return x.ravel().tolist()
    if isinstance(x,(list,tuple)):
        return list(x)
    return [x]


def _bounds(v, n, fallback=None):
    try:
        vals = [float(x) for x in _seq(v)]
    except (ValueError,TypeError):
        return fallback
    return vals if len(vals)==n and all(math.isfinite(x) for x in vals) else fallback


def _n(v,default=1,minval=.01,maxval=2000):
    try:
        x=float(v)
        return x if math.isfinite(x) and minval<=x<=maxval else default
    except (TypeError,ValueError):
        return default


def _on(v, default=False):
    if isinstance(v,str):
        return v.casefold() in ("on","yes","true","1")
    return default if v is None else bool(v)


def _color(v, fallback="none"):
    if isinstance(v,list):
        v=tuple(v)
    return v if is_color_like(v) else fallback


def _string(v):
    return "\n".join(map(str,v)) if isinstance(v,list) else str(v or "")


def _pos(v, default):
    p = _bounds(v,4)
    return p if p and p[2]>0 and p[3]>0 and max(map(abs,p))<20 else default


def _legend_meta(v):
    if not isinstance(v,dict):
        return {}
    return _pick(v,_LG_KEYS)


def _cells(v):
    values = _seq(v)
    result=[]
    for value in values:
        if value is None:
            result.append(None)
        else:
            try: x=float(value)
            except (TypeError, ValueError): raise ValueError("FIG 含非数值的 X/Y 观测。") from None
            result.append(x if math.isfinite(x) else None)
    return result


def scene_table(scene):
    """Convert a native scene to a rectangular long table and a portable spec."""
    if not isinstance(scene,dict):
        raise ValueError("FIG 场景无效。")
    raw_axes=_list(scene.get("axes"))
    if not raw_axes or len(raw_axes)>256:
        raise ValueError("FIG 没有可读取的坐标轴，或坐标轴数量过多。")
    cols={"x":[],"y":[],"series":[],"axis":[],"series_id":[]}
    saved={"axes":[],"background":scene.get("background","#ffffff"),
           "warnings":deepcopy(_list(scene.get("warnings")))}
    for key in ("legend","legends"):
        if key in scene:
            data=scene[key]
            saved[key]=[_legend_meta(v) for v in data] if isinstance(data,list) else _legend_meta(data)
    if "texts" in scene:
        saved["texts"]=[_pick(t,_TX_KEYS) for t in _list(scene["texts"]) if isinstance(t,dict)]
    count=0
    for ai,source in enumerate(raw_axes,1):
        axis=_pick(source,_AX_KEYS)
        if "legend" in axis:
            axis["legend"]=_legend_meta(axis["legend"])
        axis_id=str(source.get("id") or f"axes{ai}")
        axis.update(id=axis_id,series=[],texts=[])
        name=_string(source.get("name") or source.get("title") or axis_id)
        for t in _list(source.get("texts")):
            if isinstance(t,dict):
                axis["texts"].append(_pick(t,_TX_KEYS))
        for si,s in enumerate(_list(source.get("series")),1):
            if not isinstance(s,dict):
                raise ValueError("FIG 系列元数据无效。")
            kind=str(s.get("kind","line")).lower()
            if kind not in _S:
                raise ValueError(f"不支持的 FIG 图元：{kind}。")
            count+=1
            if count>4096:
                raise ValueError("FIG 系列过多。")
            item=_pick(s,_SER_KEYS)
            # Some MATLAB scatter objects save one size per sample. Keep the
            # long-table contract: only uniform marker sizes live in the spec.
            if "sizedata" in item:
                sizes=_seq(item.pop("sizedata"))
                if sizes:
                    item["sampleMarkerArea"]=_n(sizes[0],16)
                    if any(v!=sizes[0] for v in sizes):
                        saved["warnings"].append(f"{name} / {si}: 非统一散点面积按首点显示。")
            sid=f"a{ai}:s{si}"
            native_name=_string(s.get("name"))
            label=native_name or f"Series {si}"
            item.update(key=sid,id=str(s.get("id") or sid),name=native_name,label=label,kind=kind)
            item["visible"]=_on(item.get("visible"),True)
            x,y=_cells(s.get("x")),_cells(s.get("y"))
            if len(x)!=len(y):
                raise ValueError(f"{name} / {label}: FIG 的 X、Y 长度不一致。")
            if len(cols["x"])+len(x)>_MAX_ROWS:
                raise ValueError(f"FIG 只读提取最多支持 {_MAX_ROWS:,} 个顶点。")
            axis["series"].append(item)
            for key, vals in (("x",x),("y",y),("series",[label]*len(x)),
                              ("axis",[name]*len(x)),("series_id",[sid]*len(x))):
                cols[key].extend(vals)
        saved["axes"].append(axis)
    if not cols["x"]:
        raise ValueError("FIG 没有可导入工作表的二维曲线或散点数值。")
    dims=_bounds(scene.get("size_cm"),2,[16.,10.])
    axes0=next((a for a in saved["axes"] if _on(a.get("visible"),True)),saved["axes"][0])
    font=axes0.get("fontname") or "Arial"
    try: findfont(FontProperties(family=font),fallback_to_default=False)
    except ValueError:
        # Helvetica is the MATLAB default on Windows; its metrics-compatible
        # installed counterpart avoids silently using an unrelated font.
        saved["warnings"].append(f"本机未安装 {font}，预览采用 Arial。")
        font="Arial"
    style={"width":min(100,max(2,dims[0])),"height":min(100,max(2,dims[1])),
           "font":font,"fontSize":_n(axes0.get("fontsize"),9,3,80),
           "dpi":600,"legend":True}
    saved["baseFontSize"]=style["fontSize"]
    return cols,{"kind":"importedFig","x":"x","y":"y","group":"series","ys":[],
                 "style":style,"scene":saved}


def _values(columns):
    for col in ("x","y","series_id"):
        if col not in columns:
            raise ValueError(f"原图版式需要工作表的 {col} 列。")
    if len(columns["x"])!=len(columns["y"]) or len(columns["x"])!=len(columns["series_id"]):
        raise ValueError("原图版式的工作表列长度不一致。")
    groups=defaultdict(list)
    for i,k in enumerate(columns["series_id"]):
        groups[str(k)].append(i)
    value=[]
    for k in ("x","y"):
        try:
            value.append(np.asarray(columns[k],dtype=float))
        except (ValueError,TypeError):
            raise ValueError(f"原图版式的 {k} 列必须为数值或空值。") from None
    return value[0],value[1],groups


def _apply_ticks(ax, k, ticks, labels, polar_theta=False):
    vals=_seq(ticks)
    try:
        vals=np.asarray(vals,dtype=float)
    except (TypeError,ValueError):
        return
    if vals.size==0 or vals.size>2000 or not np.isfinite(vals).all():
        return
    if polar_theta:
        vals=np.deg2rad(vals)
    setter=getattr(ax,"set_"+k+"ticks")
    labs=[_string(s) for s in _seq(labels)]
    if len(labs)==len(vals):
        setter(vals,labels=labs)
    else:
        setter(vals)


def _limits(ax,k,limits,direction):
    lim=_bounds(limits,2)
    if not lim or lim[1]<=lim[0]: return
    getattr(ax,"set_"+k+"lim")(lim[::-1] if direction=="reverse" else lim)


def _format_axis(ax, meta, base_fs, scale, font):
    polar=meta.get("kind")=="polar"
    fs=_n(meta.get("fontsize"),base_fs)*scale
    axiswidth=_n(meta.get("width",meta.get("linewidth")),.7)
    fc=_color(meta.get("background",meta.get("color")),"#ffffff")
    ax.set_facecolor(fc)
    if not polar:
        for k in ("x","y"):
            log=meta.get(k+"scale")=="log"
            if log:
                getattr(ax,"set_"+k+"scale")("log",nonpositive="mask")
            _apply_ticks(ax,k,meta.get(k+"ticks"),meta.get(k+"ticklabels"))
            _limits(ax,k,meta.get(k+"lim"),meta.get(k+"dir"))
            if _on(meta.get(k+"minortick")) and not log:
                getattr(ax,k+"axis").set_minor_locator(AutoMinorLocator())
        if meta.get("xaxislocation")=="top":
            ax.xaxis.tick_top(); ax.xaxis.set_label_position("top")
        if meta.get("yaxislocation")=="right":
            ax.yaxis.tick_right(); ax.yaxis.set_label_position("right")
        if not _on(meta.get("box"),True):
            ax.spines["top" if meta.get("xaxislocation")!="top" else "bottom"].set_visible(False)
            ax.spines["right" if meta.get("yaxislocation")!="right" else "left"].set_visible(False)
        asp=_bounds(meta.get("dataaspectratio"),3)
        if meta.get("dataaspectratiomode")=="manual" and asp and min(asp[:2])>0:
            ax.set_aspect(asp[0]/asp[1],adjustable="box")
    else:
        loc={"right":"E","top":"N","left":"W","bottom":"S",
             "north":"N","south":"S","west":"W","east":"E"}.get(str(meta.get("thetazerolocation","right")).lower(),"E")
        ax.set_theta_zero_location(loc)
        if str(meta.get("thetadir","")).lower() in ("clockwise","reverse"): ax.set_theta_direction(-1)
        th=_bounds(meta.get("thetalim"),2)
        if th and 0<th[1]-th[0]<=360:
            ax.set_thetamin(th[0]); ax.set_thetamax(th[1])
        _apply_ticks(ax,"x",meta.get("thetaticks"),meta.get("thetaticklabels"),True)
        _apply_ticks(ax,"y",meta.get("rticks"),meta.get("rticklabels"))
        _limits(ax,"y",meta.get("rlim"),meta.get("rdir"))
        if meta.get("raxislocation") is not None:
            ax.set_rlabel_position(_n(meta["raxislocation"],22.5,-360,360))
    ax.set_axisbelow(True)
    grid=_seq(meta.get("grid"))
    for i,k in enumerate(("x","y")):
        ruler=getattr(ax,k+"axis")
        on=_on(grid[min(i,len(grid)-1)]) if grid else False
        ruler.grid(on,**({"color":_color(meta.get("gridcolor"),"#aaaaaa"),
                          "alpha":_n(meta.get("gridalpha"),.35,0,1),
                          "linestyle":_STYLES.get(meta.get("gridlinestyle","-"),"-"),
                          "linewidth":max(.4,axiswidth*.8)} if on else {}))
        if _on(meta.get(k+"minorgrid")):
            ruler.grid(True,which="minor",linewidth=.4,alpha=.22)
        color=_color(meta.get(k+"color",meta.get("thetacolor" if k=="x" else "rcolor")),"#303030")
        direction=str(meta.get("tickdir") or "out").lower()
        ax.tick_params(axis=k,which="both",direction=direction if direction in ("out","in","inout") else "out",
                       width=axiswidth,labelsize=fs,colors=color)
        label=getattr(ax,"set_"+k+"label")(_string(meta.get(k+"label")),color=color,
                         fontsize=_n(meta.get(k+"labelsize",meta.get("labelfontsize")),fs/scale)*scale)
        if font: label.set_fontfamily(font)
        if not polar:
            for side in (("top","bottom") if k=="x" else ("left","right")):
                ax.spines[side].set_color(color)
        for text in getattr(ax,"get_"+k+"ticklabels")():
            if font: text.set_fontfamily(font)
            text.set_parse_math(False)
            if k+"rotation" in meta:text.set_rotation(_n(meta[k+"rotation"],0,-360,360))
    for spine in ax.spines.values(): spine.set_linewidth(axiswidth)
    title=ax.set_title(_string(meta.get("title")),fontsize=_n(meta.get("titlefontsize"),fs/scale)*scale,
                       fontweight="bold" if meta.get("titlefontweight")=="bold" else "normal")
    if font: title.set_fontfamily(font)
    if not _on(meta.get("visible"),True): ax.set_axis_off()


def _draw(ax,s,x,y):
    kind=s["kind"]
    c=_color(s.get("color"),"#3D405B")
    ls=_STYLES.get(s.get("linestyle","-"),"-")
    mk=_MARKERS.get(str(s.get("marker") or "none"),"")
    ms=_n(s.get("markersize"),5,.01,100)
    lw=_n(s.get("width"),1,.01,100)
    alpha=_n(s.get("alpha",s.get("facealpha")),1,0,1)
    face=_color(s.get("markerfacecolor"),"none")
    edge=_color(s.get("markeredgecolor"),c)
    if kind=="scatter":
        face=_color(s.get("markerfacecolor",s.get("facecolor")),c)
        face=to_rgba(face,_n(s.get("markerfacealpha"),alpha,0,1))
        edge=to_rgba(edge,_n(s.get("markeredgealpha"),alpha,0,1))
        handle=ax.scatter(x,y,s=s.get("sampleMarkerArea",ms**2),marker=mk or "o",
                          facecolors=face,edgecolors=edge,linewidths=lw)
        if (mk or "o") in {"+","x",".","*","_","|"}:
            handle.set_color(c if c!="none" else edge)
    elif kind=="patch":
        fc=_color(s.get("facecolor"),c); ec=_color(s.get("edgecolor"),"none")
        if len(x)>=3:
            points=np.column_stack((x,y))
        else: points=np.empty((0,2))
        handle=Polygon(points,closed=True,facecolor=fc,edgecolor=ec,alpha=alpha,linewidth=lw,linestyle=ls or "none")
        ax.add_patch(handle)
    else:
        args={"linewidth":lw,"color":c,"linestyle":ls,"marker":mk,"markersize":ms,
              "markeredgecolor":edge,"markerfacecolor":face,"alpha":alpha}
        if kind in {"stair","stairs"}: args["drawstyle"]="steps-post"
        handle,=ax.plot(x,y,**args)
    handle.set_visible(_on(s.get("visible"),True))
    return handle


def _text(owner,t,scale,defaultfs,font,fig=None):
    if not _on(t.get("visible"), True) or not t.get("text"): return
    xy=_bounds([t.get("x"),t.get("y")],2)
    if xy is None: return
    units=str(t.get("units") or "data").lower()
    if owner is fig:
        trans=fig.transFigure
    else:
        trans=owner.transAxes if units in ("normalized","axes") else owner.transData
    ha=str(t.get("halign","left")).lower(); va=str(t.get("valign","center")).lower()
    va={"cap":"top","middle":"center"}.get(va,va)
    text=owner.text(*xy,_string(t["text"]),transform=trans,
                    fontsize=_n(t.get("fontsize"),defaultfs)*scale,color=_color(t.get("color"),"#303030"),
                    rotation=_n(t.get("rotation"),0,-360,360),ha=ha if ha in ("left","right","center") else "left",
                    va=va if va in ("top","center","bottom","baseline") else "center",clip_on=False,
                    fontweight="bold" if t.get("fontweight")=="bold" else "normal")
    if font: text.set_fontfamily(font)
    text.set_parse_math(False)


def _fit_single_axis_labels(fig):
    """Inset only overflowing sides of an imported standalone Cartesian axis."""
    if len(fig.axes)!=1:
        return
    ax=fig.axes[0]
    if ax.name!="rectilinear" or not ax.axison:
        return
    width,height=fig.canvas.get_width_height()
    metrics=RendererAgg(1,1,fig.dpi)
    gutter=max(2.,fig.dpi/72.)  # one physical point for antialiasing
    for _ in range(3):
        # Ignore annotations and figure-coordinate legends: their original
        # positions are intentional. Measure the title, both rulings and labels.
        bounds=ax.get_tightbbox(metrics,bbox_extra_artists=[])
        if bounds is None:
            return
        left=gutter-bounds.x0 if bounds.x0<0 else 0.
        bottom=gutter-bounds.y0 if bounds.y0<0 else 0.
        right=bounds.x1-width+gutter if bounds.x1>width else 0.
        top=bounds.y1-height+gutter if bounds.y1>height else 0.
        if not any((left,bottom,right,top)):
            return
        x,y,w,h=ax.get_position(original=True).bounds
        w2=w-(left+right)/width
        h2=h-(bottom+top)/height
        # A text label wider than the canvas cannot be fixed by consuming
        # the entire data area. Avoid collapsing the source axes in that case.
        if w2<=0 or h2<=0:
            return
        ax.set_position((x+left/width,y+bottom/height,w2,h2))


def build_scene(spec,columns,preview=False):
    """Return (Matplotlib Figure, dpi), matching renderer._build's private API."""
    from renderer import _dimensions
    style=spec.get("style") or {}; scene=spec.get("scene")
    if not isinstance(scene,dict) or not scene.get("axes"): raise ValueError("缺少原图版式。")
    w,h,dpi=_dimensions(style,preview)
    fig=Figure(figsize=(w,h),dpi=dpi,facecolor=_color(scene.get("background"),"white"))
    FigureCanvasAgg(fig)
    basefs=_n(scene.get("baseFontSize"),9)
    scale=_n(style.get("fontSize"),basefs,3,80)/basefs
    font=style.get("font")
    xx,yy,runs=_values(columns); ids=set()
    entries=[]; legends=[]
    for j,a in enumerate(scene["axes"]):
        if not isinstance(a,dict): raise ValueError("原图坐标轴定义无效。")
        default=[.14,.12+.78*(len(scene["axes"])-1-j)/len(scene["axes"]),.77,.70/len(scene["axes"])]
        ax=fig.add_axes(_pos(a.get("position"),default),projection="polar" if a.get("kind")=="polar" else None)
        for s in a.get("series",[]):
            sid=s["key"];ids.add(sid)
            ii=np.asarray(runs.get(sid,[]),dtype=int)
            handle=_draw(ax,s,xx[ii],yy[ii])
            entries.append((a["id"],s,handle))
        _format_axis(ax,a,basefs,scale,font)
        for t in a.get("texts",[]): _text(ax,t,scale,basefs,font,fig)
        if a.get("legend"):
            legends.append((a["id"],a["legend"]))
    if set(runs)-ids:
        raise ValueError("部分行的 series_id 不属于原图系列；请恢复系列 ID，或切换为普通图型。")
    for t in scene.get("texts",[]): _text(fig,t,scale,basefs,font,fig)
    for l in _list(scene.get("legends") or scene.get("legend")):
        if l: legends.append((l.get("axisid",l.get("axis")),l))
    if not legends:
        selected=[s for _,s,_ in entries if _on(s.get("showlegend"))]
        if selected: legends=[(None,{})]
    # Resolve explicit native legend order where available (including only a
    # subset). The UI can hide/rename without editing the original series names.
    legend_entries=[]
    for aid,lg in legends:
        if not _on(lg.get("visible"),True): continue
        pool=[e for e in entries if aid is None or str(e[0])==str(aid)]
        labels=_seq(lg.get("labels",lg.get("names",lg.get("strings"))))
        native_ids=_seq(lg.get("seriesids",lg.get("ids")))
        by_id={str(e[1]["id"]):e for e in pool}
        by_name=defaultdict(deque)
        for e in pool: by_name[e[1]["label"]].append(e)
        allowed=[e for e in pool if _on(e[1].get("showlegend"),bool(e[1].get("name")))]
        matched=[]
        if native_ids and all(str(i) in by_id for i in native_ids):
            matched=[by_id[str(i)] for i in native_ids]
        elif labels and all(str(n) in by_name and len(by_name[str(n)])>=c for n,c in Counter(labels).items()):
            matched=[by_name[str(n)].popleft() for n in labels]
        else: matched=allowed
        legend_entries.append((lg,[(e[2],_string(labels[i]) if i<len(labels) else e[1]["label"])
                                   for i,e in enumerate(matched)]))
    flat=[name for _,es in legend_entries for _,name in es]
    freq,seen,used=Counter(flat),Counter(),set(flat)
    keys=[]
    for name in flat:
        seen[name]+=1
        key=name if freq[name]==1 else f"{name} [{seen[name]}]"
        while freq[name]>1 and key in used: key+="*"
        used.add(key);keys.append(key)
    aliases=style.get("legendAliases",{}); hidden=set(style.get("legendHidden",[]))
    display=[aliases.get(k) or n for k,n in zip(keys,flat)]
    visible=[i for i,k in enumerate(keys) if k not in hidden and _on(style.get("legend"),True)]
    fig.sciplot_legend_names=keys;fig.sciplot_legend_display_names=display;fig.sciplot_legend_visible_indices=visible
    vis=set(visible);i=0
    for lg,els in legend_entries:
        handles=[];names=[]
        for hdl,_ in els:
            if i in vis: handles.append(hdl);names.append(display[i])
            i+=1
        if not handles: continue
        pos=_pos(lg.get("position"),None)
        ncols=max(1,min(len(names),int(_n(lg.get("numcolumns",lg.get("ncolumns",lg.get("columns"))),
                    len(names) if lg.get("orientation")=="horizontal" else 1,1,256))))
        kwargs={"ncols":ncols,"frameon":_on(lg.get("box")),"fontsize":_n(lg.get("fontsize"),basefs)*scale,
                "borderaxespad":0,"borderpad":.16,"labelspacing":.25,"columnspacing":.65,
                "handlelength":1.7,"handletextpad":.35}
        if pos:
            kwargs.update(loc="center",bbox_to_anchor=(pos[0]+pos[2]/2,pos[1]+pos[3]/2),
                          bbox_transform=fig.transFigure)
        else: kwargs["loc"]="upper right"
        legend=fig.legend(handles,names,**kwargs)
        for t in legend.get_texts():
            t.set_parse_math(False)
            if font: t.set_fontfamily(font)
            t.set_color(_color(lg.get("textcolor"),"#212121"))
        if pos:
            # Layout-managed MATLAB legends sometimes record a center or width
            # outside the canvas. Measure the actual font and keep the rendered
            # legend in the figure instead of clipping its first/last series.
            metrics=RendererAgg(1,1,dpi)
            width,height=fig.get_size_inches()*dpi
            gutter=max(2.,dpi/72.)
            bounds=legend.get_window_extent(metrics)
            if bounds.width>width-2*gutter:
                factor=(width-2*gutter)/bounds.width*.985
                for t in legend.get_texts(): t.set_fontsize(max(3,t.get_fontsize()*factor))
                bounds=legend.get_window_extent(metrics)
            dx=max(0,gutter-bounds.x0)-max(0,bounds.x1-width+gutter)
            dy=max(0,gutter-bounds.y0)-max(0,bounds.y1-height+gutter)
            if dx or dy:
                legend.set_bbox_to_anchor((pos[0]+pos[2]/2+dx/width,pos[1]+pos[3]/2+dy/height),
                                          transform=fig.transFigure)
    _fit_single_axis_labels(fig)
    return fig,dpi
