import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from figbridge import _scene
from readers import read_source
from renderer import KINDS


def figure_cases():
    table=read_source({"sample":True})
    for kind in sorted(KINDS):
        s={"kind":kind,"x":"x","y":"z","group":"group","style":{"dpi":96,"font":"Arial"}}
        if kind in {"line3d","scatter3d","heatmap","surface3d"}:
            s.update(x="x",y="y",z="z")
        if kind in {"heatmap","surface3d"}:
            s["group"]=""
        if kind=="multi":
            s["y2"]="y2"
        if kind=="multiX":
            s={"kind":"multiX","x":"time_s","x2":"distance_m","y":"pressure_kPa","group":"series",
               "style":{"xlabel":"Time (s)","x2label":r"$d_2$ (m)","title":r"$P^2$",
                        "textInterpreter":"mathtext","xMin":0,"xMax":4,"x2Min":10,"x2Max":1000,
                        "x2Log":True,"reverseY":True}}
            yield kind,s,{"time_s":[1,3,2,4],"distance_m":[10,100,50,500],
                          "pressure_kPa":[2,4,5,7],"series":["group_A","group_A","group_B","group_B"]}
            continue
        if kind=="radar":
            s["y"]="y"
        yield kind,s,table
    yield "radarpoints",{"kind":"radar","x":"x","y":"y","group":"group","style":{"radarMode":"points"}},table


