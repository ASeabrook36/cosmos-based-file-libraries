"""Ensure the matched runner charges each lookup only after the turn requesting it."""

from contextlib import closing

from demo.structure_visibility import run_trial as runner
from demo.structure_visibility.reader import TOOL_SCHEMA, Library


def test_timed_history_and_equal_tools(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "manual.md").write_text("# Index\n\n## Delivery\n\nAsk at the green gate for parcel handling.\n")
    work = tmp_path / "replay"
    job = {"id": "A01", "arm": "flat", "repeat": 1}
    q = {"id": "A01", "question": "How are parcels handled?"}
    with closing(Library(corpus)) as lib:
        packet = lib.call("flat", "search", {"query": q["question"]})
        seal = {"tools": TOOL_SCHEMA, "questions": [q], "openings": {"flat": {"A01": packet}}}
        script = [
            {"type": "outline", "scope": "", "cursor": 1000},
            {"type": "read", "id": "invalid", "start_line": 0, "max_tokens": 0},
            {"type": "search", "query": "gate", "scope": ""},
            {"answer": "The green gate is the contact point. [manual.md:L5-L5]"},
        ]

        def fake(_work, folder, prompt, schema):
            i = int(folder.name) - 1
            return {
                "decision": script[i],
                "usage": {"input_tokens": 10, "output_tokens": 2, "cached_input_tokens": 5},
                "thread": str(i),
                "inputSHA256": runner.qc.digest(prompt.encode()),
                "schemaSHA256": runner.digest_obj(schema),
                "attempts": [{"n": 1}],
            }, 0

        monkeypatch.setattr(runner, "call_model", fake)
        runner.run_one(work, lib, seal, job)
        row = runner.read_json(work / "trials/1-flat-A01/trace.json")
        assert row["status"] == "completed" and row["answer"] == script[-1]["answer"]
        assert row["observations"][1]["arguments"] == {"cursor": 1000}
        assert row["observations"][2]["packet"]["error"]
        assert row["observations"][0]["usageToIssue"] == {}
        assert [s["usageToIssue"].get("input_tokens", 0) for s in row["observations"]] == [0, 10, 20, 30]
        assert row["totalUsage"]["input_tokens"] == 40
        runner.verify_row(lib, seal, row)


def test_schedule_balances_within_pairs():
    questions = [{"id": f"Q{i}"} for i in range(16)]
    jobs = runner.schedule(questions)
    first = [(j["id"], j["arm"]) for j in jobs if j["repeat"] == 1]
    second = [(j["id"], j["arm"]) for j in jobs if j["repeat"] == 2]
    assert second == list(reversed(first))
    assert sum(arm == "flat" for _, arm in first[::2]) == 8


def test_transport_failures_keep_already_delivered_evidence(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "manual.md").write_text("# Index\n\n## Delivery\n\nUse the green gate.\n")
    q = {"id": "A01", "question": "Which gate?"}
    job = {"id": q["id"], "arm": "flat", "repeat": 1}
    with closing(Library(corpus)) as lib:
        packet = lib.call("flat", "search", {"query": q["question"]})
        seal = {"tools": TOOL_SCHEMA, "questions": [q], "openings": {"flat": {q["id"]: packet}}}

        def exhausted(_work, _folder, prompt, schema):
            return {
                "decision": None,
                "usage": {},
                "failure": "transport_exhausted",
                "inputSHA256": runner.qc.digest(prompt.encode()),
                "schemaSHA256": runner.digest_obj(schema),
                "attempts": [{"n": n, "completedTurns": 0} for n in (1, 2, 3)],
                "thread": None,
            }, 0

        monkeypatch.setattr(runner, "call_model", exhausted)
        runner.run_one(tmp_path, lib, seal, job)
        row = runner.read_json(tmp_path / "trials/1-flat-A01/trace.json")
        assert row["status"] == "transport_exhausted" and row["answer"] == ""
        assert row["observations"][0]["packet"] == packet and row["attemptCount"] == 3
        runner.verify_row(lib, seal, row)
