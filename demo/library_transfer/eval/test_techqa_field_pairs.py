from demo.library_transfer.eval import techqa_field_pairs as trial


def structure(headings):
    text = "# Notes\n"
    title = len(text)
    marks = []
    body_at = 0
    for i, (level, label) in enumerate(headings):
        original = f"{label}\nOriginal words for field {i}.\n"
        marker = "#" * level + " "
        marks.append(
            dict(tag=f"h{level}", label=label, xpath=f"/html/body/h{level}[{i}]", bodyOffset=body_at, inserted=marker)
        )
        text += marker + original
        body_at += len(original)
    return trial.parse("note.md", text, dict(verifiedHeadings=marks, titlePrefixChars=title))


def test_repeated_faq_questions_link_to_their_own_answer():
    fields, pairs = structure([(2, "Question"), (2, "Answer"), (2, "Question"), (2, "Answer")])
    assert pairs == {fields[0]: fields[1], fields[2]: fields[3]}


def test_unresolved_or_ambiguous_faq_and_higher_heading_stay_unlinked():
    fields, pairs = structure(
        [(2, "Question"), (2, "Answer"), (2, "Answer"), (2, "Question"), (1, "Overview"), (2, "Answer")]
    )
    assert not pairs
    assert "Question" == fields[3].label


def test_reporting_fields_keep_the_single_resolution_for_each_case():
    fields, pairs = structure(
        [
            (2, "Problem(Abstract)"),
            (2, "Symptom"),
            (2, "Cause"),
            (2, "Resolving the problem"),
            (2, "Problem"),
            (2, "Remediation"),
        ]
    )
    assert pairs == {fields[0]: fields[3], fields[1]: fields[3], fields[4]: fields[5]}


def test_smaller_nested_answer_is_not_the_authored_peer():
    fields, pairs = structure([(2, "Question"), (3, "Answer"), (2, "Answer")])
    assert pairs == {fields[0]: fields[2]}


def test_wholly_unstructured_file_takes_the_same_raw_packet():
    import numpy as np

    class ConstantEncoder:
        def encode(self, strings, *, cache=True):
            return np.ones((len(strings), 1))

    name = "lines.txt"
    source = "Records from the loading bay\n" + "\n".join("Shipment record for item " + str(i) for i in range(90))
    metadata = {name: dict(title="Loading bay", titlePrefixChars=0, verifiedHeadings=[])}
    pair = trial.PairedFields({name: source}, metadata, ConstantEncoder())
    try:
        result = pair.packets("Which shipment record mentions an item?")
        assert result["linkedTarget"] is None and not result["triggerFields"]
        assert all(view == result["arms"]["raw125"] for arm, view in result["arms"].items() if arm != "near125")
    finally:
        pair.close()
