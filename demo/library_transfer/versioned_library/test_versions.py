from . import materials, reader, routing


def doc(series, version):
    return dict(category="Harbor Manual", series=series, version=version, title=series, kind="docs")


def test_snapshot_filter_resolves_each_series_and_never_returns_a_future_change():
    docs = [
        doc("Part 1", "2020-01-01"),
        doc("Part 1", "2020-03-01"),
        doc("Part 1", "2020-04-01"),
        doc("Part 2", "2019-12-01"),
        doc("Part 2", "2020-04-01"),
    ]
    values = routing.dates("Which rate applied as of 1 March 2020?")
    groups = routing.version_groups(docs, range(5), values)
    assert groups == [{1, 3}]
    assert routing.in_requested_interval(docs, 0, 1, groups)
    assert not routing.in_requested_interval(docs, 1, 2, groups)
    assert not routing.in_requested_interval(docs, 3, 4, groups)
    assert routing.in_requested_interval(docs, 0, 1, [{0}, {2}])
    assert routing.in_requested_interval(docs, 1, 2, [{0}, {2}])


def test_version_identifier_preserves_two_digit_releases_and_original_source():
    docs = [doc("Chapter A", "v2.9"), doc("Chapter A", "v2.10")]
    assert materials.ordinal("2.10") > materials.ordinal("2.9")
    assert routing.version_groups(docs, [0, 1], routing.version_values("What changed in version 2.10?", docs)) == [{1}]
    before = "# Slots\n\nVersion: v2.9\n\nFloor A\nChoose 15 units\nFloor B\n"
    after = before.replace("v2.9", "v2.10").replace("15 units", "23 units")
    [(old, new)] = list(materials.edits(before, after))
    view = reader.pack(docs, [before, after], [(0, *old), (1, *new)])
    assert "Choose 15 units" in view["text"] and "Choose 23 units" in view["text"]
    assert "[p1]" in view["text"] and "[p2]" in view["text"]
    assert "2.10" in view["text"] and "2.9" in view["text"]
