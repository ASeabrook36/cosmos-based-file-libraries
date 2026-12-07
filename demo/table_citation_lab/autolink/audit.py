"""Check compact-versus-automatic source coverage on identical queries and compare the realized trajectories."""

from __future__ import annotations

import argparse
import gzip
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
# Import the primary's exact quote-in-source definition, without shadowing this audit.py.
import importlib.util  # noqa: E402

from demo.table_citation_lab.autolink import run  # noqa: E402
from fli_demo.file_library_mcp import covered  # noqa: E402

spec = importlib.util.spec_from_file_location("primary_table_evidence_audit", HERE.parent / "audit.py")
primary = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(HERE.parent))
spec.loader.exec_module(primary)
base = run.base


def check_query(family, compact, auto, query):
    control = base.public_packet(compact, "compact", query)
    new = base.public_packet(auto, "compact", query)
    n = len(control["sources"])
    assert new["sources"][:n] == control["sources"] and new["metadata"] == control["metadata"]
    extra = new["sources"][n:]
    rows = []
    if extra:
        coords = covered(extra)
        old = covered(control["sources"])
        assert not (coords & old)
        selected = auto.select(query)
        assert 1 <= len(selected) <= 3 and len({auto.local.tables[k].key for k in selected}) == 1
        assert coords == ({*selected, auto.local.tables[selected[0]].key} - old)
        for doc, line in selected:
            orig = (run.FIXTURE / family / "originals" / doc).read_bytes()
            original = orig.decode().splitlines()
            head = base.previous.original_header(original, line)
            assert (doc, head) in (coords | old)
            alias = new["labels"][doc][str(line)]
            target = auto.citation_aliases.canonical(alias)
            opened = auto.call("open_row_citation", {"citation": target})
            for src, expected in zip(opened["sources"], [head, line], strict=True):
                assert src["start_line"] == src["end_line"] == expected and src["document"] == doc
                assert src["source_sha256"] == base.sha(orig) and src["text"].splitlines() == [original[expected - 1]]
            rows.append({"document": doc, "row": line, "header": head})
    return (
        control,
        new,
        dict(
            suppliedRows=rows,
            appendedSourceBytes=sum(len(s["text"].encode()) for s in extra),
            addedViewTokens=new["viewTokens"] - control["viewTokens"],
        ),
    )


def openings():
    records = []
    for p in sorted(run.FIXTURE.glob("*/gold.json")):
        family = p.parent.name
        for q in base.read(p):
            with run.server_for(family, "compact") as c, run.server_for(family, "auto") as a:
                before, after, record = check_query(family, c, a, q["question"])
            bf = primary.covers(q, before["sources"])
            af = primary.covers(q, after["sources"])
            records.append(
                dict(
                    id=q["id"],
                    family=family,
                    before=sum(bf),
                    after=sum(af),
                    facts=len(bf),
                    compactComplete=all(bf),
                    autoComplete=all(af),
                    **record,
                )
            )
    summary = {
        "questions": len(records),
        "autoAdditions": sum(bool(r["suppliedRows"]) for r in records),
        "compactComplete": sum(r["compactComplete"] for r in records),
        "autoComplete": sum(r["autoComplete"] for r in records),
        "compactFacts": sum(r["before"] for r in records),
        "autoFacts": sum(r["after"] for r in records),
        "totalFacts": sum(r["facts"] for r in records),
        "addedViewTokens": sum(r["addedViewTokens"] for r in records),
    }
    print(base.json.dumps(summary))
    base.save(run.OUT / "opening-audit.json", {"summary": summary, "cases": records})


