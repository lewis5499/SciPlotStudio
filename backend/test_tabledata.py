"""Regression checks for data browsing, isolated edits and recoverable clearing."""
from pathlib import Path
import struct
import tempfile
import unittest
import worker


def edit(row, column, value):
    return {"row": row, "column": column, "value": value}


def call(op, **kw):
    return worker.dispatch({"op":op, **kw})


class WorksheetTests(unittest.TestCase):
    def setUp(self):
        call("clear")
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)

    def test_browse_all_and_bad_input_leaves_previous_table(self):
        info=call("load",source={"sample":True})
        self.assertEqual((len(info["rows"]),info["count"]),(30,328))
        parts=[call("tablePage",offset=i,limit=100) for i in (0,100,200,300)]
        self.assertEqual(sum(len(p["rows"]) for p in parts),328)
        self.assertEqual(parts[-1]["rows"][-1][0],10.)
        for offset,limit in [(-1,1),(329,20),(0,501),(1,False),(1.5,5)]:
            with self.assertRaises(ValueError):
                call("tablePage",offset=offset,limit=limit)
        self.assertEqual(call("tablePage",offset=328,limit=4)["rows"],[])
        with self.assertRaises(ValueError):
            call("load",source={"text":"a,b\n3,5"},edits=[edit(7,"b","1")])
        self.assertEqual(call("tablePage",offset=300,limit=100),parts[-1])

    def test_atomic_edits_missing_codes_and_plot_uses_updated_column(self):
        source=self.root/"measure.csv"
        orig=b"x,y,station\n0,1,001\n1,2,002\n2,3,003\n"
        source.write_bytes(orig)
        call("load",source={"path":str(source)})
        with self.assertRaises(ValueError):
            call("editCells",edits=[edit(1,"y","42"),edit(3,"y","77")])
        self.assertEqual(call("tablePage",offset=1,limit=1)["rows"],[[1,2,"002"]])
        edits=[edit(0,"y","1.25e3"),edit(1,"y",""),edit(0,"station","007"),edit(2,"station"," east A "),edit(2,"y","50")]
        call("editCells",edits=edits)
        expected=[[0,1250,"007"],[1,None,"002"],[2,50," east A "]]
        self.assertEqual(call("tablePage",offset=0,limit=5)["rows"],expected)
        # SVG exposes the stored observations, not the linked input's values.
        call("export",fmt="svg",spec={"kind":"line","x":"x","y":"y","style":{}},output=str(self.root/"plot.svg"))
        self.assertIn("1200",(self.root/"plot.svg").read_text(encoding="utf-8"))
        self.assertEqual(source.read_bytes(),orig)
        call("load",source={"path":str(source)},edits=edits)
        self.assertEqual(call("tablePage",offset=0,limit=5)["rows"],expected)

    def test_snapshot_uint64_missing_categories_and_raw_deleted(self):
        source=self.root/"raw.bin"
        n=4700
        with source.open("wb") as raw:
            for i in range(n):
                raw.write(struct.pack("<QQ",2**64-1-i,i))
        call("load",source={"path":str(source)},options={"binary":{"dtype":"uint64","names":["id","y"]}})
        self.assertEqual(call("tablePage",offset=0,limit=1)["rows"],[[str(2**64-1),0]])
        call("editCells",edits=[edit(n-1,"id",str(2**63+7)),edit(n-2,"y",""),edit(n-3,"y","组号 001")])
        snap=self.root/"backup.gz"
        call("saveTableSnapshot",path=str(snap))
        with self.assertRaises(FileExistsError):
            call("saveTableSnapshot",path=str(snap))
        source.unlink()  # test fixture only: restoration must not need its source
        call("clear")
        with self.assertRaises(ValueError):
            call("tablePage",offset=0,limit=1)
        call("loadTableSnapshot",path=str(snap))
        self.assertIsInstance(worker.columns["id"][-1],int)
        self.assertEqual(worker.columns["id"][-1],2**63+7)
        self.assertEqual(worker.columns["y"][-3:],["组号 001",None,n-1])
        bad=self.root/"truncated.gz"
        bad.write_bytes(snap.read_bytes()[:-11])
        with self.assertRaises((EOFError,ValueError,OSError)):
            call("loadTableSnapshot",path=str(bad))
        self.assertEqual(call("tablePage",offset=n-1,limit=1)["rows"],[[str(2**63+7),n-1]])

    def test_remove_fields_and_reopen_project_overlay(self):
        table={"text":"x,y,z\n1,2,3\n4,5,6"}
        call("load",source=table)
        for cols in [["absent"],["y","y"],["x","y","z"]]:
            with self.assertRaises(ValueError):
                call("removeColumns",columns=cols)
        self.assertEqual(call("removeColumns",columns=["y"])["columns"],["x","z"])
        changed=call("editCells",edits=[edit(1,"z","20")])
        self.assertEqual(call("load",source=table,removedColumns=["y"],edits=[edit(1,"z","20")]),changed)

    def test_consecutive_edits_roundtrip_and_literals(self):
        table={"text":"field\n0123"}
        call("load",source=table)
        for v in ("a","1","008","  测点 A ","2.5e2"):
            call("editCells",edits=[edit(0,"field",v)])
            current=worker.columns["field"][0]
            call("load",source=table,edits=[edit(0,"field",v)])
            self.assertEqual(type(worker.columns["field"][0]),type(current))
            self.assertEqual(worker.columns["field"][0],current)


if __name__=="__main__":
    unittest.main()
