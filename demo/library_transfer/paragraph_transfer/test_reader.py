import re

from demo.library_transfer.paper_tree.nodes import Source

from . import reader, score, validated


def test_true_and_shifted_units_keep_identical_word_lengths_and_original_order():
    lines = ["Opening words.", "A longer original source unit here.", "Our last statement spans four words."]
    body = "\n".join(lines)
    offset = 0
    bounds = []
    for s in lines:
        bounds.append([offset, offset + len(s)])
        offset += len(s) + 1
    source = Source(body)
    units = reader.build(source, bounds)
    assert [body[n.lo : n.hi] for n in units["paragraph"]] == lines
    for arm in ("paragraph", "shifted", "uniform", "bundle", "bundleShifted"):
        read = [w for n in units[arm] for w in re.findall(r"\S+", body[n.lo : n.hi])]
        assert read == body.split()
    assert len(units["uniform"]) == len(units["paragraph"])
    assert reader.boundary_overlap(units["paragraph"], units["shifted"])[0] < 2


def test_a_highlight_requires_all_parts_of_one_supported_annotation():
    # Either [0,3] or [12,15] can establish the first claim; [21,25] is also necessary.
    proof = {"highlight": [[[[[0, 3]], [[12, 15]]], [[[21, 25]]]]]}
    assert score.score_semantic(proof, [(12, 15), (21, 25)])["highlightAll"] == 1
    assert score.score_semantic(proof, [(0, 3), (21, 22)])["highlightFraction"] == 0.5
    assert score.score_semantic({"highlight": []}, [(0, 3)])["highlightAll"] is None


def test_meeting_reach_excludes_a_visible_speaker_prefix():
    body = "Chris: yes\nJordan: Some other content"
    source = Source(body)
    metadata = {"intervals": [[0, 0]], "content": [[7, 10], [19, len(body)]]}
    key = validated.local_tokens(source, metadata)
    assert validated.coverage(key, [(0, 7)])["discussionIntervals"] == 0
    assert validated.coverage(key, [(7, 10)])["discussionIntervals"] == 1


def test_part_of_an_utterance_token_is_insufficient():
    body = "A: yes"
    source = Source(body)
    key = validated.local_tokens(source, {"intervals": [[0, 0]], "content": [[3, 6]]})
    assert validated.coverage(key, [(3, 4)])["discussionIntervals"] == 0
