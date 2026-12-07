import unittest

from .evaluate import bounds, includes, source_opportunity, source_requirements, visible_digest


class SourceScoring(unittest.TestCase):
    def test_path_includes_both_files_but_never_other_scenario(self):
        docs = [{"title": n} for n in ("task_012/a.txt", "task_012/b.txt", "task_013/a.txt")]
        task = {"source":{"task_id":"12"}, "gold_evidence":[
            {"surface":"graph", "graph_path":["task_12","uses","t12::a.txt","supplies","t12::b.txt"]}]}
        registry = {"edges":{("task_12","uses","t12::a.txt"),("t12::a.txt","supplies","t12::b.txt")}}
        ids, valid, _ = source_requirements(task,registry,docs)
        self.assertEqual(ids,[0,1])
        self.assertTrue(valid)
        task["gold_evidence"][0]["verified_complete_set"] = ["a.txt","missing.txt"]
        self.assertFalse(source_requirements(task,registry,docs)[1])

    def test_separate_visible_ranges_cannot_fabricate_missing_words(self):
        docs = [{"title":"native.txt","text":"alpha MISSING omega"}]
        shown = bounds([[[0,0,5]],[[0,14,19]]],docs)
        self.assertFalse(includes((0,0,19),shown))
        self.assertTrue(includes((0,14,19),shown))
        self.assertEqual(len(visible_digest([[[0,0,5]]],docs)),64)

    def test_answer_literal_is_in_the_original_annotated_passage(self):
        docs = [{"title":"case.txt","text":"The final state is complete retirement."}]
        task = {"source":{"task_id":"1"},"required_surfaces":["rag"],"gold_evidence":[{}],
                "question":"What is the final state?","gold_answer":"complete retirement","answer_type":"string"}
        rag = [(0,docs[0]["text"])]
        quotes, literals = source_opportunity(task,rag,[0],True,docs)
        self.assertTrue(quotes and literals)
        task["question"] += " Is it complete retirement?"
        self.assertFalse(source_opportunity(task,rag,[0],True,docs)[1])
        docs[0]["status"] = "opaque"
        self.assertEqual(source_opportunity(task,rag,[0],True,docs),([],[]))


if __name__ == "__main__":
    unittest.main()
