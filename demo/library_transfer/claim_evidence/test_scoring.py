import pytest

from demo.library_transfer.claim_evidence.promotion import ORDINARY, paired, promotion
from demo.library_transfer.claim_evidence.score_packets import normalized_claim, sha_text, verify_packet
from demo.library_transfer.claim_evidence.scoring import aggregate, assess
from demo.library_transfer.reader.engine import tokens


def alt(*items):
    return {"content": [v[0] for v in items], "context": dict(items)}


def claim(*evidence, label="SUPPORTS"):
    return {"label": label, "evidence": list(evidence)}


def test_either_complete_original_alternative_qualifies():
    evidence = claim(alt(("A_sentence_1", ["A_title"])), alt(("B_cell_2_0_1", ["B_title", "B_header_cell_2_0_0"])))
    all_ids = {"A_sentence_1", "A_title", "B_cell_2_0_1", "B_title", "B_header_cell_2_0_0"}
    scored = assess(evidence, {"B_cell_2_0_1", "B_title", "B_header_cell_2_0_0"}, all_ids)
    assert scored["contextMatchingAlternatives"] == scored["contentMatchingAlternatives"] == [1]
    assert scored["contentComplete"] and scored["withContextComplete"]


def test_half_of_each_alternative_cannot_be_joined_across_annotators():
    evidence = claim(
        alt(("X_sentence_1", []), ("Y_item_0_4", [])), alt(("A_table_caption_1", []), ("B_sentence_0", []))
    )
    got = assess(
        evidence,
        {"X_sentence_1", "A_table_caption_1"},
        {"X_sentence_1", "Y_item_0_4", "A_table_caption_1", "B_sentence_0"},
    )
    assert not got["contentComplete"] and not got["withContextComplete"]
    assert got["bestContentFraction"] == 0.5


def test_credit_content_but_not_context_from_a_different_alternative():
    evidence = claim(alt(("A_cell_2_0_1", ["A_header_cell_2_0_0"])), alt(("B_sentence_0", ["B_title"])))
    seen = {"A_cell_2_0_1", "B_title"}
    got = assess(evidence, seen, seen | {"A_header_cell_2_0_0", "B_sentence_0"})
    assert got["contentMatchingAlternatives"] == [0] and got["contextMatchingAlternatives"] == []
    assert got["bestInterpretableContentFraction"] == 0


def test_shared_and_already_required_context_counts_once_with_real_identifier_suffixes():
    cell = "A_sentence_0_in_A_title_cell_0_2_1"
    h = "A_sentence_0_in_A_title_header_cell_0_0_1"
    section = "A_sentence_0_in_A_title_section_9"
    title = "A_sentence_0_in_A_title_title"
    evidence = claim(alt((cell, [section, h, title, h]), (h, [title, section])))
    all_ids = {cell, h, section, title}
    got = assess(evidence, all_ids - {section}, all_ids)
    a = got["alternatives"][0]
    assert a["fullRequired"] == 4 and a["contentComplete"] and not a["withContextComplete"]
    assert a["contextByType"]["header_cell"]["contentAndTypeComplete"]
    assert a["contextByType"]["title"]["contentAndTypeComplete"]
    assert not a["contextByType"]["section"]["contentAndTypeComplete"]
    assert got["bestWithContextFraction"] == 0.75 and got["bestInterpretableContentFraction"] == 0


def test_source_absence_separate_from_retrieval_failure_and_diagnostic_clipping():
    x = "A_cell_0_1_2"
    y = "A_header_cell_0_0_2"
    got = assess(claim(alt((x, [y, "A_title"]))), {"A_title"}, {x, "A_title"}, partial={x})
    assert got["contentRecoverable"] and not got["withContextRecoverable"]
    assert not got["contentComplete"] and got["partialElementCount"] == 1
    assert got["alternatives"][0]["clippedContent"] == [x]
    assert got["alternatives"][0]["absentFromCorpus"] == [y]
    with pytest.raises(ValueError, match="absent"):
        assess(claim(alt((x, []))), {x}, set())
    with pytest.raises(ValueError, match="Partial"):
        assess(claim(alt((x, []))), {x}, {x}, partial={x})


def test_nei_keeps_exposure_if_there_is_annotated_evidence_and_no_automatic_credit():
    q = claim(alt(("A_item_0_2", ["A_title"])), label="NOT ENOUGH INFO")
    got = assess(q, {"A_title"}, {"A_item_0_2", "A_title"})
    assert got["nei"] and got["hasAnnotatedEvidence"] and got["contentComplete"] is False
    got = assess(q, {"A_item_0_2", "A_title"}, {"A_item_0_2", "A_title"})
    assert got["nei"] and got["withContextComplete"]
    for label in ("NOT ENOUGH INFO", "REFUTES"):
        got = assess(claim(alt(), label=label), set(), set())
        assert not got["hasAnnotatedEvidence"] and got["contentComplete"] is None
        assert got["withContextComplete"] is None and got["bestContentFraction"] is None


def test_unknown_missing_context_is_never_silently_accepted():
    with pytest.raises(ValueError, match="explicit context"):
        assess(claim({"content": ["A_sentence_0"], "context": {}}), {"A_sentence_0"}, {"A_sentence_0"})
    with pytest.raises(ValueError, match="FEVEROUS label"):
        assess({"label": "", "evidence": []}, set(), set())


