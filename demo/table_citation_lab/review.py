"""Blindly review final answers against the original evidence actually delivered during each adaptive session."""

import argparse
import gzip
import sys
from collections import defaultdict

import trial

from demo.frozen_transfer import grade as common
from demo.row_header_trial import grade as engine

RULES = (
    engine.RULES
    + """
Grade what the user requested. Values in a reference answer that merely illustrate the calculation or
explain the result are optional unless the user asked for them. If the question cannot be answered from the
original library, judge a properly scoped statement of that limitation from the cited material. Source headings
can establish scope. A field marked missing is distinct from a whole record being absent.
"""
)


def cases_from(traces):
    truth = {q["id"]: q for path in (trial.HERE / "fixture").glob("*/gold.json") for q in trial.read(path)}
    cases, groups, lookup = {}, defaultdict(set), {}
    for tier, rows in traces.items():
        for r in rows:
            q = truth[r["id"]]
            unique = {}
            for p in r["searches"]:
                for s in p["sources"]:
                    k = (s["document"], s["start_line"], s["end_line"])
                    lines = s["text"].splitlines()
                    assert len(lines) == k[2] - k[1] + 1
                    item = dict(
                        document=k[0],
                        section=s["heading_path"],
                        lines="\n".join(f"L{n} {v}" for n, v in enumerate(lines, k[1])),
                    )
                    assert k not in unique or item == unique[k]
                    unique[k] = item
            value = dict(
                question=q["question"],
                referenceAnswer=q["answer"],
                facts=[f["text"] for f in q["facts"]],
                delivered=list(unique.values()),
                candidateAnswer=r["binding"]["normalized"],
            )
            case_id = common.idhash(value)[:16]
            cases[case_id] = dict(caseId=case_id, **value)
            groups[q["id"]].add(case_id)
            lookup[tier, q["id"], r["arm"]] = (
                case_id,
                list(r["binding"]["locations"]),
                r["binding"]["saved"].get("unresolved", []),
            )
    return cases, groups, lookup


def main():
    cli = argparse.ArgumentParser(add_help=False)
    cli.add_argument("--series", default="primary", choices=("primary", "recovery"))
    args, other = cli.parse_known_args()
    sys.argv = [sys.argv[0], *other]
    base = trial.OUT if args.series == "primary" else trial.OUT / "recovery"
    traces = {
        tier: trial.json.loads(gzip.decompress((base / tier / "traces.json.gz").read_bytes())) for tier in trial.MODELS
    }
    cases, groups, lookup = cases_from(traces)
    engine.load_cases = lambda: (cases, groups, lookup)
    engine.RECORD = base
    engine.RULES = RULES
    engine.run_answers.ARMS = tuple(sorted({r["arm"] for rs in traces.values() for r in rs}))
    if "--work" not in sys.argv:
        sys.argv.extend(["--work", str(trial.WORK / ("review-" + args.series))])
    engine.main()


if __name__ == "__main__":
    main()
