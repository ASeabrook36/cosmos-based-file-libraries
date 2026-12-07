"""Compare the same observed answer with original or expanded source references."""

import argparse
import itertools
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from contiguous_review import review_union
from quota_cli import check_login, digest, encode, load, save
from run_pilot import HERE, REPO, original_rows, slug
from run_source_context import JUDGE, MODELS, configure_model
from score_pilot import verification_receipts

from fli_demo.citation_context import BRACKET, CitationContext

METHODS = ("plain", "context", "row_first")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=("freeze", "grade", "publish"))
    for k in ("study", "original", "work", "output", "quota-state"):
        ap.add_argument("--" + k, type=Path, required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--until", type=datetime.fromisoformat, required=True)
    args = ap.parse_args()
    assert not args.work.resolve().is_relative_to(REPO) and args.until.tzinfo is not None
    corpus = args.study / "corpus"
    gold = {q["id"]: q for q in load(args.study / "evaluation/gold.json")}
    originals = load(args.original / "freeze.json")
    manifest = load(args.study / "evaluation/manifest.json")
    assert manifest == originals["manifest"]
    assert manifest["documents"] == {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")}
    assert manifest["goldSHA256"] == digest((args.study / "evaluation/gold.json").read_bytes())
    files = [
        Path(__file__),
        HERE / "contiguous_review.py",
        REPO / "src/fli_demo/citation_context.py",
        REPO / "demo/source_context/citation-protocol.md",
    ]
    seal = {
        "implementation": {p.name: digest(p.read_bytes()) for p in files},
        "methods": list(METHODS),
        "models": list(MODELS),
        "repeat": 1,
        "originalFreezeSHA256": digest((args.original / "freeze.json").read_bytes()),
        "until": args.until.isoformat(),
        "questions": sorted(gold),
    }
    fixed = args.work / "freeze.json"
    if args.stage == "freeze" and not fixed.exists():
        save(fixed, seal)
    assert load(fixed) == seal
    if args.stage == "freeze":
        return
    ctx = CitationContext(corpus)
    jobs = list(itertools.product(sorted(gold), MODELS, METHODS))
    random.Random(43945).shuffle(jobs)

    def run(job):
        q, model, method = job
        key = slug((q, method, 1))
        path = args.work / "results" / model / (key + ".json")
        raw = load(args.original / model / "answers" / (key + ".json"))
        assert raw["question"] == gold[q]["question"] and raw["arm"] == method
        assert digest(encode(raw["observations"][0]["result"]).encode()) == originals["packets"][method][q]
        rows = list(original_rows(raw))
        text = raw["answer"]
        rendered = ctx.resolve(text, rows)
        changed = text != rendered["answer"]
        assert BRACKET.sub("", text) == BRACKET.sub("", rendered["answer"])
        labels = {"original": text, "rendered": rendered["answer"]}
        order = list(labels)
        if int(digest((model + key).encode())[:2], 16) % 2:
            order.reverse()
        if args.stage == "grade":
            verdicts = {}
            for label in order:
                if verdicts and not changed:
                    verdicts[label] = next(iter(verdicts.values()))
                    break
                verdicts[label] = review_union(
                    gold[q],
                    labels[label],
                    rows,
                    corpus,
                    args.work / "ratings" / model / key,
                    args.quota_state,
                    args.until,
                    ctx.context.sections,
                )
            save(
                path,
                {
                    "id": q,
                    "model": model,
                    "method": method,
                    "original": text,
                    "rendered": rendered["answer"],
                    "changed": changed,
                    "sourceLinks": {
                        k: [{"relation": b["relation"], "citation": b["source"]["citation"]} for b in bs]
                        for k, bs in rendered["sourceLinks"].items()
                    },
                    "verdicts": verdicts,
                    "extraCharacters": len(rendered["answer"]) - len(text),
                },
            )
        result = load(path)
        assert result["original"] == text and result["rendered"] == labels["rendered"]
        return result

    if args.stage == "grade":
        check_login()
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(run, jobs))
    if args.stage == "publish":
        configure_model(JUDGE)
        receipts = verification_receipts(args.work / "ratings")
        by = {}
        for model, method in itertools.product(MODELS, METHODS):
            sub = [r for r in results if (r["model"], r["method"]) == (model, method)]
            counts = Counter()
            for r in sub:
                counts["answers"] += 1
                counts["renderedChanged"] += r["changed"]
                a, b = (r["verdicts"][label] for label in ("original", "rendered"))
                counts["originalPass"] += a["pass"]
                counts["renderedPass"] += b["pass"]
                counts["rescue"] += b["pass"] and not a["pass"]
                counts["loss"] += a["pass"] and not b["pass"]
                ca = {c["id"]: c["correct"] for c in a["grade"]["claims"]}
                cb = {c["id"]: c["correct"] for c in b["grade"]["claims"]}
                counts["identicalWordingFactGradeDisagreements"] += sum(ca[k] != cb[k] for k in ca)
                counts["extraReferenceCharacters"] += r["extraCharacters"]
            by.setdefault(model, {})[method] = dict(counts)
        save(
            args.output,
            {"freeze": seal, "byModel": by, "trials": results, "verifiedReviewReceipts": receipts, "azureSpendUSD": 0},
        )
        print(by, flush=True)


if __name__ == "__main__":
    main()
