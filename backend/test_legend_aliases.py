"""Legend aliases are presentation metadata, never a grouping or data edit."""
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from matplotlib.image import imread
from figbridge import _scene
from renderer import render

DEFAULT = ["site_A", "site_B"]
ALIASES = {"site_A":"Reference_A", "site_B":"Trial_B"}
TABLE = {"x":[0,1,2,0,1,2], "y":[1,2,4,4,3,1],
         "group":["site_A","site_A","site_A","site_B","site_B","site_B"]}


def spec(aliases):
    return {"kind":"line","x":"x","y":"y","group":"group","style":{
        "textInterpreter":"mathtext","legendAliases":aliases,"font":"Arial","dpi":100}}


class LegendAliases(unittest.TestCase):
    def test_alias_preserves_source_groups_native_geometry_and_default_keys(self):
        data=deepcopy(TABLE)
        original=deepcopy(data)
        with io.BytesIO() as raw,io.BytesIO() as changed:
            a=_scene(spec({}),data,raw)
            b=_scene(spec(ALIASES),data,changed)
            self.assertEqual(a["legendNames"],DEFAULT)
            self.assertEqual(b["legendNames"],list(ALIASES.values()))
            self.assertEqual(a["legendIds"],b["legendIds"])
            self.assertEqual(a["objects"],b["objects"])
            self.assertEqual(raw.getvalue(),changed.getvalue())
        self.assertEqual(data,original)
        for aliases,expected in [(ALIASES,list(ALIASES.values())),({},DEFAULT)]:
            with io.BytesIO() as svg:
                meta=render(spec(aliases),data,svg,"svg")
                self.assertEqual(meta["legendNames"],DEFAULT)
                root=ET.fromstring(svg.getvalue())
                text=["".join(t.itertext()) for t in root.iter("{http://www.w3.org/2000/svg}text")]
                self.assertTrue(all(label in text for label in expected))
                if aliases:
                    self.assertTrue(all(label not in text for label in DEFAULT))

    def test_repeated_field_on_two_axes_can_be_named_separately(self):
        chart={"kind":"multiX","x":"x","x2":"x","y":"y","style":{"legendAliases":{"x [1]":"Bottom","x [2]":"Top"}}}
        with io.BytesIO() as s:
            self.assertEqual(_scene(chart,TABLE,s)["legendNames"],["Bottom","Top"])

    def test_png_legends_visibly_change_and_restore(self):
        def pixels(aliases):
            with io.BytesIO() as f:
                render(spec(aliases),TABLE,f,"png")
                f.seek(0)
                return imread(f,format="png")
        base,changed,restored=pixels({}),pixels(ALIASES),pixels({})
        self.assertEqual(base.shape,changed.shape)
        self.assertTrue(np.any(base!=changed))
        np.testing.assert_array_equal(base,restored)

    @unittest.skipUnless(shutil.which("pdftotext"),"requires pdftotext")
    def test_pdf_aliases_are_literal_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            chart=Path(tmp)/"alias.pdf"
            render(spec(ALIASES),TABLE,str(chart),"pdf")
            text=subprocess.check_output(["pdftotext","-layout",str(chart),"-"]).decode("utf-8")
            self.assertTrue(all(name in text for name in ALIASES.values()))
            self.assertTrue(all(name not in text for name in DEFAULT))

    @unittest.skipUnless(os.environ.get("SCIPLOT_MATLAB_TEST")=="1","requires MATLAB opt-in")
    def test_native_alias_visible_editable_and_restored(self):
        with tempfile.TemporaryDirectory(prefix="sciplot-legend-") as tmp:
            for name,aliases in [("edited",ALIASES),("default",{})]:
                folder=Path(tmp)/name
                folder.mkdir()
                with (folder/"arrays.bin").open("wb") as f:
                    scene=_scene(spec(aliases),TABLE,f)
                (folder/"scene.json").write_text(json.dumps(scene,ensure_ascii=False,allow_nan=False),encoding="utf-8")
            command=("addpath(getenv('SCIPLOT_MATLAB_HELPERS')); root=getenv('SCIPLOT_FIG_WORK'); "
                     "for mode={'edited','default'}, m=mode{1}; work=fullfile(root,m); "
                     "sciplot_write_fig(work); f=openfig(fullfile(work,'result.fig'),'new'); "
                     "assert(strcmp(f.Visible,'on')); lg=findobj(f,'Type','legend'); "
                     "assert(isscalar(lg)&&strcmp(lg.Interpreter,'none')); "
                     "expected=string({'Reference_A','Trial_B'}); if strcmp(m,'default'), expected=string({'site_A','site_B'}); end; "
                     "assert(isequal(string(lg.String(:))',expected)); "
                     "for k=1:2, h=findobj(f,'Type','line','DisplayName',expected(k)); "
                     "assert(isscalar(h)&&isequal(h.XData,[0 1 2])); e={[1 2 4],[4 3 1]}; assert(isequal(h.YData,e{k})); end; "
                     "close(f); end;")
            matlab=shutil.which("matlab")
            self.assertIsNotNone(matlab)
            args=[matlab]+(["-wait"] if os.name=="nt" else [])+["-noFigureWindows","-batch",command]
            env={**os.environ,"SCIPLOT_MATLAB_HELPERS":str(Path(__file__).resolve().parent),"SCIPLOT_FIG_WORK":tmp}
            result=subprocess.run(args,env=env,cwd=tempfile.gettempdir(),capture_output=True,timeout=180)
            raw=result.stdout+result.stderr
            try:
                detail=raw.decode("utf-8")
            except UnicodeDecodeError:
                detail=raw.decode("gb18030",errors="replace")
            self.assertEqual(result.returncode,0,detail)


if __name__=="__main__":
    unittest.main()
