from demo.library_transfer.citation_handles.handles import Bindings, display, expand


def row(n, line, start=0, end=None):
    end = len(line) if end is None else end
    return dict(document="file.md", start_line=n, end_line=n, start_char=start, end_char=end, text=line[start:end])


def test_compound_citation_opens_only_complete_visible_original_ranges():
    text = ["The field valve uses schedule 7.", "An unrelated fact.", "Schedule 7 means every Friday."]
    lines = {"file.md": text}
    rows = [row(1, text[0]), row(3, text[2])]
    defs = [{"card": "c", "document": "file.md", "start_line": n, "end_line": n} for n in (1, 3)]
    bind = Bindings(defs)
    packet = {"sources": rows, "text": "\n".join(s["text"] for s in rows), "tokens": 25}
    single, simple = display(packet, lines)
    compound, joined = display(packet, lines, bind)
    assert single["sources"] == compound["sources"] == rows
    assert len(simple["targets"]) == 2 and joined["disjointGroups"] == 1
    cited = expand("Each Friday [S1]. [S99]", joined["targets"])
    assert "file.md:L1 chars" in cited and "file.md:L3 chars" in cited and "L2" not in cited
    assert "unrecognized citation S99" in cited
    clipped = [rows[0], row(3, text[2], end=10)]
    assert not bind.complete_groups(clipped, lines)
    unchanged, meta = display(packet, lines, bind, cap=1)
    assert unchanged == packet and meta["fallback"]
