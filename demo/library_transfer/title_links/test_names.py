from demo.library_transfer.title_links.reader import Names


def test_longest_unique_title_and_scoped_variants():
    n = Names({"a": "River Plain", "b": "River", "c": "Elmer (poet)", "d": "Elmer (film)"})
    assert n.match("River Plain; River. Elmer and Elmer (poet)") == ["a", "b", "c"]
    assert n.match("Riverboat") == []
    assert n.match("Elmer") == []


def test_natural_punctuation_and_duplicate_mentions():
    names = Names({"1": "North–End Plant", "2": "The"})
    assert names.match("North-End Plant and the NORTH END PLANT") == ["1"]
