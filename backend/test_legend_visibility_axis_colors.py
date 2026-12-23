"""Ruler and legend styling must never select, recolor, or delete measurements."""
import copy
import io
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from matplotlib.colors import to_hex
from matplotlib.image import imread

from renderer import _build, render

DATA = {"t":[1,2,3,4], "p":[200,300,400,500], "d":[4,2,8,3], "z":[7,9,12,15], "g":["A","A","B","B"]}
COLORS = {"xColor":"#005599", "x2Color":"#bb2266", "yColor":"#008844", "y2Color":"#996600"}
SVG = "{http://www.w3.org/2000/svg}"


def chart(kind, **sty):
    return {"kind":kind,"x":"t","x2":"p","y":"d","y2":"p","z":"z","group":"g",
            "style":{"width":14,"height":9,"dpi":110,"minorGrid":True,**sty}}


class LegendVisibilityAxisColors(unittest.TestCase):
    def test_grouped_dual_axes_select_legend_not_data(self):
        for kind in ("multi","multiX"):
            with self.subTest(kind=kind):
                a,_=_build(chart(kind),DATA)
                try:
                    keys=a.sciplot_legend_names
                    opts={**COLORS,"legendHidden":[keys[1],keys[2]],"legendAliases":{k:"same name" for k in keys}}
                    b,_=_build(chart(kind,**opts),DATA)
                    try:
                        b.canvas.draw()
                        self.assertEqual(b.sciplot_legend_names,keys)
                        self.assertEqual(b.sciplot_legend_visible_indices,[0,3])
                        self.assertEqual(b.sciplot_legend_display_names,["same name"]*4)
                        self.assertEqual([s.get_text() for s in b.axes[0].get_legend().get_texts()],["same name"]*2)
                        for original,modified in zip(a.axes,b.axes):
                            self.assertEqual(len(original.lines),len(modified.lines))
                            for p,q in zip(original.lines,modified.lines):
                                self.assertEqual(p.get_color(),q.get_color());self.assertTrue(q.get_visible())
                                np.testing.assert_array_equal(p.get_xydata(),q.get_xydata())
                        owner=b.axes[0];tw=b.axes[1]
                        rulers=[(owner.xaxis,'bottom','xColor'),(owner.yaxis,'left','yColor')]
                        rulers.append((tw.xaxis,'top','x2Color') if kind=="multiX" else (tw.yaxis,'right','y2Color'))
                        for axis,side,key in rulers:
                            color=COLORS[key]
                            self.assertEqual(to_hex(axis.label.get_color()),color)
                            self.assertEqual(to_hex(axis.get_offset_text().get_color()),color)
                            for tick in [*axis.get_major_ticks(),*axis.get_minor_ticks()]:
                                for mark in [tick.tick1line,tick.tick2line]:
                                    self.assertEqual(to_hex(mark.get_markeredgecolor()),color)
                                for label in [tick.label1,tick.label2]:
                                    self.assertEqual(to_hex(label.get_color()),color)
                                self.assertNotEqual(to_hex(tick.gridline.get_color()),color)
                            for frame in b.axes:
                                self.assertEqual(to_hex(frame.spines[side].get_edgecolor()),color)
                    finally:b.clear()
                finally:a.clear()

    def test_same_field_on_both_axes_and_global_toggles(self):
        spec={"kind":"multiX","x":"t","x2":"t","y":"d","style":{}}
        f,_=_build(spec,DATA)
        keys=list(f.sciplot_legend_names);f.clear()
        self.assertEqual(keys,["t [1]","t [2]"])
        for sty,indices in [({"legendHidden":[keys[0]],"legendAliases":{keys[1]:"Shown"}},[1]),
                            ({"legendHidden":keys},[]),({"legend":False},[])]:
            f,_=_build({**spec,"style":sty},DATA)
            try:
                self.assertEqual(f.sciplot_legend_visible_indices,indices)
                self.assertEqual(f.sciplot_legend_names,keys)
                self.assertEqual(sum(len(ax.lines) for ax in f.axes),2)
                legend=f.axes[0].get_legend()
                if not indices:self.assertIsNone(legend)
                else:self.assertEqual([t.get_text() for t in legend.get_texts()],["Shown"])
            finally:f.clear()

    def test_3d_radar_colorbar_and_default_colors(self):
        for k in ("line3d","scatter3d","surface3d","radar","heatmap"):
            with self.subTest(k=k):
                d=DATA
                spec=chart(k,**COLORS)
                if k in ("surface3d","heatmap"):
                    d={"t":[0,1,0,1],"d":[0,0,1,1],"z":[.1,3,6,1]}
                    spec.pop("group")
                elif k=="radar":
                    spec.pop("group")
                f,_=_build(spec,d)
                try:
                    f.canvas.draw()
                    ax=f.axes[0]
                    self.assertEqual(to_hex(ax.xaxis.label.get_color()),COLORS["xColor"])
                    self.assertEqual(to_hex(ax.yaxis.label.get_color()),COLORS["yColor"])
                    if ax.name=="3d":
                        self.assertEqual(to_hex(ax.xaxis.line.get_color()),COLORS["xColor"])
                        self.assertEqual(to_hex(ax.yaxis.line.get_color()),COLORS["yColor"])
                        self.assertNotIn(to_hex(ax.zaxis.line.get_color()),COLORS.values())
                    if ax.name=="polar":self.assertEqual(to_hex(ax.spines["polar"].get_edgecolor()),COLORS["xColor"])
                    if len(f.axes)>1:self.assertNotIn(to_hex(f.axes[1].yaxis.label.get_color()),COLORS.values())
                finally:f.clear()
        for cfg in (chart("line"),chart("line",xColor=None,yColor="")):
            f,_=_build(cfg,DATA)
            try:
                self.assertEqual(to_hex(f.axes[0].xaxis.label.get_color()),"#000000")
                self.assertEqual(to_hex(f.axes[0].spines["left"].get_edgecolor()),"#000000")
            finally:f.clear()

    def test_export_files_contain_colors_and_only_requested_legend_entries(self):
        spec=chart("multiX",**COLORS,legendHidden=["A · t"],legendAliases={"A · t":"Hidden_Test","B · p":"Shown_Test"})
        before=copy.deepcopy(spec)
        with io.BytesIO() as png:
            render(spec,DATA,png,"png");png.seek(0)
            pixels=np.rint(imread(png,format="png")[:,:,:3]*255).astype(int)
            for color in [COLORS[k] for k in ("xColor","yColor","x2Color")]:
                rgb=[int(color[i:i+2],16) for i in (1,3,5)]
                self.assertGreater(np.count_nonzero(np.all(pixels==rgb,axis=-1)),20)
        with io.BytesIO() as svg:
            meta=render(spec,DATA,svg,"svg")
            self.assertEqual(meta["legendNames"],["A · t","A · p","B · t","B · p"])
            root=ET.fromstring(svg.getvalue())
            labels=[e.text for e in root.iter(SVG+"text")]
            self.assertIn("Shown_Test",labels);self.assertNotIn("Hidden_Test",labels)
            for color in [COLORS[k] for k in ("xColor","yColor","x2Color")]:
                self.assertIn(color,svg.getvalue().decode())
        with io.BytesIO() as pdf:
            render(spec,DATA,pdf,"pdf")
            self.assertTrue(pdf.getvalue().startswith(b"%PDF"))
            try:import pymupdf
            except ImportError:pass
            else:
                with pymupdf.open(stream=pdf.getvalue(),filetype="pdf") as doc:
                    spans=[s for b in doc[0].get_text("dict")["blocks"] if "lines" in b for l in b["lines"] for s in l["spans"]]
                    seen={s["color"] for s in spans}
                    texts="".join(s["text"] for s in spans)
                    self.assertIn("Shown_Test",texts);self.assertNotIn("Hidden_Test",texts)
                    for key in ("xColor","yColor","x2Color"):self.assertIn(int(COLORS[key][1:],16),seen)
        self.assertEqual(spec,before)


if __name__=="__main__":
    unittest.main()
