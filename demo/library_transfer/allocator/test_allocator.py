import pytest

from demo.library_transfer.reader import Engine
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.reader.test_reader import TestEncoder

from .engine import CompactReader, compact_locations


def test_scoped_line_labels_remain_precise_and_retain_canonical_paths(tmp_path):
    d = tmp_path / "reports"
    d.mkdir()
    p = d / "a report with a long original name.md"
    p.write_text("# Capture\nNovember.\nExclude this.\nJanuary.\nOmit.\nFebruary.\n")
    e = Engine(tmp_path, TestEncoder())
    try:
        ids = e.by_doc[p.relative_to(tmp_path).as_posix()]
        v = e._pack([[ids[3]], [ids[1]], [ids[5]]], 900)
        c = compact_locations(v, e.lines)
        assert c["sources"] == v["sources"]
        assert c["tokens"] == tokens(c["text"]) < v["tokens"]
        assert "Exclude" not in c["text"] and "Omit" not in c["text"]
        assert c["text"].count(p.name) == 1
        assert c["text"].index("November") < c["text"].index("January")
        assert all(s["text"] in c["text"] for s in c["sources"])
    finally:
        e.close()


def test_disjoint_parts_of_one_line_do_not_reintroduce_unseen_text(tmp_path):
    p = tmp_path / "record.md"
    p.write_text("Four long words never in our extract. Many other words.\n")
    line = p.read_text().splitlines()[0]
    fragments = [(0, 4), (38, 42)]
    rows = [
        dict(document=p.name, start_line=1, end_line=1, start_char=a, end_char=b, text=line[a:b]) for a, b in fragments
    ]
    text = "\n\n".join(f"[{p.name}:L1-L1]\n{r['text']}" for r in rows)
    v = compact_locations(dict(text=text, tokens=tokens(text), sources=rows), {p.name: [line]})
    assert "never" not in v["text"]
    assert all(s["text"] in v["text"] for s in rows)


def test_compact_reader_retains_revision_and_budget_across_scopes(tmp_path):
    (tmp_path / "a.md").write_text(
        "# Evidence\n\n" + "\n\n".join(f"## Claim {i}\n\nClaim {i} applies during transit." for i in range(22))
    )
    (tmp_path / "b.md").write_text("# Another\n\n" + "Unused. " * 60)
    e = Engine(tmp_path, TestEncoder())
    try:
        view = CompactReader(e).packet("Which claim applies during transit?", 640, "a.md")
        assert view["availableUnits"] == 10
        assert 0 < view["tokens"] <= view["tokensBeforeCompactingLocations"] <= 640
        assert all(
            s["document"] == "a.md" and s["source_sha256"] == e.digests["a.md"] and s["text"] in view["text"]
            for s in view["sources"]
        )
        with pytest.raises(ValueError):
            CompactReader(e).packet("test", document="../outside.md")
    finally:
        e.close()