def test_aggregate_shows_all_annotated_and_available_denominators_with_optional_costs():
    cases = [
        dict(
            id=1,
            panel="A",
            cluster="a",
            claim=claim(alt(("A_sentence_0", ["A_title"]))),
            condition={"one": {"visible": {"A_sentence_0"}, "sourceTokens": 9}, "two": set()},
            available={"A_sentence_0"},
        ),
        dict(
            id=2,
            panel="A",
            cluster="b",
            claim=claim(label="NOT ENOUGH INFO"),
            condition={"one": {"visible": set(), "sourceTokens": 1}, "two": set()},
            available=set(),
        ),
    ]
    got = aggregate(cases)
    assert got["claims"] == 2 and got["labels"] == {"SUPPORTS": 1, "NOT ENOUGH INFO": 1}
    one = got["summary"]["all"]["one"]
    assert one["contentComplete"] == {
        "successes": 1,
        "denominator": 1,
        "corpusRecoverable": 1,
        "successesOnRecoverable": 1,
    }
    assert one["withContextComplete"] == {
        "successes": 0,
        "denominator": 1,
        "corpusRecoverable": 0,
        "successesOnRecoverable": 0,
    }
    assert one["resources"]["sourceTokens"] == {"n": 2, "mean": 5}
    assert "partialElementCount" not in one["visibility"]
    with pytest.raises(ValueError, match="Conditions differ"):
        aggregate([cases[0], {**cases[1], "condition": {"one": set()}}])


def test_promotion_requires_both_natural_panels_and_protects_sentence_queries():
    def example(p, i, category, item, candidate, baseline):
        audience = {a: baseline for a in ORDINARY} | {"governing": candidate}
        all_ids = {item, p + "_title"}
        return dict(
            id=p + str(i),
            panel=p,
            cluster=p + str(i),
            claim={**claim(alt((item, [p + "_title"]))), "cohort": category},
            condition={a: all_ids if shown else {item} for a, shown in audience.items()},
            available=all_ids,
        )

    cases = [
        example(p, i, "natural", p + ("_sentence_0" if i == 0 else "_cell_0_1_2"), True, False)
        for p in "AB"
        for i in range(2)
    ]
    assert promotion(aggregate(cases), 900, check_sizes=False)["promote"]
    assert not promotion(aggregate(cases), 160, check_sizes=False)["promote"]
    # Give both panels two extra table wins, but lose the two strict sentence comparisons.
    lowered = list(cases)
    for k in (0, 2):
        p = lowered[k]["panel"]
        lowered[k] = example(p, 0, "natural", p + "_sentence_0", False, True)
    lowered.extend(example(p, 3, "natural", p + "_cell_1_1_2", True, False) for p in "AB")
    lowered.extend(example(p, 4, "sentences", p + "_sentence_4", True, False) for p in "AB")
    result = promotion(aggregate(lowered), 900, check_sizes=False)
    assert result["checks"]["pooledGainAtLeastFivePP"]
    assert not result["checks"]["naturalSentenceOnlyAtLeastBestOrdinary"] and not result["promote"]
    assert result["countsByCohort"]["natural"] == 6 and result["countsByCohort"]["sentences"] == 2
    # An ordinary control tying the treatment on one panel prevents promotion.
    for r in cases:
        if r["panel"] == "B":
            r["condition"]["near425"] = r["condition"]["governing"]
    result = promotion(aggregate(cases), 900, check_sizes=False)
    assert not result["checks"]["BStrictGreaterThanEveryOrdinary"] and not result["promote"]


def test_resampling_keeps_duplicate_source_together_and_does_not_pick_one_ordinary_control_in_advance():
    rows = []
    for i, (p, cluster) in enumerate((("A", "a"), ("A", "a"), ("B", "b"), ("B", "b"))):
        c = {
            a: {"contentComplete": a == "governing" or (a == "near190" and i < 2) or (a == "flat425" and i >= 2)}
            for a in (*ORDINARY, "governing")
        }
        rows.append({"panel": p, "cluster": cluster, "conditions": c})
    result = paired(rows, "contentComplete")
    assert result["sourceClusters"] == 2 and result["n"] == 4
    assert set(result["bestOrdinary"]["methods"]) == {"near190", "flat425"}
    assert result["bestOrdinary"]["reselectBestControlSourceCluster95PP"] == [50, 50]


def test_independent_rendering_checks_contiguous_coverage_and_separate_partial_receipts():
    name = "A"
    source = "A\nalpha\nbeta"
    indices = [(0, 1, "A_title"), (2, 7, "A_sentence_0"), (8, 12, "A_sentence_1")]
    ix = [(name, source, indices, [v[1] for v in indices])]
    text = "[S1] A\nal\npha\nbe"
    packet = {
        "blocks": [[[0, 2, 4], [0, 4, 7], [0, 8, 10]]],
        "sha256": sha_text(text),
        "sourceChars": 7,
        "sourceTokens": tokens(text),
        "visible": ["A_sentence_0", "A_title"],
        "partial": ["A_sentence_1"],
        "retrievalMs": 1.0,
    }
    got = verify_packet(ix, packet, 160)
    assert got["visible"] == {"A_sentence_0", "A_title"} and got["partial"] == {"A_sentence_1"}
    with pytest.raises(AssertionError):
        verify_packet(ix, {**packet, "visible": ["A_sentence_0", "A_sentence_1", "A_title"], "partial": []}, 160)


def test_transport_normalizes_unicode_without_mutating_the_published_key():
    decomposed = "Cafe\u0301"
    nfc = "Café"
    original = claim(alt((decomposed + "_sentence_0", [decomposed + "_title"])))
    normalized, changed = normalized_claim(original)
    assert original["evidence"][0]["content"] == [decomposed + "_sentence_0"]
    assert normalized["evidence"][0]["context"] == {nfc + "_sentence_0": [nfc + "_title"]}
    assert dict(changed) == {"contentOccurrences": 1, "contextOwnerOccurrences": 1, "contextValueOccurrences": 1}