def compare_histories(trace):
    paired = {}
    for r in trace:
        history = []
        for i, t in enumerate(r["turns"]):
            prompt = base.prompt(r["question"], r["searches"][: i + 1], base.MAX_FOLLOW - i).encode()
            assert base.sha(prompt) == t["inputSHA256"]
            choice = t["decision"]
            # Preserve the final action type. The answer prose is tested separately.
            action = choice if not choice or choice["type"] != "answer" else {"type": "answer"}
            history.append((prompt, t["schemaSHA256"], action, t.get("failure")))
        paired.setdefault(r["id"], {})[r["arm"]] = (history, r["answer"].encode())
    out = []
    for qid, variants in sorted(paired.items()):
        (compact, ca), (auto, aa) = variants["compact"], variants["auto"]
        out.append(
            dict(
                id=qid,
                openingPromptIdentical=compact[0][0] == auto[0][0],
                promptsAndActionsIdentical=compact == auto,
                answerBytesIdentical=ca == aa,
                allIncludingAnswerIdentical=compact == auto and ca == aa,
            )
        )
    return out


def analyze(tier):
    dest = run.OUT / tier
    trace = json.loads(gzip.decompress((dest / "traces.json.gz").read_bytes()))
    gold = {q["id"]: q for p in run.FIXTURE.glob("*/gold.json") for q in base.read(p)}
    cases = []
    for r in trace:
        with run.server_for(r["family"], "compact") as c, run.server_for(r["family"], "auto") as a:
            additions = []
            for p in r["searches"]:
                before, after, audit = check_query(r["family"], c, a, p["query"])
                actual = after if r["arm"] == "auto" else before
                assert base.timing_free(p) == base.timing_free(actual)
                additions.append(audit)
            for alias, target in r["binding"]["saved"]["citations"].items():
                opened = c.call("open_row_citation", {"citation": alias, "binding": r["binding"]["saved"]})
                assert opened == a.call("open_row_citation", {"citation": target})
        q = gold[r["id"]]
        facts = primary.covers(q, [s for p in r["searches"] for s in p["sources"]])
        cases.append(
            dict(
                id=r["id"],
                family=r["family"],
                arm=r["arm"],
                complete=all(facts),
                factsDelivered=sum(facts),
                servedQueries=len(additions),
                sameQueryChecks=additions,
                turns=len(r["turns"]),
                usage=r["usage"],
                elapsedMs=r["elapsedMs"],
                failure=r["failure"],
                unresolved=r["binding"]["saved"]["unresolved"],
            )
        )
    summary = {}
    for arm in ("compact", "auto"):
        part = [c for c in cases if c["arm"] == arm]
        usage = Counter()
        for c in part:
            usage.update(c["usage"])
        summary[arm] = dict(
            cases=len(part),
            finalComplete=sum(c["complete"] for c in part),
            finalFacts=sum(c["factsDelivered"] for c in part),
            usage=dict(usage),
            turns=sum(c["turns"] for c in part),
            failures=dict(Counter(c["failure"] for c in part if c["failure"])),
            unresolvedAliases=sum(len(c["unresolved"]) for c in part),
            medianElapsedMs=statistics.median(c["elapsedMs"] for c in part),
            queriesThatWouldAppend=sum(bool(a["suppliedRows"]) for c in part for a in c["sameQueryChecks"]),
            queryRowPairsChecked=sum(len(a["suppliedRows"]) for c in part for a in c["sameQueryChecks"]),
        )
    meter = [base.read(p) for p in sorted((base.WORK / "autolink" / tier / "meter").glob("*.json"))]
    if meter:
        assert len(meter) >= sum(len(t["attempts"]) for r in trace for t in r["turns"])
        assert all(
            m["limitId"] == "codex"
            and m["spendControlReached"] is False
            and all(w["usedPercent"] < base.model.prior.USAGE_CEILING for w in (m["primary"], m["secondary"]) if w)
            for m in meter
        )
        base.save(dest / "quota-readings.json", meter)
    pairs = compare_histories(trace)
    summary["identicalHistories"] = {
        "pairs": len(pairs),
        **{
            k: sum(p[k] for p in pairs)
            for k in (
                "openingPromptIdentical",
                "promptsAndActionsIdentical",
                "answerBytesIdentical",
                "allIncludingAnswerIdentical",
            )
        },
    }
    base.save(dest / "evidence-audit.json", {"summary": summary, "cases": cases, "pairedHistories": pairs})
    print(tier, base.json.dumps(summary))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", choices=base.MODELS)
    args = cli.parse_args()
    if args.tier:
        analyze(args.tier)
    else:
        openings()
