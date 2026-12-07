from demo.library_transfer.claim_evidence.reader import Span

from .reader import Turns
from .score import measures, targets
from .sources import project


def test_preserves_real_speaker_text_in_displaced_control():
    page = project(
        [("1", "Jordan Lin", "The event moved to June."), ("2", "Casey Park", "My calendar still shows May.")]
    )
    index = Turns([page], {0: [Span(0, 0, len(page["text"]))]})
    try:
        q = "What did Jordan say about the event?"
        name, words = index.resolve(q)
        assert name == "jordan lin"
        picks = index.search(q, name, words, {Span(0, 0, len(page["text"])): 0})
        assert page["text"][picks["speaker"][0][0].start :].startswith("Jordan Lin:")
        assert page["text"][picks["displaced"][0][0].start :].startswith("Casey Park:")
        assert index.resolve("When did Jordan meet Casey?")[0] is None
        assert index.resolve("What did Jordan say about Casey?")[0] is None
    finally:
        index.db.close()


def test_repeated_names_and_duplicate_last_names():
    page = project([("1", "Avery Lee", "June"), ("2", "Morgan Lee", "May")])
    index = Turns([page], {0: [Span(0, 0, len(page["text"]))]})
    try:
        assert index.resolve("What did Lee say?")[0] is None
        assert index.resolve("What did Avery Lee say?")[0] == "avery lee"
    finally:
        index.db.close()


def test_answer_cannot_borrow_identical_words_from_another_turn():
    page = project([("1", "Morgan", "July"), ("2", "Jordan", "July")])
    key = dict(family="email", gold=(["2"], ["July"]))
    spans, _ = targets(page, key)
    t = page["turns"][1]
    assert measures(spans, [[[0, 0, t["lo"]]]], 0) == (False, False, False)
    assert measures(spans, [[[0, t["body"], t["hi"]]], [[0, t["lo"], t["body"]]]], 0) == (True, True, False)
    assert measures(spans, [[[0, t["lo"], t["hi"]]]], 0) == (True, True, True)


def test_speaker_name_alone_cannot_establish_who_made_the_statement():
    page = project([("1", "Morgan", "We moved the meeting to July.")])
    data = dict(family="fiction", gold=[dict(answer_text="Morgan", utterance_id=1, is_speaker=True)])
    spans, _ = targets(page, data)
    assert measures(spans, [[[0, 0, 6]]], 0) == (True, False, False)
    assert measures(spans, [[[0, 0, len(page["text"])]]], 0) == (True, True, True)
