"""Source-integrity and structural cases for the offline HTML consumer."""

import codecs
import hashlib

import pytest

from demo.library_transfer.linked_tables.html_ingest import HTMLLibrary, StaleSourceError


def put(root, name, contents):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents.encode() if isinstance(contents, str) else contents)
    return path


def test_cell_and_prose_links_identify_exact_original_section(tmp_path):
    target = put(
        tmp_path,
        "Policies/Service levels.html",
        """<title>Policy</title>
<main><p>The quote before the rule.</p>
<h2 id="Threshold A">Threshold A</h2>
<p>Ten units are required.</p><h3>Exception</h3><p>Two during winter.</p>
<h2>History</h2><p>This historical version is unrelated.</p></main>""",
    )
    href = "../Policies/Service%20levels.html#Threshold%20A"
    anchor = f'<a href="{href}">written <em>rule</em></a>'
    path = put(
        tmp_path,
        "nested/guide.html",
        f"""<title>Rates &amp; rules</title>
<p>Résumé: see {anchor}.</p>
<table><thead><tr><th scope=col>Tier</th><th scope=col>Rule</th></tr></thead>
<tbody><tr><td>Tier &amp; Café</td><td>{anchor}</td></tr></tbody></table>""",
    )
    lib = HTMLLibrary(tmp_path)
    assert lib.documents["nested/guide.html"].title == "Rates & rules"
    by_kind = {lib.units[e.source_id].kind: e for e in lib.links}
    assert by_kind.keys() == {"prose", "row"}
    row, prose = by_kind["row"], by_kind["prose"]
    assert prose.cell_id is prose.row_id is None
    assert row.source_id == row.row_id
    assert lib.open(row.row_id)["text"] == "Tier & Café | written rule"
    assert [lib.units[h].text for h in lib.units[row.cell_id].headers] == ["Rule"]
    assert [lib.units[h].text for h in lib.units[row.row_id].headers] == ["Tier", "Rule"]
    for edge in (row, prose):
        assert edge.status == "resolved"
        assert path.read_bytes()[edge.start_byte : edge.end_byte] == anchor.encode()
        got = lib.open_link(edge.id)
        assert got["anchor_html"] == anchor
        assert got["source"]["revision"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert (
            target.read_bytes()[edge.target_start_byte : edge.target_end_byte]
            == b'<h2 id="Threshold A">Threshold A</h2>'
        )
        assert got["destination"]["kind"] == "fragment"
        assert [v["text"] for v in got["targets"]] == [
            "Threshold A",
            "Ten units are required.",
            "Exception",
            "Two during winter.",
        ]
        assert all(
            target.read_bytes()[v["start_byte"] : v["end_byte"]].decode() == v["raw_html"] for v in got["targets"]
        )
    assert lib.open(row.row_id)["start_line"] == 4
    assert lib.open(prose.source_id)["end_line"] == 2
    assert HTMLLibrary(tmp_path).links == lib.links


def test_target_paths_file_links_and_explicit_fallbacks(tmp_path):
    put(tmp_path, "left/item.html", '<p id="a">Left</p><p id="repeated">one</p><p id="repeated">two</p>')
    put(tmp_path, "right/item.html", '<h2 id="a">Right</h2><p>Right hand continuation.</p>')
    put(tmp_path, "folder/index.htm", "<p>Index page</p>")
    put(tmp_path, "index.html", "<p>Home</p>")
    hrefs = [
        "left/item.html#a",
        "right/item.html#a",
        "right/item.html",
        "folder/",
        "./",
        "missing.html",
        "left/item.html#no",
        "left/item.html#repeated",
        "https://example.test/x",
        "//example.test",
        "../outside.html",
        "left/item.html?rev=7",
        "a%ad.html",
        "file:///etc/emacs",
        "/%2e%2e",
    ]
    put(tmp_path, "start.html", "<p>" + " ".join(f'<a href="{h}">same label</a>' for h in hrefs) + "</p>")
    lib = HTMLLibrary(tmp_path)
    edges = {e.href: e for e in lib.links}
    assert [lib.units[i].text for i in edges[hrefs[0]].target_ids] == ["Left"]
    assert [lib.units[i].text for i in edges[hrefs[1]].target_ids] == ["Right", "Right hand continuation."]
    assert edges[hrefs[2]].target_kind == "document"
    assert len(edges[hrefs[2]].target_ids) == 2
    assert edges["folder/"].target_document == "folder/index.htm"
    assert edges["./"].target_document == "index.html"
    for href, reason in zip(
        hrefs[5:],
        [
            "missing_file",
            "missing_fragment",
            "ambiguous_fragment",
            "external",
            "external",
            "outside_library",
            "query_dependent",
            "invalid_url",
            "external",
            "absolute_path",
        ],
        strict=True,
    ):
        assert edges[href].reason == reason
        assert not edges[href].target_ids
        assert edges[href].status == ("ambiguous" if reason.startswith("ambiguous") else "unavailable")


def test_prose_named_anchor_and_plain_text_around_tables(tmp_path):
    put(
        tmp_path,
        "a.html",
        """<body>Introduction <a href="#one">jump</a>.
<table><tr><th>Field</th></tr><tr><td>7</td></tr></table>
Ending prose. <p>About <a name=one>unusual</a> topics.</p>
<p hidden><a href="bad">Secret</a></p><script>fake link.</script>
<a name=two></a><h2>Second</h2><p>Further <span id="inline">notes.</span></p>
<a href="#two">see second</a> or <a href="#inline">inline</a></body>""",
    )
    lib = HTMLLibrary(tmp_path)
    assert {e.href for e in lib.links} == {"#one", "#two", "#inline"}
    edges = {e.href: e for e in lib.links}
    assert "Introduction jump." == lib.units[edges["#one"].source_id].text
    assert [lib.units[i].text for i in edges["#one"].target_ids] == ["About unusual topics."]
    assert [lib.units[i].text for i in edges["#inline"].target_ids] == ["Further notes."]
    assert lib.units[edges["#two"].target_ids[0]].text == "Second"
    assert any(u.text == "Ending prose." for u in lib.prose)
    assert not any("Secret" in u.text or "fake link" in u.text for u in lib.prose)


def test_optional_closes_spans_independent_nested_tables_and_explicit_headers(tmp_path):
    put(
        tmp_path,
        "grid.html",
        """<table><thead><tr><th rowspan=2>Region<th colspan=2>Years
<tr><th id=x>2024<th id=y>2025<tbody><tr><th scope=row>West<td headers="x">4<td>5
<tr><th scope=row>East<td headers="unknown">6<td>7</table>
<table><tr><th>Outer<th>Value<tr><td>Combined<td>
<table><tr><th>Nested<th>Mark<tr><td>A<td><a href="#entry">B</a></table> outer end</table>
<p id=entry>Definition.</p>""",
    )
    lib = HTMLLibrary(tmp_path)
    cells = {u.text: u for u in lib.units.values() if u.kind == "cell"}

    def headers(value):
        return [lib.units[i].text for i in cells[value].headers]

    assert headers("4") == ["2024"]
    assert headers("5") == ["Years", "2025", "West"]
    assert headers("7") == ["Years", "2025", "East"]
    assert cells["6"].header_status == "unavailable"
    assert headers("outer end") == ["Value"]
    assert headers("B") == ["Mark"]
    assert lib.units[lib.links[0].source_id].text == "A | B"
    assert lib.open(cells["4"].id)["raw_html"] == '<td headers="x">4'


def test_base_encoding_staleness_and_local_paths(tmp_path):
    root = tmp_path / "lib"
    target = put(root, "policy/café.html", codecs.BOM_UTF16_LE + '<p id="a">Côté est</p>'.encode("utf-16-le"))
    source = put(
        root, "guide/plan.htm", '<head><base href="../policy/"></head><p><a href="caf%C3%A9.html#a">Policy</a></p>'
    )
    put(
        root, "ext.html", '<base href="https://external.test/root/"><p><a href="policy/café.html">External base</a></p>'
    )
    outside = put(tmp_path, "outside.html", "<p>Outside</p>")
    (root / "elsewhere.html").symlink_to(outside)
    put(root, "other.html", '<p><a href="elsewhere.html">Elsewhere</a></p>')
    lib = HTMLLibrary(root)
    edges = {e.href: e for e in lib.links}
    assert edges["policy/café.html"].reason == "external_base"
    assert lib.skipped["elsewhere.html"] == "symlink_or_nonlocal"
    assert edges["elsewhere.html"].status == "unavailable"
    e = edges["caf%C3%A9.html#a"]
    u = lib.open_link(e.id)["targets"][0]
    assert u["text"] == "Côté est" and u["start_byte"] == 2
    original = target.read_bytes()
    target.write_text("<p>Changed</p>")
    with pytest.raises(StaleSourceError):
        lib.open_link(e.id)
    with pytest.raises(StaleSourceError):
        lib.open(u["id"])
    target.write_bytes(original)
    source.write_text("<p>Changed origin</p>")
    with pytest.raises(StaleSourceError):
        lib.open_link(e.id)


def test_zero_rowspan_labels_caption_and_one_verified_target(tmp_path):
    put(
        tmp_path,
        "table.html",
        """<table><caption>Sales schedules</caption><tbody>
    <tr><th rowspan=0>West</th><td>7</td></tr>
    <tr><td><a href="rules.html">winter</a></td></tr></tbody>
    <tbody><tr><th>East</th><td>10</td></tr></tbody></table>""",
    )
    put(tmp_path, "rules.html", '<a name="winter"></a> <p>Winter has two tiers.</p><p>Annual revision.</p>')
    put(tmp_path, "other.html", '<p><a href="rules.html#winter">Rules</a></p>')
    lib = HTMLLibrary(tmp_path)
    native = next(e for e in lib.links if e.cell_id)
    target = native.target_ids[0]
    got = lib.open_link(native.id, target)
    assert got["caption"]["raw_html"] == "<caption>Sales schedules</caption>"
    assert [u["text"] for u in got["cell_headers"]] == ["West"]
    assert [u["text"] for u in got["targets"]] == ["Winter has two tiers."]
    assert (
        lib.units[next(e for e in lib.links if e.href.endswith("#winter")).target_ids[0]].text
        == "Winter has two tiers."
    )
    east = next(u for u in lib.units.values() if u.text == "10")
    assert [lib.units[i].text for i in east.headers] == ["East"]
    with pytest.raises(ValueError):
        lib.open_link(native.id, native.source_id)
