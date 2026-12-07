from .reader import render


def test_whole_falls_back_identically_and_can_expand_to_exact_original():
    pages = {0: dict(title="One", text="left " * 80 + "center " * 80 + "right " * 80),
             1: dict(title="Two", text="other " * 90)}
    coords = [(0, 0, 40), (0, 400, 450), (0, 965, 980), (1, 0, 100)]
    order = [1, 3, 2, 0]
    args = (pages, coords, order, [0, 0, 0, 1])
    small = render(*args, 50, "whole")
    near = render(*args, 50, "near")
    assert (small["expanded"], small["blocks"], small["tokens"]) == (False, near["blocks"], near["tokens"])
    assert near["blocks"][1][0] == (0, 965, 980)
    big = render(*args, 400, "whole")
    assert big["expanded"] and big["blocks"] == [[(0, 0, len(pages[0]["text"]))], [(1, 0, 100)]]
    assert big["tokens"] <= 400


def test_neighbor_never_crosses_files_and_all_arms_handle_empty_sources():
    pages = {0: dict(title="A", text="first"), 1: dict(title="B", text="second")}
    args = (pages, [(0, 0, 5), (1, 0, 6)], [0, 1], [0, 1], 100)
    assert render(*args, "near")["blocks"] == render(*args, "flat")["blocks"]
    for arm in ("flat", "near", "whole"):
        assert render({}, [], [], [], 100, arm)["tokens"] == 0
