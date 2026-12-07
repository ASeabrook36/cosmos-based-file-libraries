"""Review fully delivered contiguous citation ranges across fixed-packet and native worksheet comparisons."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from contiguous_review import prepare_union_evidence, review_union
from quota_cli import check_login, digest, encode, load, save
from replay_citation_review import replay_review
from run_native_context import canonical, evidence
from run_pilot import citations, delivered_span, original_rows, slug
from run_source_context import JUDGE, configure_model

from fli_demo.section_discovery import load_sections


def original(run, study, trial):
    method = trial.get("config", trial.get("method"))
    key = slug((trial["id"], method, trial["repeat"]))
    folder = run / trial["model"]
    answer = load(folder / "answers" / (key + ".json"))
    assert answer["answer"] == trial["answer"] and answer["arm"] == method
    if "config" in trial:
        trace = load(folder / "native" / key / "trace.json")
        assert trace["eventsSHA256"] == trial["eventsSHA256"] and trace["answer"] == answer["answer"]
        assert trace["eventsSHA256"] == digest((folder / "native" / key / "events.jsonl").read_bytes())
        packets = [p for call in trace["calls"] if (p := evidence(call)) is not None]
        assert [digest(encode(p).encode()) for p in packets] == [
            c["packetSHA256"] for c in trial["calls"] if not c.get("error")
        ]
    else:
        import json

        source = (folder / "fixed-decisions" / key / "input.txt").read_text().rsplit("\n", 1)[-1]
        packet = json.loads(source)["evidence"]
        assert digest(encode(packet).encode()) == study["freeze"]["packets"][method][trial["id"]]
        packets = [packet]
    assert [canonical(p) for p in packets] == [o["result"] for o in answer["observations"]]
    return method, list(original_rows(answer))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("study", "run", "input", "output", "quota-state"):
        ap.add_argument("--" + key, required=True, type=Path)
    ap.add_argument("--until", type=datetime.fromisoformat, required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--screen", action="store_true", help="Only identify spanning citations, without a model call")
    ap.add_argument(
        "--offline",
        action="store_true",
        help="Verify original judge events and replay all decisions without model access",
    )
    args = ap.parse_args()
    corpus = args.study / "corpus"
    primary = load(args.input)
    manifest = primary["freeze"]["manifest"]
    gold_path = args.study / "evaluation/gold.json"
    assert digest(gold_path.read_bytes()) == manifest["goldSHA256"]
    assert {p.name: digest(p.read_bytes()) for p in corpus.glob("*.md")} == manifest["documents"]
    gold = {q["id"]: q for q in load(gold_path)}
    sections = {s.reference: s for s in load_sections(corpus)}
    if not args.screen and not args.offline:
        check_login()
        configure_model(JUDGE)

    def process(t):
        method, rows = original(args.run, primary, t)
        result = {
            "id": t["id"],
            "arm": method,
            "model": t["model"],
            "repeat": t["repeat"],
            "strict": t["pass"],
            "pass": t["pass"],
        }
        invalid = {r for r in citations(t["answer"]) if not delivered_span(r, rows)}
        if "invalidCitations" in t:
            assert invalid == {tuple(r) for r in t["invalidCitations"]}
        if not invalid:
            return result
        assert not t["pass"]
        _, spanning, unseen = prepare_union_evidence(gold[t["id"]], t["answer"], rows, corpus, sections)
        assert set(spanning) | set(unseen) == invalid
        result.update(spanning=spanning, invalid=unseen)
        if spanning and not unseen and not args.screen:
            case = gold[t["id"]]
            work = args.run / "union-review"
            if args.offline:
                result["review"] = replay_review(case, t["answer"], rows, corpus, work, sections)
            else:
                result["review"] = review_union(
                    case, t["answer"], rows, corpus, work, args.quota_state, args.until, sections
                )
            result["pass"] = result["review"]["pass"]
        return result

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(process, primary["trials"]))
    sums = defaultdict(dict)
    for model, method in sorted({(r["model"], r["arm"]) for r in rows}):
        sub = [r for r in rows if (r["model"], r["arm"]) == (model, method)]
        sums[model][method] = {
            "trials": len(sub),
            "strict": sum(r["strict"] for r in sub),
            "continuous": sum(r["pass"] for r in sub),
            "eligible": sum(bool(r.get("spanning")) and not r["invalid"] for r in sub),
        }
    if not args.screen:
        save(
            args.output,
            {
                "primarySHA256": digest(args.input.read_bytes()),
                "adapterSHA256": digest(Path(__file__).read_bytes()),
                "alternateGraderSHA256": digest(Path(__file__).with_name("contiguous_review.py").read_bytes()),
                "scope": (
                    "Re-review only citations crossing fully delivered original result boundaries, "
                    "with zero unseen lines. All other original grades are retained."
                ),
                "byModel": sums,
                "trials": rows,
            },
        )
    print(encode(sums))


if __name__ == "__main__":
    main()
