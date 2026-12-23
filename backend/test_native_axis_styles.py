"""Native, editable FIG export for filtered legends and independent axis colors."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from figbridge import _scene

DATA={"x":[1,2,3,4],"x2":[10,20,30,40],"y":[5,6,7,8],"y2":[.1,.2,.3,.4],"g":["A","A","B","B"]}
RED="#c43f33"
BLUE="#0a68cd"
TEAL="#127b67"
COLORS={"xColor":RED,"yColor":TEAL,"x2Color":BLUE,"y2Color":BLUE}

def chart(kind,style):
    return {"kind":kind,"x":"x","y":"y","x2":"x2","y2":"y2","group":"g","style":style}

def partial(kind):
    # The duplicate display text deliberately cannot identify which handle should be hidden.
    names=["A · x","A · x2","B · x","B · x2"] if kind=="multiX" else ["A · y","A · y2","B · y","B · y2"]
    return chart(kind,{**COLORS,"legendHidden":[names[1],names[2]],"legendAliases":{name:"Same" for name in names}})


class NativeAxisStyles(unittest.TestCase):
    def test_filters_only_legend_ids(self):
        for kind in ("multiX","multi"):
            with self.subTest(kind=kind),io.BytesIO() as base,io.BytesIO() as colored:
                a=_scene(chart(kind,{}),DATA,base)
                b=_scene(partial(kind),DATA,colored)
                self.assertEqual(a["objects"],b["objects"])
                self.assertEqual(base.getvalue(),colored.getvalue())
                self.assertEqual(b["allLegendNames"],["Same"]*4)
                self.assertEqual(b["legendIds"],[a["legendIds"][0],a["legendIds"][3]])
                self.assertEqual(b["legendNames"],["Same","Same"])
                self.assertNotIn("color",a["x"])
                self.assertEqual(b["x"]["color"],RED)
                self.assertEqual(b["x2" if kind=="multiX" else "y2"]["color"],BLUE)
        with io.BytesIO() as f:
            hidden=_scene(chart("line",{"legendHidden":["A","B"]}),DATA,f)
            self.assertEqual(hidden["legendIds"],[])
            self.assertEqual(hidden["allLegendNames"],["A","B"])
            self.assertEqual(len(hidden["objects"]),2)

    @unittest.skipUnless(os.environ.get("SCIPLOT_MATLAB_TEST")=="1","requires MATLAB opt-in")
    def test_openfig_ruler_and_legend_objects(self):
        with tempfile.TemporaryDirectory(prefix="sciplot-axisstyle-") as tmp:
            root=Path(tmp)
            scenes=[("x",partial("multiX")),("y",partial("multi")),
                    ("plainX",chart("multiX",{})),("plainY",chart("multi",{})),
                    ("justTop",chart("multiX",{"x2Color":BLUE})),
                    ("hidden",chart("line",{"legendHidden":["A","B"]})),
                    ("polar",chart("radar",{"radarMode":"points",**COLORS})),
                    ("xyz",{**chart("line3d",COLORS),"z":"x2"})]
            for name,spec in scenes:
                sub=root/name; sub.mkdir()
                with (sub/"arrays.bin").open("wb") as f:
                    p=_scene(spec,DATA,f)
                (sub/"scene.json").write_text(json.dumps(p,ensure_ascii=False),encoding="utf-8")
            script="\n".join([
                "addpath(getenv('SCIPLOT_MATLAB_HELPERS'));r=getenv('SCIPLOT_FIG_WORK');",
                "cases={'x','y','plainX','plainY','justTop','hidden','polar','xyz'};",
                "for k=1:numel(cases),sciplot_write_fig(fullfile(r,cases{k}));end;",
                "read=@(n)openfig(fullfile(r,n,'result.fig'),'new','invisible');",
                "red=[196 63 51]/255;green=[18 123 103]/255;blue=[10 104 205]/255;",
                "eq=@(a,b)isequal(size(a),size(b)) && norm(double(a)-double(b))<1e-8;",
                "f=read('x');a=findobj(f,'Tag','SciPlotBottomX');b=findobj(f,'Tag','SciPlotTopX');",
                "j=read('plainX');p=findobj(j,'Tag','SciPlotBottomX');",
                "assert(eq(a.XColor,red)&&eq(a.XLabel.Color,red)&&eq(a.YColor,green)&&eq(b.XColor,blue)&&eq(b.XLabel.Color,blue));",
                "assert(eq(a.GridColor,p.GridColor)&&eq(a.MinorGridColor,p.MinorGridColor));",
                "both=findobj(f,'Tag','SciPlot:line');assert(numel(both)==4 && all(strcmp({both.Visible},'on')) && all(strcmp({both.DisplayName},'Same')));",
                "leg=findobj(f,'Type','legend');assert(isequal(cellstr(leg.String(:)),{'Same';'Same'}));",
                "xl=sort(arrayfun(@(l)min(l.XData),leg.PlotChildren));assert(isequal(xl(:)',[1 30]));",
                "m=findobj(a,'Tag','SciPlot:line');lm=m(arrayfun(@(h)isequal(h.XData,[1 2]),m));assert(isequal(lm.YData,[5 6]));",
                "s=read('justTop');aa=findobj(s,'Tag','SciPlotBottomX');bb=findobj(s,'Tag','SciPlotTopX');",
                "assert(eq(bb.XColor,blue)&&eq(aa.XColor,p.XColor)&&eq(aa.YColor,p.YColor));close(s);close(f);close(j);",
                "f=read('y');j=read('plainY');a=findobj(f,'Type','axes');p=findobj(j,'Type','axes');",
                "assert(eq(a.XColor,red)&&eq(a.YAxis(1).Color,green)&&eq(a.YAxis(2).Color,blue));",
                "yyaxis(a,'right');assert(eq(a.YLabel.Color,blue));yyaxis(a,'left');assert(eq(a.YLabel.Color,green));",
                "assert(eq(a.GridColor,p.GridColor)&&eq(a.MinorGridColor,p.MinorGridColor));",
                "leg=findobj(f,'Type','legend');assert(numel(leg.PlotChildren)==2);",
                "ys=sort(arrayfun(@(l)min(l.YData),leg.PlotChildren));assert(eq(ys(:)',[.3 5]));close(f);close(j);",
                "f=read('hidden');assert(isempty(findobj(f,'Type','legend')));",
                "q=findobj(f,'Tag','SciPlot:line');assert(numel(q)==2 && all(strcmp({q.Visible},'on')));",
                "assert(isequal(sort({q.DisplayName}),{'A','B'}));close(f);",
                "f=read('polar');a=findobj(f,'Type','polaraxes');assert(eq(a.ThetaColor,red)&&eq(a.RColor,green));close(f);",
                "f=read('xyz');a=findobj(f,'Type','axes');assert(eq(a.XColor,red)&&eq(a.YColor,green));",
                "assert(numel(findobj(f,'Tag','SciPlot:line'))==2);close(f);disp('FIG_AXIS_LEGEND_OK');",
            ])
            (root/"verify_sciplot_axes.m").write_text(script,encoding="utf-8")
            cmd="addpath(getenv('SCIPLOT_FIG_WORK'));verify_sciplot_axes;"
            exe=shutil.which("matlab"); self.assertIsNotNone(exe)
            args=[exe]+(["-wait"] if os.name=="nt" else [])+["-noFigureWindows","-batch",cmd]
            env={**os.environ,"SCIPLOT_MATLAB_HELPERS":str(Path(__file__).resolve().parent),"SCIPLOT_FIG_WORK":tmp}
            r=subprocess.run(args,env=env,cwd=tempfile.gettempdir(),capture_output=True,timeout=240)
            raw=r.stdout+r.stderr
            try:
                msg=raw.decode("utf-8")
            except UnicodeDecodeError:
                msg=raw.decode("gb18030",errors="replace")
            self.assertEqual(r.returncode,0,msg)
            self.assertIn("FIG_AXIS_LEGEND_OK",msg)


if __name__=="__main__":
    unittest.main()