class FigureBridge(unittest.TestCase):
    def test_log_minor_labels_and_no_internal_tex(self):
        with tempfile.TemporaryFile() as f:
            p=_scene({"kind":"log","x":"x","y":"y","style":{"yMin":1,"yMax":7}},
                     {"x":[0,1,2],"y":[1,3,7]},f)
            self.assertTrue({1.,2.,3.,4.,6.}.issubset(p["y"]["ticks"]))
            self.assertTrue(all("mathdefault" not in text and "$" not in text for text in p["y"]["labels"]))

    def test_multi_x_legend_and_axes(self):
        item=next(i for i in figure_cases() if i[0]=="multiX")
        with tempfile.TemporaryFile() as f:
            p=_scene(*item[1:],f)
            self.assertEqual(p["x"]["limits"],[0.,4.])
            self.assertEqual(p["x2"]["limits"],[10.,1000.])
            self.assertEqual(p["x2"]["scale"],"log")
            self.assertEqual(p["x2"]["interpreter"],"latex")
            self.assertEqual(p["y"]["interpreter"],"none")
            self.assertEqual([p["objects"][i-1]["side"] for i in p["legendIds"]],[1,2,1,2])

    def test_all_chart_types_have_geometry(self):
        for name,spec,columns in figure_cases():
            with self.subTest(name=name),tempfile.TemporaryFile() as f:
                p=_scene(spec,columns,f)
                self.assertGreater(len(p["objects"]),0)
                self.assertEqual(len(p["legendIds"]),len(p["legendNames"]))
                json.dumps(p,allow_nan=False)

    def test_cdf_is_stair_not_diagonal(self):
        with tempfile.TemporaryFile() as f:
            p=_scene({"kind":"cdf","x":"v","style":{}},{"v":[1,1,3]},f)
            o=p["objects"][0]
            def read_vec(d):
                n=d["shape"][0]
                f.seek(d["offset"])
                return struct.unpack("<"+"d"*n,f.read(n*8))
            x,y=read_vec(o["x"]),read_vec(o["y"])
            self.assertTrue(all(x[i]==x[i+1] or y[i]==y[i+1] for i in range(len(x)-1)))

    @unittest.skipUnless(os.environ.get("SCIPLOT_MATLAB_TEST")=="1", "requires MATLAB and explicit integration opt-in")
    def test_matlab_openfig_all(self):
        """Full native writer and openfig round trip, using one local MATLAB process."""
        with tempfile.TemporaryDirectory(prefix="sciplot-verify-") as tmp:
            dirs=[]
            for name,spec,columns in figure_cases():
                folder=Path(tmp)/name
                folder.mkdir()
                with (folder/"arrays.bin").open("wb") as f:
                    p=_scene(spec,columns,f)
                (folder/"scene.json").write_text(json.dumps(p,ensure_ascii=False,allow_nan=False),encoding="utf-8")
                dirs.append(folder)
            env=os.environ.copy()
            env.update(SCIPLOT_MATLAB_HELPERS=str(Path(__file__).resolve().parent),SCIPLOT_FIG_WORK=tmp)
            command=("addpath(getenv('SCIPLOT_MATLAB_HELPERS')); "
                     "r=getenv('SCIPLOT_FIG_WORK'); ds=dir(r); failed=false; "
                     "for k=1:numel(ds), n=ds(k).name; if ds(k).isdir && ~startsWith(n,'.'), "
                     "disp(n); try, sciplot_write_fig(fullfile(r,n)); catch ex, failed=true; "
                     "disp(getReport(ex,'extended','hyperlinks','off')); end; end; end; assert(~failed); "
                     "q=load(fullfile(r,'line','result.fig'),'-mat','sciplot_series_v1'); "
                     "assert(numel(q.sciplot_series_v1)==8); assert(isequal(size(q.sciplot_series_v1(1).x),[41 1])); "
                     "f=openfig(fullfile(r,'multiX','result.fig'),'new','invisible'); "
                     "a=findobj(f,'Tag','SciPlotBottomX'); b=findobj(f,'Tag','SciPlotTopX'); "
                     "assert(isscalar(a)&&isscalar(b)&&strcmp(a.XAxisLocation,'bottom')&&strcmp(b.XAxisLocation,'top')); "
                     "assert(isequal(a.XLim,[0 4])&&isequal(b.XLim,[10 1000])&&strcmp(b.XScale,'log')); "
                     "assert(strcmp(a.YDir,'reverse')&&strcmp(b.YDir,'reverse')&&isequal(a.YLim,b.YLim)); "
                     "assert(norm(a.Position-b.Position)<1e-8); "
                     "assert(strcmp(b.XLabel.Interpreter,'latex') && strcmp(b.XLabel.String,'$d_2$ (m)')); "
                     "assert(strcmp(a.Title.Interpreter,'latex') && strcmp(a.YLabel.Interpreter,'none')); "
                     "la=findobj(a,'Tag','SciPlot:line'); lb=findobj(b,'Tag','SciPlot:line'); "
                     "assert(numel(la)==2 && numel(lb)==2); "
                     "assert(isequal(sort([la.XData]),[1 2 3 4]) && isequal(sort([lb.XData]),[10 50 100 500])); "
                     "assert(isequal(sort([la.YData]),[2 4 5 7]) && isequal(sort([la.YData]),sort([lb.YData]))); "
                     "lg=findobj(f,'Type','legend'); assert(numel(lg.String)==4 && strcmp(lg.Interpreter,'none')); "
                     "assert(~any(contains(string(b.XTickLabel),'mathdefault'))); "
                     "a.YLim=[-3 15]; assert(isequal(b.YLim,a.YLim)); b.XLim=[20 600]; assert(isequal(a.XLim,[0 4])); close(f);")
            args=[shutil.which("matlab")]
            if os.name=="nt":
                args.append("-wait")
            args.extend(["-noFigureWindows","-batch",command])
            process=subprocess.run(args,cwd=tempfile.gettempdir(),env=env,capture_output=True,timeout=240)
            msg=process.stdout+process.stderr
            try:
                msg=msg.decode("utf-8")
            except UnicodeDecodeError:
                msg=msg.decode("gb18030",errors="replace")
            self.assertEqual(process.returncode,0,msg)
            self.assertTrue(all((d/"result.fig").stat().st_size>1000 for d in dirs))
            from legacyfig import read_fig_series
            expected=read_source({"sample":True})
            for kind in ("line","scatter"):
                cols=read_fig_series(Path(tmp)/kind/"result.fig")
                self.assertEqual(cols["x"],expected["x"])
                self.assertEqual(cols["y"],expected["z"])
                self.assertEqual(cols["series"],expected["group"])


if __name__=="__main__":
    unittest.main()
