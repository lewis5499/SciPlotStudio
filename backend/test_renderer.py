import copy
import io
import struct
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from matplotlib.collections import QuadMesh
from matplotlib.dates import ConciseDateFormatter

from readers import read_source
from renderer import _build, render


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.cols = {"x": [2, 1, 3, 4], "y": [5, 7, 6, 9], "z": [1, 3, 2, 4],
                     "y2": [100, 90, 130, 110], "series": ["a", "a", "b", "b"]}
        self.style = {"width": 12.7, "height": 7.62, "dpi": 100, "font": "DejaVu Sans"}
        self.spec = {"x": "x", "y": "y", "z": "z", "y2": "y2", "style": self.style}

    def test_exports_file_signatures_physical_size_and_source_invariant(self):
        before = copy.deepcopy(self.cols)
        for fmt in ["png", "svg", "pdf"]:
            with self.subTest(fmt=fmt):
                out = io.BytesIO()
                render(dict(self.spec, kind="line"), self.cols, out, fmt)
                data = out.getvalue()
                if fmt == "png":
                    self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(struct.unpack(">II", data[16:24]), (500, 300))
                elif fmt == "svg":
                    root = ET.fromstring(data)
                    self.assertTrue(root.tag.endswith("svg"))
                    self.assertEqual(root.get("width"), "360pt")
                    self.assertIsNotNone(root.find(".//{*}text"))
                else:
                    self.assertTrue(data.startswith(b"%PDF-"))
        self.assertEqual(before, self.cols)

    def test_line_curve_groups_and_secondary_axis(self):
        fig, _ = _build(dict(self.spec, kind="line"), self.cols)
        np.testing.assert_equal(fig.axes[0].lines[0].get_xdata(), [2, 1, 3, 4])
        fig, _ = _build(dict(self.spec, kind="curve", group="series"), self.cols)
        ax = fig.axes[0]
        np.testing.assert_equal(ax.lines[0].get_xdata(), [1, 2])
        np.testing.assert_equal(ax.lines[0].get_ydata(), [7, 5])
        fig, _ = _build(dict(self.spec, kind="multi", group="series"), self.cols)
        self.assertEqual(len(fig.axes), 2)
        np.testing.assert_equal(fig.axes[1].lines[0].get_ydata(), [100, 90])
        self.assertEqual(len(fig.axes[0].get_legend().get_texts()), 4)

    def test_stair_cdf_repeated_values_common_domain(self):
        cols = {"x": [3, 3, 4, 9, None], "g": ["a", "a", "a", "b", "b"]}
        fig, _ = _build({"kind": "cdf", "x": "x", "group": "g"}, cols)
        a = fig.axes[0].lines[0]
        self.assertEqual(a.get_drawstyle(), "steps-post")
        np.testing.assert_allclose(a.get_ydata(), [0, 200/3, 100, 100])
        self.assertEqual(a.get_xdata()[-1], 9)

    def test_wide_table_y_columns_shared_axis_with_groups(self):
        for kind in ["line", "curve", "log", "scatter"]:
            fig, _ = _build(dict(self.spec, kind=kind, group="series", ys=["y", "y2", "y2"]), self.cols)
            ax = fig.axes[0]
            self.assertEqual(len(fig.axes), 1)
            self.assertEqual([v.get_text() for v in ax.get_legend().get_texts()],
                             ["a · y","a · y2","b · y","b · y2"])
            if kind == "curve":
                np.testing.assert_equal(ax.lines[1].get_ydata(), [90, 100])
            elif kind == "scatter":
                np.testing.assert_equal(ax.collections[1].get_offsets()[:, 1], [100, 90])
            else:
                np.testing.assert_equal(ax.lines[1].get_ydata(), [100, 90])

    def test_heatmap_grid_holes_and_duplicates(self):
        cols = {"x": ["b", "a", "b"], "y": [1, 1, 2], "z": [10, 20, 30]}
        fig, _ = _build(dict(self.spec, kind="heatmap"), cols)
        mesh = next(obj for obj in fig.axes[0].collections if isinstance(obj, QuadMesh))
        self.assertEqual(mesh.get_array().shape, (2, 2))
        self.assertTrue(np.ma.getmaskarray(mesh.get_array())[1, 1])
        self.assertEqual([x.get_text() for x in fig.axes[0].get_xticklabels()], ["b", "a"])
        cols["x"][1] = "b"
        with self.assertRaisesRegex(ValueError, "重复"):
            _build(dict(self.spec, kind="heatmap"), cols)

    def test_curve_date_and_missing_numeric_values(self):
        cols = {"x": ["2026-01-01", "2026-01-04", "2026-01-05"], "y": ["1", "", "3"]}
        fig, _ = _build(dict(self.spec, kind="line"), cols)
        ax = fig.axes[0]
        self.assertIsInstance(ax.xaxis.get_major_formatter(), ConciseDateFormatter)
        self.assertEqual(np.diff(ax.lines[0].get_xdata())[0], 3)
        self.assertTrue(np.isnan(ax.lines[0].get_ydata()[1]))

    def test_radar_requires_explicit_series_or_point_mode(self):
        data = {"x": ["A","B","C","A"], "y": [1,2,3,4]}
        with self.assertRaisesRegex(ValueError, "多个"):
            _build(dict(self.spec, kind="radar"), data)
        fig, _ = _build(dict(self.spec, kind="radar", style={"radarMode":"points"}), data)
        self.assertEqual(len(fig.axes[0].collections[0].get_offsets()), 4)
        fig, _ = _build(dict(self.spec, kind="radar"), {k:v[:3] for k,v in data.items()})
        np.testing.assert_equal(fig.axes[0].lines[0].get_ydata(), [1, 2, 3, 1])

    def test_styles_limits_and_guards(self):
        fig, _ = _build(dict(self.spec, kind="log", style={"reverseY": True}), self.cols)
        self.assertEqual(fig.axes[0].get_yscale(), "log")
        self.assertTrue(fig.axes[0].yaxis_inverted())
        with self.assertRaisesRegex(ValueError, "位图尺寸"):
            render(dict(self.spec, style={"width":100,"height":100,"dpi":1200}), self.cols, io.BytesIO(), "png")
        with self.assertRaisesRegex(ValueError, "步长"):
            _build(dict(self.spec, style={"xMin":0,"xMax":10,"xStep":1e-9}), self.cols)
        with self.assertRaisesRegex(ValueError, "正值"):
            _build(dict(self.spec, kind="log"), {"x":[1,2], "y":[0,-1]})

    def test_other_plot_types_render(self):
        for kind in ["scatter", "line3d", "scatter3d", "hist", "box", "surface3d"]:
            with self.subTest(kind=kind):
                cols = self.cols if kind != "surface3d" else {"x":[0,1,0,1], "y":[0,0,1,1],"z":[2,3,4,5]}
                out = io.BytesIO()
                render(dict(self.spec, kind=kind), cols, out, "png", preview=True)
                self.assertGreater(len(out.getvalue()), 2000)

    def test_log_category_sample_ticks_and_invisible_groups(self):
        cols = read_source({"sample":True})
        spec = {"kind":"log", "x":"group", "y":"y", "group":"group", "style":self.style}
        fig, _ = _build(spec, cols)
        fig.canvas.draw()
        ax = fig.axes[0]
        for j, line in enumerate(ax.lines):
            self.assertEqual(line.get_marker(), "o")
            np.testing.assert_equal(line.get_xdata(), np.full(41, j))
            np.testing.assert_equal(line.get_ydata(), np.full(41, j + 1))
        self.assertEqual(len(ax.lines), 8)
        stream = io.BytesIO()
        render(spec, cols, stream, "svg", preview=True)
        texts = [el.text for el in ET.fromstring(stream.getvalue()).iterfind(".//{*}text")]
        self.assertTrue({"1", "2", "4", "6"} <= set(texts), texts)
        self.assertNotIn("mathdefault", stream.getvalue().decode())
        spec = {**self.spec, "kind":"log"}
        fig, _ = _build(spec, {"x":[0,1,2,1], "y":[-1,2,0,2]})
        collapsed = fig.axes[0].lines[0]
        self.assertEqual(collapsed.get_marker(), "o")
        np.testing.assert_equal(collapsed.get_ydata(), [np.nan,2,np.nan,2])
        fig, _ = _build(spec, {"x":[0,1,2], "y":[1e-5,1e-4,1e-3]})
        fig.canvas.draw()
        self.assertIn("10⁻⁴", [t.get_text() for t in fig.axes[0].get_yticklabels()])

    def test_two_independent_x_axes_shared_y_grouped_exports(self):
        style = {**self.style, "xMin":0, "xMax":6, "xStep":2, "x2Min":80,
                 "x2Max":160, "x2Step":20, "reverseY":True,
                 "x2label":"Top (mm)", "xlabel":"Bottom (deg)"}
        spec = {**self.spec, "kind":"multiX", "x2":"y2", "group":"series", "style":style}
        fig, _ = _build(spec, self.cols)
        fig.canvas.draw()
        bottom, top = fig.axes
        self.assertTrue(bottom.get_shared_y_axes().joined(bottom, top))
        self.assertFalse(bottom.get_shared_x_axes().joined(bottom, top))
        np.testing.assert_equal(bottom.get_xlim(), (0,6))
        np.testing.assert_equal(top.get_xlim(), (80,160))
        np.testing.assert_equal(np.diff(top.get_xticks()), np.full(len(top.get_xticks())-1,20))
        self.assertEqual(top.get_xlabel(), "Top (mm)")
        self.assertTrue(top.yaxis_inverted())
        self.assertEqual(top.xaxis.get_ticks_position(), "top")
        self.assertEqual(bottom.xaxis.get_ticks_position(), "bottom")
        np.testing.assert_equal(top.lines[0].get_xdata(), [100,90])
        np.testing.assert_equal(top.lines[0].get_ydata(), bottom.lines[0].get_ydata())
        self.assertEqual([t.get_text() for t in bottom.get_legend().get_texts()],
                         ["a · x","a · y2","b · x","b · y2"])
        for fmt in ("png", "svg", "pdf"):
            stream = io.BytesIO()
            render(spec, self.cols, stream, fmt, preview=True)
            self.assertGreater(len(stream.getvalue()), 2000)

    def test_top_dates_categories_and_log_do_not_change_bottom(self):
        spec = {**self.spec, "kind":"multiX", "x2":"other"}
        for data, typ in [(["2026-12-01","2026-12-05","2026-12-06","2026-12-10"], "date"),
                          (["b","a","b","a"], "category")]:
            fig, _ = _build(spec, {**self.cols, "other":data})
            bottom, top = fig.axes
            self.assertEqual(bottom.get_xscale(), "linear")
            if typ == "date":
                self.assertIsInstance(top.xaxis.get_major_formatter(), ConciseDateFormatter)
            else:
                self.assertEqual([t.get_text() for t in top.get_xticklabels()], ["b","a"])
            with self.assertRaisesRegex(ValueError, "分类或日期"):
                _build({**spec, "style":{"x2Log":True}}, {**self.cols, "other":data})
        fig, _ = _build({**spec, "style":{"x2Log":True}}, {**self.cols, "other":[.01,.1,1,10]})
        self.assertEqual([a.get_xscale() for a in fig.axes], ["linear","log"])
        with self.assertRaisesRegex(ValueError, "正值"):
            _build({**spec, "style":{"x2Log":True}}, {**self.cols, "other":[0,-1,0,-1]})
        with self.assertRaisesRegex(ValueError, "第二 X"):
            _build(spec, {**self.cols, "other":[1,2,3]})

    def test_opt_in_math_only_for_user_authored_captions(self):
        raw = r"$\notacommand$"
        cols = {raw:[0,1], "y":[1,2], "g":[raw,raw]}
        spec = {"kind":"line","x":raw,"y":"y","group":"g","style":{
            **self.style,"title":r"Response $\alpha^2$","textInterpreter":"mathtext"}}
        fig, _ = _build(spec, cols)
        ax = fig.axes[0]
        self.assertTrue(ax.title.get_parse_math())
        self.assertFalse(ax.xaxis.label.get_parse_math())
        self.assertFalse(ax.get_legend().get_texts()[0].get_parse_math())
        for fmt in ("svg", "png", "pdf"):
            stream = io.BytesIO()
            render(spec, cols, stream, fmt)
            if fmt == "svg":
                etree = ET.fromstring(stream.getvalue())
                self.assertIn("α", "".join(etree.itertext()))
        spec["style"].update(xlabel=raw)
        with self.assertRaisesRegex(ValueError, "公式格式错误"):
            _build(spec, cols)
        spec["style"]["textInterpreter"] = "plain"
        render(spec, cols, io.BytesIO(), "svg")


if __name__ == "__main__":
    unittest.main()
