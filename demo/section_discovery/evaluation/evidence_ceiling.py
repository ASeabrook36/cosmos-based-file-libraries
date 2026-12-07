"""A bounded diagnostic of answering with independently annotated original evidence already present."""

import argparse
import itertools
import random
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from quota_cli import check_login, completion, digest, encode, load, save
from run_pilot import answer_schema, check_source_values, citations, delivered_span, opaque, slug
from run_source_context import JUDGE, MODELS, PROMPT, ContextPilot, configure_model

from fli_demo.section_discovery import load_sections

REPO = Path(__file__).resolve().parents[3]
PROTOCOL = REPO / "demo/source_context/original-evidence-protocol.md"
SEED = 20261203


def make_packet(case, sections, corpus):
    lines = {(e["file"], n) for c in case["claims"] for e in c["evidence"] for n in range(e["start"], e["end"] + 1)}
    owners = {(s.document.name, n): s for s in sections for n in range(s.start, s.end + 1)}
    groups = []
    for key in sorted(lines):
        s, n = owners[key], key[1]
        if groups and groups[-1][0] is s and groups[-1][-1] + 1 == n:
            groups[-1][-1] = n
        else:
            groups.append([s, n, n])
    rows = [s.evidence(begin, end) for s, begin, end in groups]
    check_source_values(rows, corpus)
    assert {(r["document"], n) for r in rows for n in range(r["start_line"], r["end_line"] + 1)} == lines
    return rows


def freeze(args):
    rng = random.Random(SEED)
    sets = {}
    for cohort in ("main", "confirm"):
        study = args.intake / cohort
        corpus = study / "corpus"
        goldfile = study / "evaluation/gold.json"
        cardpath = REPO / "records" / f"local-context-{cohort}-20261203.json"
        score = load(cardpath)
        gold = load(goldfile)
        assert digest(goldfile.read_bytes()) == score["freeze"]["manifest"]["goldSHA256"]
        assert {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")} == score["freeze"]["manifest"]["documents"]
        sections = load_sections(corpus)
        selected = {}
        allpass = []
        for case in sorted(gold, key=lambda c: c["id"]):
            q = case["id"]
            by = {m: [r["pass"] for r in score["trials"] if r["model"] == m and r["id"] == q] for m in MODELS}
            assert all(len(v) == 4 for v in by.values())
            misses = [m for m, v in by.items() if not any(v)]
            if misses:
                selected[q] = {"selection": "all miss", "allMissModels": misses}
            elif all(all(v) for v in by.values()):
                allpass.append(q)
        for q in rng.sample(allpass, 2):
            selected[q] = {"selection": "seeded all-pass control", "allMissModels": []}
        for case in gold:
            if case["id"] in selected:
                rows = make_packet(case, sections, corpus)
                selected[case["id"]].update(
                    question=case["question"], sourceRows=rows, sourcePacketSHA256=digest(encode(rows).encode())
                )
        sets[cohort] = {
            "scorecardSHA256": digest(cardpath.read_bytes()),
            "manifest": score["freeze"]["manifest"],
            "cases": selected,
        }
    return {
        "seed": SEED,
        "protocolSHA256": digest(PROTOCOL.read_bytes()),
        "runnerSHA256": digest(Path(__file__).read_bytes()),
        "cohorts": sets,
    }


def pilot(args, cohort, model):
    study = args.intake / cohort
    opts = SimpleNamespace(
        work=args.work / cohort / model,
        workers=args.workers,
        corpus=study / "corpus",
        questions=study / "evaluation/questions.json",
        gold=study / "evaluation/gold.json",
        quota_state=args.quota_state,
        descriptions=args.work / "unused",
        seal="freeze.json",
        module="fli_demo.source_context_mcp",
        followup_budget=3,
        until=args.until,
    )
    worker = ContextPilot(opts, "plain")
    worker.gold = {v["id"]: v for v in load(opts.gold)}
    return worker


def provider_jobs(args, data):
    check_login()
    workers = {c: pilot(args, c, args.model) for c in data["cohorts"]}
    jobs = [(c, q, r) for c, v in data["cohorts"].items() for q, r in itertools.product(sorted(v["cases"]), (1, 2))]
    random.Random(2318).shuffle(jobs)

    def run(job, grading):
        cohort, q, r = job
        w = workers[cohort]
        key = q, "annotated", r
        if grading:
            w.grade(key)
            return
        setup = data["cohorts"][cohort]["cases"][q]
        base = {
            "name": "search_passages",
            "arguments": {"query": setup["question"]},
            "result": {"kind": "passages", "sources": setup["sourceRows"]},
        }
        packet = {"question": setup["question"], "observations": [base], "tools": [], "remainingFollowupCalls": 0}
        folder = w.work / "ceiling-decisions" / slug(key)
        if not (folder / "receipt.json").exists():
            w.guard()
        decision, receipt = completion(PROMPT + "\n" + encode(packet), answer_schema([]), folder, w.work / "neutral")
        assert decision["action"] == "answer" and decision["answer"].strip()
        save(
            w.work / "answers" / (slug(key) + ".json"),
            {
                "id": q,
                "arm": "annotated",
                "repeat": r,
                "question": setup["question"],
                "answer": decision["answer"].strip(),
                "observations": [base],
                "decisions": [receipt],
                "usage": receipt["usage"],
            },
        )

    for grade in [False, True]:
        configure_model(JUDGE if grade else args.model)
        for w in workers.values():
            w.guard(force=True)
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(lambda j, grading=grade: run(j, grading), jobs))


