from types import SimpleNamespace

from . import actions, guarded_choices, interactive_grade
from .operations import Catalog
from .test_operations import book


def menus():
    doc = book()
    lib = SimpleNamespace(docs=[doc], pick=lambda *_: None)
    cat = Catalog(lib.docs)
    packet = {"blocks": [[[0, 0, doc["text"].index("Winter")]]]}
    q = "In the Summer sheet how many rows have Station equal to Hill?"
    read, extended = [actions.decision_context(lib, cat, q, packet, typed) for typed in (False, True)]
    return doc, lib, cat, q, read, extended


def test_same_opening_and_source_bound_filtered_count():
    doc, lib, cat, q, read, extended = menus()
    assert read["source"] == extended["source"]
    assert read["sources"] == extended["sources"]
    assert extended["offers"][0]["worksheet"] == "Summer"
    plan = dict(action="calculate", hit=1, op="countRows", filterColumn=0, equals="Hill")
    assert actions.execute_action(lib, cat, read, plan, q) == ("", [], False)
    output, extra, valid = actions.execute_action(lib, cat, extended, plan, q)
    assert valid
    row = {
        "sources": extended["sources"] + extra,
        "answer": {"citations": ["[V1]"]},
        "visibleText": extended["view"] + "\n\n" + output,
    }
    evidence, files, verified = interactive_grade.passages(row, {doc["id"]: doc})
    assert verified and files == [doc["id"]]
    assert '"result":1' in evidence[0] and "Summer" in evidence[0]
    assert actions.tokens(row["visibleText"]) <= actions.CAP


def test_a_followup_keeps_existing_handles_and_menu_text_cannot_serve_as_evidence():
    doc, lib, cat, q, read, _ = menus()
    output, extra, valid = actions.execute_action(lib, cat, read, dict(action="whole", hit=1), q)
    assert valid and {s["citation"] for s in extra}.isdisjoint(s["citation"] for s in read["sources"])
    row = {
        "sources": read["sources"] + extra,
        "answer": {"citations": [extra[0]["citation"]]},
        "visibleText": read["view"] + "\n\n" + output,
    }
    blocks, files, verified = interactive_grade.passages(row, {doc["id"]: doc})
    assert verified and doc["text"] in blocks[0]
    assert files == [doc["id"]]
    row["visibleText"] = read["view"]
    assert interactive_grade.passages(row, {doc["id"]: doc}) == ([], [], False)


def test_decoder_allows_the_exact_offered_pairs_and_keeps_the_other_fields():
    original = actions.schema(True)
    offers = [dict(hit=1, actions=["nearby", "context"]), dict(hit=2, actions=["nearby", "calculate"])]
    branches = guarded_choices.bind(original, offers)["oneOf"]
    pairs = {(b["properties"]["action"]["const"], hit) for b in branches for hit in b["properties"]["hit"]["enum"]}
    assert pairs == {("finish", 0), ("nearby", 1), ("nearby", 2), ("context", 1), ("calculate", 2)}
    for branch in branches:
        assert branch["required"] == original["required"]
        for key, value in original["properties"].items():
            if key not in ("action", "hit"):
                assert branch["properties"][key] == value
