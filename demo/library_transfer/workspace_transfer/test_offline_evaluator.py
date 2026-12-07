import pytest
from demo.library_transfer.workspace_transfer.offline_grades import evidence
from demo.library_transfer.workspace_transfer.offline_study import choose

def test_judge_sees_only_the_actually_cited_original_and_rejects_unknown_handles():
    packet = dict(text="[V1] A computed count\n14\n\n[S1] Full file\nUnrelated secret denotation",
                  sources=[dict(citation="V1", document="id0", path="file.tsv"),
                           dict(citation="S1", document="file.txt", sourceId="id1")])
    excerpts, sources, unknown = evidence(packet, {"citations":["[v1]","V1","S9"]})
    assert excerpts == ["A computed count\n14"]
    assert sources == ["id0"]
    assert unknown == ["S9"]
    assert "secret" not in excerpts[0]

def test_evaluator_rejects_accidental_markers_inside_a_source():
    packet=dict(text="[S1] Original\n[S2] Book section",sources=[dict(citation="S1", document="id1")])
    with pytest.raises(AssertionError):
        evidence(packet, {"citations":["S1"]})

def test_reserved_scopes_are_balanced_repeatable_and_exclude_ineligible_questions():
    rows=[dict(id=f"{d}{j}",scenario=d,safe=j<7,strict=j!=4) for d in "abc" for j in range(9)]
    a=choose(rows,"example",7)
    assert a==choose(list(reversed(rows)),"example",7)
    assert all(r["id"][-1] not in "478" for r in a)
    assert max(sum(x["scenario"]==d for x in a) for d in "abc")==3
