import copy
import unittest
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations import calculate, tables
from demo.library_transfer.reader.engine import tokens


class Calculation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.libs = [study.read(tables.OUT/p/"table"/"sources.json") for p in "AB"]

    def test_every_original_table_and_revision(self):
        for lib in self.libs:
            for src in lib:
                with self.subTest(table=src["id"]):
                    output, proof = calculate.execute(src, {"op":"countRows"})
                    self.assertTrue(output.startswith("[C] "),output)
                    self.assertEqual(int(proof["answer"][0]),len(src["rows"]))
                    self.assertTrue(calculate.verify(src,proof))
                    self.assertLessEqual(tokens(output),700)
                    corrupt = dict(src,revision="0"*64)
                    self.assertFalse(calculate.verify(corrupt,proof))

    def test_stale_cells_and_malformed_plan(self):
        for lib in self.libs:
            src = lib[0]
            for plan in ({"op":"countRows","column":1},{"op":"countRows","filters":[{"column":True,"operator":"eq","value":"7"}]}):
                self.assertFalse(calculate.execute(src,plan)[1]["ok"])
            changed = copy.deepcopy(src)
            changed["rows"][0][0] = "changed cell"
            self.assertFalse(calculate.execute(changed,{"op":"countRows"})[1]["ok"])

    def test_numeric_string_and_null_predicates(self):
        src = next(v for v in self.libs[1] if any(type(r[0]) is int for r in v["rows"]))
        want = next(r[0] for r in src["rows"] if type(r[0]) is int)
        for f,expected in (({"column":0,"operator":"eq","value":str(want)},sum(r[0]==want for r in src["rows"])),
                           ({"column":0,"operator":"isNull","value":""},sum(r[0] is None for r in src["rows"]))):
            output, proof = calculate.execute(src,{"op":"countRows","filters":[f]})
            self.assertEqual(proof["answer"],[expected],output)
        self.assertFalse(calculate.execute(src,{"op":"lookup","column":0})[1]["ok"])
