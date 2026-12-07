"""Check whether the public default changes evidence in a short story and a license, using real Codex MCP answers."""

import argparse
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import capture  # noqa:E402

from demo.table_citation_lab.witness_audit import literal  # noqa:E402
from fli_demo.verified_answer import present_answer  # noqa:E402


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", required=True, choices=capture.MODELS)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    for name, digest in capture.read(HERE / "lock.json").items():
        assert capture.sha(HERE / name) == digest, name
    gold = {r["id"]: r for r in capture.read(HERE / "questions.json")}
    out = capture.OUT / "prose-check"
    # An isolated workload reuses the exact guarded invocation and event verifier from the main trial.
    spec = importlib.util.spec_from_file_location("prose_capture", capture.__file__)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    run.WORK = capture.WORK / "prose-check"
    run.OUT = out
    run.gold = lambda: gold
    run.corpus = lambda: HERE / "corpus"
    docs = {p.name: p.read_text().splitlines() for p in run.corpus().glob("*.md")}
    result = []
    for q in gold.values():
        dest = run.location(args.tier, q["id"], "verified")
        if args.verify:
            rec = run.read(dest / "receipt.json")
            assert all(run.sha(dest / f) == h for f, h in rec["files"].items())
            trace = run.verify_events(dest, q["question"], run.MODELS[args.tier], "verified")
        else:
            trace = run.invoke(args.tier, q["id"], "verified")
        v = present_answer(run.corpus(), trace)
        baseline = present_answer(run.corpus(), trace, verified=False)
        assert v == trace["tableCitations"]
        assert v["openings"] == baseline["openings"] == []
        source = set()
        for s in run.visible_sources(trace):
            d = s["document"]
            lo = s["start_line"]
            hi = s["end_line"]
            assert docs[d][lo - 1 : hi] == s["text"].splitlines()
            source.update((d, n) for n in range(lo, hi + 1))
        cited, _ = literal(trace["answer"], docs, source)
        result.append(
            dict(
                id=q["id"],
                kind="fiction" if q["id"].startswith("F") else "license",
                existingEvidenceCited=all((q["document"], n) in cited for n in q["lines"]),
                linksAdded=0,
                toolCalls=len(trace["calls"]),
                elapsedSeconds=trace["elapsedSeconds"],
                usage=trace["usage"],
                answer=trace["answer"],
            )
        )
        print(args.tier, q["id"], "neutral", flush=True)
    dest = out / args.tier / "summary.json"
    if args.verify:
        assert result == run.read(dest)
    else:
        run.save(dest, result)


if __name__ == "__main__":
    main()
