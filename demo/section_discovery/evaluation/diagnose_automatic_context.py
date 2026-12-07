"""Re-answer the two known source-context failures using only automatically attached original lines."""

import argparse
import json
import re
from pathlib import Path

from quota_cli import check_login, digest, load, save
from run_hard import BASE, REPO, GuardedPilot
from run_pilot import ANSWER, opaque, original_rows, slug
from score_pilot import verification_receipts

from fli_demo.source_context import source_groups
from fli_demo.source_context_mcp import ContextLibrary

CASES = ("Q17", "Q18")


def select(library, citations, question):
    initial = []
    for citation in citations:
        m = re.fullmatch(r"(.+):L(\d+)-L(\d+)", citation)
        name, start, end = m[1], int(m[2]), int(m[3])
        section = next(
            s for s in library.sections.values() if s.document.name == name and s.start <= start <= end <= s.end
        )
        initial.append(section.evidence(start, end))
    covered = {(s["document"], n) for s in initial for n in range(s["start_line"], s["end_line"] + 1)}
    selected = library.context.attachments(initial, question)
    return [
        {
            "file": line.section.document.name,
            "start": line.number,
            "end": end,
            "text": line.section.document.read(line.number, end),
            "reasons": [{"line": n, "kind": kind, "seed": source} for n, kind, source in reasons],
        }
        for line, end, reasons in source_groups(selected, covered)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument(
        "--original-work", type=Path, help="Optional prior raw directory to verify original prompt bytes"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--freeze-only", action="store_true")
    args = parser.parse_args()
    args.corpus = BASE / "hard/corpus"
    args.questions = BASE / "hard/evaluation/questions.json"
    args.gold = BASE / "hard/evaluation/gold.json"
    args.descriptions = BASE / "hard/descriptions.json"
    args.seal, args.workers, args.followup_budget = "freeze.json", 4, 3
    pilot = GuardedPilot(args)
    base_path = REPO / "records/local-hard-section-accuracy-20261203.json"
    hand_path = REPO / "records/local-hard-section-source-context-20261203.json"
    base = load(base_path)
    prior = {(c["id"], c["repeat"]): c for c in base["sourceOnlyDiagnostics"] if c["id"] in CASES}
    picked = {(c["id"], c["repeat"]): c for c in load(hand_path)["cases"]}
    assert len(prior) == len(picked) == 4
    assert {p.name: digest(p.read_bytes()) for p in args.corpus.glob("*.md")} == base["manifest"]["documents"]
    gold = {q["id"]: q for q in load(args.gold)}
    lib = ContextLibrary(args.corpus)
    extra = {q: select(lib, prior[q, 1]["citationsSupplied"], pilot.questions_by_id[q]) for q in CASES}
    for q in CASES:
        assert prior[q, 1]["citationsSupplied"] == prior[q, 2]["citationsSupplied"]
    freeze = {
        "baselineSHA256": digest(base_path.read_bytes()),
        "manualContextSHA256": digest(hand_path.read_bytes()),
        "questionSHA256": digest(args.questions.read_bytes()),
        "goldSHA256": digest(args.gold.read_bytes()),
        "sourceSHA256": {
            p.name: digest(p.read_bytes())
            for p in [Path(__file__), *sorted((REPO / "src/fli_demo").glob("source_context*.py"))]
        },
        "automaticOriginalAdditions": extra,
        "originalCitations": {q: prior[q, 1]["citationsSupplied"] for q in CASES},
    }
    frozen = args.work / "freeze.json"
    if frozen.exists() and load(frozen) != freeze:
        raise ValueError("Frozen selection/input differs")
    if args.freeze_only:
        save(frozen, freeze)
        return
    if load(frozen) != freeze:
        raise ValueError("Freeze the automatically selected additions before answering")
    check_login()
    pilot.guard(True)
    jobs = [(q, "automatic-context", i) for q in CASES for i in (1, 2)]
    pilot.gold = {q: {"claims": [*gold[q]["claims"], {"evidence": extra[q]}]} for q in CASES}
    pilot.parallel_map(pilot.oracle, jobs)
    pilot.gold = gold
    pilot.parallel_map(lambda j: pilot.grade(j, True), jobs)
    report = []
    for q, a, rep in jobs:
        job = q, a, rep
        previous, manual = prior[q, rep], picked[q, rep]
        item = load(args.work / "oracle" / (slug(job) + ".json"))
        rows = list(original_rows(item))
        initial_size = len(previous["citationsSupplied"])
        assert [r["citation"] for r in rows[:initial_size]] == previous["citationsSupplied"]
        assert [r["citation"] for r in rows[initial_size:]] == [
            f"{r['file']}:L{r['start']}-L{r['end']}" for r in extra[q]
        ]
        input_path = args.work / "oracle-decisions" / slug(job) / "input.txt"
        prompt, packet = input_path.read_text().rsplit("\n", 1)
        assert prompt == ANSWER
        packet = json.loads(packet)
        if args.original_work:
            prior_input = args.original_work / "oracle-decisions" / slug((q, "oracle", rep)) / "input.txt"
            original_prompt, old_packet = prior_input.read_text().rsplit("\n", 1)
            assert original_prompt == prompt
            assert json.loads(old_packet) == {**packet, "originalSources": packet["originalSources"][:initial_size]}
        verdict = load(args.work / "oracle-reviews" / opaque(job) / "final.json")
        report.append(
            {
                "id": q,
                "repeat": rep,
                "originalPass": previous["pass"],
                "handPickedPass": manual["pass"],
                "automaticPass": verdict["pass"],
                "automaticAnswer": item["answer"],
                "grade": verdict["grade"],
                "citationsSupplied": [r["citation"] for r in rows],
                "answerReceipt": item["decisions"][0],
            }
        )
    pilot.guard(True)
    save(
        args.output,
        {
            "method": "A development diagnostic on the two previously selected cases. The frozen automatic resolver "
            "reads prior original excerpts and question only. The earlier isolated-source answer and blind grading "
            "procedures are reused. These four attempts are separate from accuracy on fresh questions.",
            "freeze": freeze,
            "verifiedPreviousPromptBytes": args.original_work is not None,
            "cases": report,
            "providerReceipts": {
                k: verification_receipts(args.work / k) for k in ("oracle-decisions", "oracle-reviews")
            },
            "azureSpendUSD": 0,
        },
    )


if __name__ == "__main__":
    main()
