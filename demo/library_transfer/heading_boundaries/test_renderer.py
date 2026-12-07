from demo.library_transfer.claim_evidence import heading_only, reader
from demo.library_transfer.claim_heading_transfer.run import OriginalHeadings
from demo.library_transfer.claim_transfer.project import Binding
from demo.library_transfer.heading_boundaries.renderer import package, retains, runs


def source():
    text = "# Discounts\n## Seniors\nApplicants must be at least 65.\n## Children\nApplicants must be under 16."
    b = Binding("d", "Eligibility", text)
    for h in ["Discounts", "Seniors", "Children"]:
        p = text.index(h)
        b.add(p, p + len(h), "section", "original agency DOM heading")
    ix = OriginalHeadings([b.build()], "Public40")
    return text, ix


def test_crossing_passage_suppresses_prefix_but_single_section_retains_it():
    s, ix = source()
    a = s.index("Applicants")
    blocks = [[[0, a, len(s)]]]
    p, _ = package(ix, blocks, 120, "oneSection")
    assert p.parts == heading_only.package(ix, blocks, 120, "original").parts
    groups = list(runs(ix, [reader.Span(*v) for v in blocks[0]]))
    assert len(groups) == 2
    b = s.index("Applicants", a + 1)
    single = [[[0, b, len(s)]]]
    q, _ = package(ix, single, 120, "oneSection")
    assert q.parts[0] == "[S1] Eligibility\nDiscounts\nChildren\nApplicants must be under 16."


def test_local_policy_splits_the_two_scopes_and_safe_mode_retains_all_body():
    s, ix = source()
    orig = [[[0, s.index("Applicants"), len(s)]]]
    p, _ = package(ix, orig, 180, "localCitations")
    assert len(p.parts) == 2 and "Seniors" in p.parts[0] and "Seniors" not in p.parts[1]
    assert "Children" in p.parts[1] and retains(p, orig)
    tight = heading_only.package(ix, orig, 180, "original").used
    safe, fallback = package(ix, orig, tight, "retainAllBody")
    assert fallback and retains(safe, orig)
