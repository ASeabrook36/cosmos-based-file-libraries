import importlib
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def evaluation(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "demo/section_discovery/evaluation"
    monkeypatch.syspath_prepend(str(directory))
    return importlib.import_module("run_source_context")


def test_account_guard_shared_between_workers(evaluation, tmp_path, monkeypatch):
    meters = iter([{"primary": {"usedPercent": 42}}, {"primary": {"usedPercent": 80}}])
    monkeypatch.setattr(evaluation.quota_cli, "rate_limits", lambda: next(meters))
    one = SimpleNamespace(until=None, quota_state=tmp_path)
    two = SimpleNamespace(until=None, quota_state=tmp_path)
    for i in range(12):
        evaluation.ContextPilot.guard(one if i % 2 else two)
    with pytest.raises(RuntimeError, match="remaining included allowance"):
        evaluation.ContextPilot.guard(two)
    with pytest.raises(RuntimeError, match="stopped"):
        evaluation.ContextPilot.guard(one)


def test_deadline_leaves_room_for_existing_transport_retries(evaluation, tmp_path):
    worker = SimpleNamespace(until=datetime.now(UTC) + timedelta(minutes=5), quota_state=tmp_path)
    with pytest.raises(RuntimeError, match="end time"):
        evaluation.ContextPilot.guard(worker)
    assert not (tmp_path / "lock").exists()


def test_blind_grader_retains_verified_heading_path(evaluation, tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "directions.md").write_text("# Morning edition\n\n## Deposits\n\nKeep the slip.\n")
    section = evaluation.load_sections(corpus)[-1]
    row = section.evidence(5, 5)
    worker = evaluation.ContextPilot.__new__(evaluation.ContextPilot)
    worker.work = tmp_path
    worker.local = threading.local()
    worker.source_sections = {section.reference: section}
    gold = {"id": "C", "fact": "Keep it", "evidence": []}
    worker.gold = {"Q": {"claims": [gold], "unanswerable": False}}
    seen = {}

    def capture(self, prompt, schema, folder):
        seen["prompt"] = prompt
        return {
            "claims": [
                {"id": "C", "correct": True, "supported": True, "citations": [row["citation"]], "reason": "yes"}
            ],
            "materialExtra": False,
            "reason": "yes",
        }, {"usage": {}}

    monkeypatch.setattr(evaluation.GuardedPilot, "model", capture)
    item = {
        "id": "Q",
        "question": "What do I retain?",
        "answer": f"Keep the slip [{row['citation']}].",
        "observations": [{"result": {"sources": [row]}}],
    }
    worker.judge(("Q", "passages", 1), 1, item, tmp_path / "review")
    packet = evaluation.json.loads(seen["prompt"].rsplit("\n", 1)[-1])
    assert packet["deliveredSources"] == [
        {"citation": row["citation"], "text": row["text"], "authoredHeadingPath": list(section.path)}
    ]
    assert set(packet) == {"question", "answer", "unanswerable", "claims", "deliveredSources"}


def test_union_grader_preserves_original_scope_gaps_and_revision(evaluation, tmp_path, monkeypatch):
    reviewer = importlib.import_module("contiguous_review")
    name = "returns.md"
    (tmp_path / name).write_text("# Cobalt\nfirst\n## Shipping\nsecond\nthird\nfourth\n")
    first, second = [s for s in evaluation.load_sections(tmp_path) if len(s.path) > 1]
    case = {"question": "Who?", "unanswerable": False, "claims": [{"id": "Q1", "fact": "The post desk."}]}
    rows = [first.evidence(2, 2), second.evidence(3, 4), second.evidence(6, 6)]
    packet, spans, invalid = reviewer.prepare_union_evidence(
        case, "Compare [returns.md:L2-L4] [returns.md:L4-L6].", rows, tmp_path
    )
    assert spans == [(name, 2, 4)] and invalid == [(name, 4, 6)]
    proof = packet["verifiedContinuousCitations"][0]
    assert proof["text"] == "first\n## Shipping\nsecond\n"
    assert [p["headingPath"][-1] for p in proof["authoredHeadingPathsByRange"]] == ["Cobalt", "Shipping"]
    with pytest.raises(ValueError, match="source binding"):
        reviewer.prepare_union_evidence(
            case, "[returns.md:L2-L4]", [rows[0], dict(rows[1], source_sha256="outdated")], tmp_path
        )


def test_ceiling_packet_exposes_only_original_annotated_lines(evaluation, tmp_path):
    ceiling = importlib.import_module("evidence_ceiling")
    name = "desk.md"
    (tmp_path / name).write_text("# Copper\nIssued today.\n## Entries\n| Class | Limit |\n| --- | --- |\n| A | 4 |\n")
    case = {
        "claims": [
            {
                "fact": "secret-key-sentinel",
                "evidence": [
                    {"file": name, "start": 2, "end": 3},
                    {"file": name, "start": 4, "end": 4},
                    {"file": name, "start": 6, "end": 6},
                ],
            }
        ]
    }
    rows = ceiling.make_packet(case, evaluation.load_sections(tmp_path), tmp_path)
    assert [(r["start_line"], r["end_line"]) for r in rows] == [(2, 2), (3, 4), (6, 6)]
    assert all("secret-key-sentinel" not in evaluation.encode(r) for r in rows)
    assert rows[-1]["heading_path"][-1] == "Entries"


@pytest.mark.parametrize(
    ("module", "arms", "expect"),
    [
        ("fli_demo.governing_source_mcp", ["governing_context"], False),
        ("fli_demo.masthead_source_mcp", ["masthead_context"], True),
    ],
)
def test_evidence_audit_compares_to_the_right_reader(evaluation, tmp_path, module, arms, expect):
    analysis = importlib.import_module("analyze_source_context")
    for i in range(2):
        (tmp_path / f"book{i}.md").write_text(
            f"# Signal book\n\nDove Guild · 1 July 202{i}\n\n## Returns\n\nPlace the jade scraps with the slate.\n"
        )
    audit = analysis.OpeningAudit(tmp_path, arms, module)
    try:
        assert audit.governing_changed("jade scraps slate") == expect
    finally:
        audit.close()
