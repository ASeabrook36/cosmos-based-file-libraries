"""Evaluate one neutral change to the native worksheet citation instruction, with a same-answer raw comparison."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import run_native_cell_receipts as baseline
from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_native_context import evidence
from run_native_depth import normalize_citation_dashes
from worksheet_quota_gate import require_room

from fli_demo.section_discovery import load_sections

PREVIOUS = baseline.REPO / "records/local-native-census-cell-receipts-20261203.json"
PROTOCOL = baseline.STUDY / "worksheet-cell-citation-choice-protocol.md"
OLD = "Cite filename:Lx-Ly in square brackets for each substantive claim."
NEW = (
    "For each substantive claim, cite either an original source range [filename:Lx-Ly] or an exact bracketed "
    "worksheet cell citation supplied by a tool. Choose either form."
)
STANDARD = baseline.client.TEMPLATE
assert STANDARD.count(OLD) == 1
TEMPLATE = STANDARD.replace(OLD, NEW)


@contextmanager
def neutral_prompt():
    # The pinned native adapter reads these two module constants for capture and verification.
    # This separate process changes them once, before starting threads, and restores them on exit.
    reader = baseline.client
    transport = reader.client
    assert reader.TEMPLATE == transport.TEMPLATE == STANDARD
    reader.TEMPLATE = transport.TEMPLATE = TEMPLATE
    try:
        yield
    finally:
        reader.TEMPLATE = transport.TEMPLATE = STANDARD


def seal(a):
    original = load(PREVIOUS)["freeze"]
    assert baseline.seal(a) == original
    files = {**original["implementation"]}
    for p in (Path(__file__), PROTOCOL):
        files[str(p.relative_to(baseline.REPO))] = digest(p.read_bytes())
    return {
        **original,
        "prompt": TEMPLATE,
        "implementation": files,
        "previousScorecardSHA256": digest(PREVIOUS.read_bytes()),
        "citationInstructionDifference": {"removed": OLD, "added": NEW},
        "rawSecondary": "All responses whose displayed and raw texts differ receive an independent raw blind review.",
    }


def raw_review(a, job, q, sections, result, acquire):
    where = baseline.folder(a, job)
    if result["rawAnswer"] == result["answer"]:
        assert not result["usedReceipts"]
        return {"rawPass": result["pass"], "rawGrade": result["grade"], "rawReviewMode": "identical_answer"}
    assert result["usedReceipts"]
    path = where / "raw-grade.json"
    if acquire and not path.exists():
        require_room(a)
        _, mode, _ = job
        trace = baseline.client.read_attempt(baseline.CORPUS, mode, baseline.MODEL, q["question"], where)
        source = [s for c in trace["calls"] if (p := evidence(c)) is not None for s in p["sources"]]
        note = (
            " For source support, if the answer explicitly assigns a claim to a physical worksheet cell, verify "
            "that specific cell under its original headings. Grade factual correctness separately."
        )
        rubric = {**q, "claims": [{**f, "fact": f["fact"] + note} for f in q["claims"]]}
        g = review_union(
            rubric,
            normalize_citation_dashes(result["rawAnswer"]),
            source,
            baseline.CORPUS,
            where / "raw-judges",
            a.quota_state,
            a.until,
            sections,
        )
        save(path, g)
    if not path.is_file():
        return {"rawPass": None, "rawGrade": None, "rawReviewMode": "unclosed"}
    g = load(path)
    return {
        "rawPass": bool(
            g["pass"]
            and result["attemptStatus"] == "completed"
            and result["evidenceCalls"]
            and not result["citationIssue"]
        ),
        "rawGrade": g["grade"],
        "rawReviewMode": "independent_unexpanded",
        "rawReview": {k: v for k, v in g.items() if k != "grade"},
    }


def compare_raw(rows):
    chosen = [r for r in rows if r["usedReceipts"]]
    ready = [r for r in chosen if r["rawPass"] is not None]

    def factual(g):
        return bool(g["claims"]) and all(c["correct"] for c in g["claims"])

    return {
        "nativeAnswers": len(rows),
        "identicalAnswers": sum(r["rawAnswer"] == r["answer"] for r in rows),
        "changedOnlyByExplicitExpansion": len(chosen),
        "closedIndependentRawReviews": len(ready),
        "rawStrict": sum(r["rawPass"] for r in ready),
        "displayedStrict": sum(r["pass"] for r in ready),
        "rawAllFacts": sum(factual(r["rawGrade"]) for r in ready),
        "displayedAllFacts": sum(factual(r["grade"]) for r in ready),
        "rawToDisplayedWins": [[r["id"], r["repeat"]] for r in ready if r["pass"] and not r["rawPass"]],
        "rawToDisplayedLosses": [[r["id"], r["repeat"]] for r in ready if r["rawPass"] and not r["pass"]],
    }


def replay(report):
    assert report["freeze"]["prompt"] == TEMPLATE and report["rawToDisplayed"] == compare_raw(report["trials"])
    assert report["freeze"]["previousScorecardSHA256"] == digest(PREVIOUS.read_bytes())
    with neutral_prompt():
        return baseline.portable(report)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for key in ("work", "output", "quota-state"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=5)
    a = p.parse_args()
    assert a.until.tzinfo and 1 <= a.workers <= 8 and not a.work.resolve().is_relative_to(baseline.REPO)
    if a.stage == "replay":
        print("Verified neutral-prompt packets", replay(load(a.output)))
        return
    want = seal(a)
    f = a.work / "freeze.json"
    if a.stage == "freeze" and not f.exists():
        save(f, want)
    assert load(f) == want
    if a.stage == "freeze":
        with neutral_prompt():
            assert baseline.client.TEMPLATE == baseline.client.client.TEMPLATE == TEMPLATE
        assert baseline.client.TEMPLATE == baseline.client.client.TEMPLATE == STANDARD
        return
    gold = {q["id"]: q for q in load(baseline.PANEL / "gold.json")}
    jobs = [tuple(j) for j in want["jobs"]]
    sections = {s.reference: s for s in load_sections(baseline.CORPUS)}

    def inspect(j, acquire=False):
        q = gold[j[0]]
        r = baseline.inspect(a, j, q, sections, acquire)
        return {**r, **raw_review(a, j, q, sections, r, acquire)}

    with neutral_prompt():
        if a.stage == "all":
            baseline.install_gate(a)
            check_login()
            require_room(a, True)
            with ThreadPoolExecutor(a.workers) as pool:
                for rep in (1, 2):
                    block = [j for j in jobs if j[2] == rep]
                    list(pool.map(lambda j: baseline.capture(a, j, gold[j[0]]), block))
                    list(pool.map(lambda j: inspect(j, True), block))
                    print("completed neutral repetition", rep, flush=True)
            require_room(a, True)
            return
        complete = [j for j in jobs if (baseline.folder(a, j) / "grade.json").exists()]
        rows = [inspect(j) for j in complete]
    out = {
        "study": "Census worksheet cell citations with a neutral choice of citation formats",
        "freeze": want,
        "trials": rows,
        "capturedFirstAttempts": [list(j) for j in jobs if (baseline.folder(a, j) / "trace.json").exists()],
        "unclosedJobs": [list(j) for j in jobs if j not in complete],
        "byConfig": baseline.stats(rows),
        "rawToDisplayed": compare_raw(rows),
        "azureSpendUSD": 0,
    }
    out["verifiedOriginalPackets"] = replay(out)
    save(a.output, out)
    print(encode(out["byConfig"]))
    print(encode(out["rawToDisplayed"]))


if __name__ == "__main__":
    main()
