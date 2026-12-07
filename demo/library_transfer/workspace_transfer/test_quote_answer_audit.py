from .quote_answer_audit import check


def test_exact_completion_requires_the_missing_value_in_the_candidate_and_the_named_source():
    card = dict(
        question="While reviewing rules.txt, what exact value completes this statement: “___. File the slip.”?",
        reference=11,
        candidate="File the slip.",
        citedExcerpts=["dept/rules.txt\n11. File the slip."],
    )
    missing = check(card)
    assert missing["completeQuoteInNamedCitation"]
    assert missing["repeatsQuestionTextWithoutFilling"] and not missing["exactAnswer"]
    assert check({**card, "candidate": "11"})["exactAnswer"]
    assert check({**card, "candidate": "11. File the slip."})["exactAnswer"]
    assert not check({**card, "citedExcerpts": ["else.txt\n11. File the slip."]})["completeQuoteInNamedCitation"]
    assert not check({**card, "reference": 1})["completeQuoteInNamedCitation"]


def test_an_ordinary_question_stays_outside_the_direct_quotation_audit():
    assert check(dict(question="How many policies changed?", reference=11)) is None
