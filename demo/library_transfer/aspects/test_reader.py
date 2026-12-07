import pytest

from demo.library_transfer.reader.test_reader import library as library

from .reader import ARMS, aspect_packet, plan, split_aspects


@pytest.mark.parametrize(
    "question",
    [
        "How did the company organize research and development?",
        "How do I decide where and when to file my form?",
        "Why did Alina travel between 1998 and 2002?",
        "What does “Where were you and what did you see?” mean in this novel?",
        "Which statement is best? (A) In May and when it rains (B) In winter",
        "Which department handles this filing, licenses and fees?",
        "Does a 2024 certificate cover 2024 and 2024?",
    ],
)
def test_no_artificial_slots(question):
    assert split_aspects(question) == ()


def test_independent_dates_questions_and_title_scope():
    assert split_aspects("What were the reported gains in 2001 and 2003?") == (
        "What were the reported gains in 2001?",
        "What were the reported gains in 2003?",
    )
    assert plan("Source: A.B. Club. Who arrived first, and where did he stay?", ["A.B. Club"]) == (
        "Source: A.B. Club. Who arrived first?",
        "Source: A.B. Club. where did he stay?",
    )
    assert split_aspects("When did it begin? How did it end?") == ("When did it begin?", "How did it end?")
    assert plan("Source: Unknown. How did it begin? Where did it end?", ["Novel"]) == ()


@pytest.mark.parametrize("arm", ARMS)
def test_unsplit_and_split_source_fidelity(library, arm):
    single = "Who can use Cedar weights?"
    base = "nearby" if arm == "nearby" else "flat"
    packet = aspect_packet(library, single, arm, 110)
    assert packet["text"] == library.packet(single, base, 110)["text"]
    packet = aspect_packet(library, "What does Cedar weigh, and who has the teal certificate?", arm, 95)
    assert 0 < packet["tokens"] <= 95
    assert packet["queryCount"] == 3
    assert packet["clientCalls"] == 1
    for row in packet["sources"]:
        line = library.lines[row["document"]][row["start_line"] - 1]
        assert row["text"] == line[row["start_char"] : row["end_char"]]
        assert row["source_sha256"] == library.digests[row["document"]]


def test_document_filter_and_invalid_scope(library):
    p = aspect_packet(library, "Who has the certificate? When do they ship?", document="west.md")
    assert all(s["document"] == "west.md" for s in p["sources"])
    with pytest.raises(ValueError):
        aspect_packet(library, "Who has the certificate?", document="missing.md")
