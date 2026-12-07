from demo.library_transfer.claim_evidence import heading_only, reader
from demo.library_transfer.claim_heading_transfer.run import OriginalHeadings
from demo.library_transfer.claim_transfer.project import Binding


def test_body_start_after_printed_new_heading_uses_correct_source_path():
    t = "# Scope\nBody A.\n## Effective date\nUse this date.\n# New subject\nBody B."
    b = Binding("policy", "Original page", t)
    for n in ["Scope", "Effective date", "New subject"]:
        a = t.index(n)
        b.add(a, a + len(n), "section", "original agency DOM heading")
    p = b.build()
    idx = OriginalHeadings([p], "Public40")
    for body, heads in [("Use this date.", ["Scope", "Effective date"]), ("Body B.", ["New subject"])]:
        lo = t.index(body)
        x = reader.Span(0, lo, lo + len(body))
        assert [t[s.start : s.end] for s in idx.context([x], "path", [])] == heads
        out = heading_only.package(idx, [[[0, lo, x.end]]], 160, "path")
        assert out.parts[0] == "[S1] Original page\n" + "\n".join(heads + [body])


def test_plain_text_source_has_identical_original_and_heading_packet():
    t = "No section header.\nUse this original sentence."
    p = Binding("plain", "Original page", t).build()
    idx = OriginalHeadings([p], "Public40")
    blk = [[[0, 0, len(t)]]]
    assert heading_only.package(idx, blk, 160, "original").parts == heading_only.package(idx, blk, 160, "path").parts
