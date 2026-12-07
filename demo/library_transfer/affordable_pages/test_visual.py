"""Keep numeric and multi-answer proxy matches tied to the original evidence."""
from unittest import TestCase
from demo.library_transfer.affordable_pages.visual import contains,found,normalized,substantive


class Evidence(TestCase):
    def test_whole_numeric_answer(self):
        self.assertTrue(contains(normalized("The figure is −14.20%."),"-14.20%"))
        for t in ("314", "14.20", "-14", "14%", "$1,014"):
            self.assertFalse(contains(normalized(t),"14"),t)
        self.assertTrue(contains(normalized("On page 14."),"14"))

    def test_sufficient_list_and_alternative(self):
        a=[["area 4","Edinburgh"],["the correct code"]]
        self.assertTrue(found(a,["zone at area 4","edinburgh meeting"]))
        self.assertFalse(found(a,["zone at area 4"]))
        self.assertFalse(found([[]],["wrong"]))
        self.assertTrue(found(a,["the correct code"]))

    def test_exclude_trivial_literals(self):
        self.assertFalse(substantive("1"))
        self.assertFalse(substantive("yes"))
        self.assertTrue(substantive("155"))
