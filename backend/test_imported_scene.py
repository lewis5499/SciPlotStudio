import io
import json
import unittest
from copy import deepcopy
import numpy as np
from imported_scene import scene_table,build_scene
from tabledata import apply_edits,validate_table

def sample():
    return {"size_cm":[14,9],"axes":[
        {"id":"a","name":"Left","position":[.08,.17,.35,.72],"xlabel":"Time","ylim":[0,10],"ydir":"reverse",
         "series":[{"id":"s1","name":"Survey","kind":"line","x":[0,2,4],"y":[1,3,None],"showlegend":True}],
         "texts":[{"text":"A","x":.2,"y":.2,"units":"normalized"}]},
        {"id":"b","name":"Right","position":[.59,.17,.35,.72],"series":[
         {"id":"s2","name":"CDF","kind":"stairs","x":[0,1,4],"y":[0,55,100],"showlegend":True}]}],
        "legend":{"labels":["CDF","Survey"],"seriesIds":["s2","s1"],"position":[.32,.01,.4,.1],"numColumns":2}}

class ImportedSceneTests(unittest.TestCase):
    def test_single_axis_labels_fit_without_moving_far_sides(self):
        src={"size_cm":[8.6,8.0],"axes":[{"position":[.10,.08,.80,.80],
             "xlabel":"Repeatability error (mm/m)","ylabel":"Data percentage (%)",
             "ylim":[0,100],"series":[{"kind":"stairs","x":[0,1],"y":[0,100]}]}]}
        cols,spec=scene_table(src)
        for dpi,preview in ((150,False),(600,False),(600,True)):
            spec["style"].update(dpi=dpi,_previewLongEdge=1313)
            fig,_=build_scene(spec,cols,preview);fig.canvas.draw()
            ax=fig.axes[0];r=fig.canvas.get_renderer();width,height=fig.canvas.get_width_height()
            bb=ax.get_tightbbox(r,bbox_extra_artists=[])
            self.assertGreater(bb.x0,0);self.assertGreater(bb.y0,0)
            self.assertLess(bb.x1,width);self.assertLess(bb.y1,height)
            self.assertAlmostEqual(ax.get_position().x1,.90)
            self.assertAlmostEqual(ax.get_position().y1,.88)
            np.testing.assert_array_equal(ax.lines[0].get_ydata(),[0,100])

    def test_table_edits_layout_legends(self):
        scene=sample();before=deepcopy(scene); cols,spec=scene_table(scene)
        self.assertEqual(validate_table(cols),6)
        self.assertEqual(cols["axis"],["Left"]*3+["Right"]*3)
        self.assertNotIn("x",spec["scene"]["axes"][0]["series"][0])
        self.assertNotIn("y",spec["scene"]["axes"][0]["series"][0])
        self.assertEqual(scene,before)
        apply_edits(cols,[{"row":0,"column":"y","value":"7.5"}])
        spec["scene"]["axes"][0]["series"][0]["color"]="#001155"
        spec["scene"]["axes"][0]["xlabel"]="seconds"
        spec["style"].update(legendAliases={"CDF":"ECDF"},legendHidden=["Survey"])
        fig,_=build_scene(spec,cols,True); a,b=fig.axes
        self.assertEqual(a.lines[0].get_ydata()[0],7.5)
        self.assertTrue(np.isnan(a.lines[0].get_ydata()[2]))
        self.assertEqual(a.get_xlabel(),"seconds")
        self.assertEqual(a.lines[0].get_color(),"#001155")
        self.assertTrue(a.yaxis_inverted())
        self.assertEqual([t.get_text() for t in a.texts],["A"])
        self.assertEqual(b.lines[0].get_drawstyle(),"steps-post")
        self.assertEqual(fig.sciplot_legend_names,["CDF","Survey"])
        self.assertEqual([t.get_text() for t in fig.legends[0].get_texts()],["ECDF"])
        out=io.BytesIO();fig.savefig(out,format="png");self.assertGreater(len(out.getvalue()),1000)

    def test_polar_rad_angles_and_hidden_axes_artists(self):
        source={"axes":[{"kind":"cartesian","visible":False,"series":[
            {"kind":"patch","x":[0,1,0],"y":[0,0,1],"name":"","facecolor":"#eeeeee"}]},
            {"kind":"polar","thetaticks":[0,90,180,270],"rticks":[0,1,2],"rlim":[0,2],
             "thetaticklabels":["A","B","C","D"],"thetadir":"clockwise","thetazerolocation":"top",
             "series":[{"kind":"scatter","name":"P","x":[0,np.pi/2],"y":[1,1.5],"color":"#123456"}]}]}
        cols,spec=scene_table(source); fig,_=build_scene(spec,cols)
        self.assertEqual(len(fig.axes[0].patches),1);self.assertFalse(fig.axes[0].axison)
        a=fig.axes[1];self.assertEqual(a.name,"polar");self.assertEqual(a.get_theta_direction(),-1)
        np.testing.assert_allclose(a.get_xticks(),[0,np.pi/2,np.pi,1.5*np.pi])
        np.testing.assert_allclose(a.collections[0].get_offsets(),[[0,1],[np.pi/2,1.5]])
        self.assertEqual(a.get_theta_offset(),np.pi/2)

    def test_missing_ids_rejected(self):
        cols,spec=scene_table(sample());cols["series_id"][0]="missing"
        with self.assertRaisesRegex(ValueError,"series_id"): build_scene(spec,cols)
        del cols["x"]
        with self.assertRaisesRegex(ValueError,"x 列"): build_scene(spec,cols)

    def test_large_samples_not_in_metadata(self):
        scene=sample();s=scene["axes"][0]["series"][0]
        s.update(x=list(range(100000)),y=[12]*100000,sizedata=[16]*100000)
        cols,spec=scene_table(scene);self.assertEqual(len(cols["x"]),100003)
        self.assertLess(len(json.dumps(spec)),3500)

if __name__=="__main__":unittest.main()
