"""Challenge the independent provenance checker with syntactically valid but misleading search packets."""

from contextlib import closing
from copy import deepcopy

import pytest

from demo.inline_reference.audit import FIXTURE, OrdinaryLibrary, Originals, check_search
from demo.inline_reference.reader import Library


def test_attachment_checker_refuses_a_source_scoped_to_another_directory():
    ledger = Originals()
    ref = ledger.links["locksmith-tab"]
    args = {"query": ref["source"]["quote"][:200]}
    with closing(OrdinaryLibrary(FIXTURE / "corpus")) as original, closing(Library(FIXTURE / "corpus")) as enriched:
        # Scope to the referring manual to place the entry exclusively in automatic evidence.
        args["scope"] = next(
            n.id for n in original.nodes.values() if n.kind == "document" and n.doc.name == ref["source"]["document"]
        )
        raw = original.session("follow").call("search", args)
        packet = enriched.session("inline").call("search", args)
    checked = check_search(ledger, raw, packet, set(), {ref["id"]})
    assert any(r["links"] == [ref["id"]] and r["result"] == "attached" for r in checked)

    forged = deepcopy(packet)
    assert " → Hinge Directory / Q7" in forged["view"]
    forged["view"] = forged["view"].replace(" → Hinge Directory / Q7", " → Sleeve Directory / Q7", 1)
    with pytest.raises(AssertionError):
        check_search(ledger, raw, forged, set(), {ref["id"]})

    # Even the right entry must not be billed or attributed twice after it already reached the session.
    with pytest.raises(AssertionError):
        check_search(ledger, raw, packet, ledger.packet_lines(packet), {ref["id"]})
