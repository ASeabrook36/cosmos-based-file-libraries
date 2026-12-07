import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from demo.library_transfer.worksurface.reserve import sha
from .evaluate import typed_match
from .typed_eval import check


class TransferEvaluator(unittest.TestCase):
    def test_composite_needs_the_file_and_the_value(self):
        self.assertTrue(typed_match("A.xlsx; 9.0", {"file":"A.xlsx","value":9}, "string"))
        self.assertFalse(typed_match("A.xlsx; 9.0", 9, "string"))
        self.assertFalse(typed_match("A.xlsx; 9.0", {"file":"A.xlsx","value":10}, "string"))

    def test_raw_grid_replay_rejects_a_partial_count_and_changed_source(self):
        raw=b"Department,Expenses\nOne,31\nTwo,22\n"
        row={"path":"task_001/table.csv","sha256":sha(raw),"source_id":"original"}
        proof={"source":"original","revision":sha(raw),"operation":"sum","headerRow":1,"firstRow":2,
               "lastRow":3,"rows":2,"column":"Expenses"}
        proposal={"answer":53,"sourceIds":["original"],"proof":proof}
        with TemporaryDirectory() as temp, patch("demo.library_transfer.workspace_transfer.typed_eval.reserve.CACHE",Path(temp)):
            path=Path(temp)/"input/test"/row["path"];path.parent.mkdir(parents=True);path.write_bytes(raw)
            self.assertEqual(check("test",proposal,{"original":row})["status"],"verified")
            proof["lastRow"]=2
            self.assertEqual(check("test",proposal,{"original":row})["status"],"revision_only")
            path.write_bytes(raw+b"Three,1\n")
            self.assertEqual(check("test",proposal,{"original":row})["status"],"revision_mismatch")
