from demo.library_transfer.eval.append_finance import audit_packet, coverage
from demo.library_transfer.eval.append_outcomes import citations


def test_complete_header_requires_entire_matching_physical_line():
    files = {"a.md": ["2019 | 2018", "A | 3 | 5"]}

    def source(n, lo, hi):
        return {
            "document": "a.md",
            "start_line": n,
            "end_line": n,
            "start_char": lo,
            "end_char": hi,
            "text": files["a.md"][n - 1][lo:hi],
        }

    rows = {("a.md", 2): ((1,), (1,))}
    partial = [source(1, 0, 4), source(1, 6, 11), source(2, 0, 9)]
    assert coverage(partial, files)[1] == {("a.md", 2)}
    assert not audit_packet({"sources": partial}, rows, files)["a.md", 2]["contextComplete"]
    assert audit_packet({"sources": partial + [source(1, 4, 6)]}, rows, files)["a.md", 2]["contextComplete"]


def test_cited_rows_require_known_file_and_unambiguous_basename():
    docs = {"a/t.md", "b/t.md", "u.md"}
    answer = "See [t.md:L1], [a/t.md:L2–L5] and `u.md`:L6. [missing.md:L3] and [u.md:L9-L7] do not qualify."
    assert dict(citations(answer, docs)) == {"a/t.md": [(2, 5)], "u.md": [(6, 6)]}