def publish(args, data):
    rows = []
    for cohort, spec in data["cohorts"].items():
        for model, entry, rep in itertools.product(MODELS, spec["cases"].items(), (1, 2)):
            q, case = entry
            work = args.work / cohort / model
            key = q, "annotated", rep
            raw = load(work / "answers" / (slug(key) + ".json"))
            receipt = raw["decisions"][0]
            folder = work / "ceiling-decisions" / slug(key)
            assert digest((folder / "input.txt").read_bytes()) == receipt["inputHash"]
            assert digest((folder / receipt["output"]).read_bytes()) == receipt["outputHash"]
            assert [o["result"]["sources"] for o in raw["observations"]] == [case["sourceRows"]]
            rpath = work / "reviews" / opaque(key)
            rev = load(rpath / "final.json")
            invalid = sorted(c for c in citations(raw["answer"]) if not delivered_span(c, case["sourceRows"]))
            assert not rev["pass"] or not invalid
            rows.append(
                {
                    "cohort": cohort,
                    "id": q,
                    "model": model,
                    "repeat": rep,
                    "selection": case["selection"],
                    "allMissForThisModel": model in case["allMissModels"],
                    "answer": raw["answer"],
                    "pass": rev["pass"],
                    "grade": rev["grade"],
                    "adjudicated": rev["adjudicated"],
                    "invalidCitations": invalid,
                    "inputSHA256": receipt["inputHash"],
                    "outputSHA256": receipt["outputHash"],
                    "usage": receipt["usage"],
                    "modelSeconds": receipt["seconds"],
                }
            )
    by_model = {}
    for m in MODELS:
        data_m = [x for x in rows if x["model"] == m]

        def stats(part):
            return {
                "answers": len(part),
                "strictPasses": sum(r["pass"] for r in part),
                "allRequestedFactsCorrect": sum(all(cl["correct"] for cl in r["grade"]["claims"]) for r in part),
                "medianSeconds": round(statistics.median(r["modelSeconds"] for r in part), 2),
                "inputTokens": sum(r["usage"]["input_tokens"] for r in part),
            }

        by_model[m] = {
            "allSelected": stats(data_m),
            "previouslyMissedByThisModel": stats([r for r in data_m if r["allMissForThisModel"]]),
            "seededSuccessControls": stats([r for r in data_m if r["selection"] == "seeded all-pass control"]),
        }
    save(args.output, {"freeze": data, "byModel": by_model, "trials": rows})
    print(encode(by_model))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "run", "publish"])
    for key in ["intake", "work", "output", "quota-state"]:
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--model", choices=MODELS, default=MODELS[0])
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    if args.until.tzinfo is None or args.work.resolve().is_relative_to(REPO):
        p.error("Specify an absolute cutoff and private working directory outside the repo")
    data = freeze(args)
    seal = args.work / "freeze.json"
    if seal.exists():
        assert load(seal) == data
    elif args.stage == "freeze":
        save(seal, data)
    else:
        p.error("Freeze source packets before generating")
    if args.stage == "run":
        provider_jobs(args, data)
    if args.stage == "publish":
        publish(args, data)


if __name__ == "__main__":
    main()
