"""Compare four separately metered native paths on their paired original questions and files."""

import gzip
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.capability_panel import results
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.hierarchy_navigation.trial import interactive

from . import bank, run, select

ARMS = ("static", "verified", "flat", "nearby")
MODEL_NAMES = {"luna": "Luna", "sol": "Sol"}


def metrics(rows):
    return dict(
        n=len(rows),
        correct=sum(r["correct"] for r in rows),
        supported=sum(r["supported"] for r in rows),
        successfulTypes=dict(Counter(x["kind"] for r in rows for x in r["successful"])),
        sessionsWithNoRead=sum(not r["successful"] for r in rows),
        failedCalls=sum(len(r["errors"]) for r in rows),
        attemptedCalls=sum(len(r["errors"]) + len(r["successful"]) for r in rows),
        whollyRepeatedOpens=sum(r["whollyRepeatedOpens"] for r in rows),
        meanOriginalTokens=round(mean(r["evidenceTokens"] for r in rows), 1),
        meanMenuTokens=round(mean(r["menuTokens"] for r in rows), 1),
        meanApplicationTokens=round(mean(r["applicationTokens"] for r in rows), 1),
        medianLocalMs=round(median(r["lookupMs"] for r in rows), 2),
        medianSeconds=round(median(r["retryInclusiveSeconds"] for r in rows), 2),
        medianSuccessfulAttemptSeconds=round(median(r["successfulAttemptSeconds"] for r in rows), 2),
        providerAttempts=sum(r["providerAttempts"] for r in rows),
        casesWithRetries=sum(r["providerAttempts"] > 1 for r in rows),
        meanSeconds=round(mean(r["retryInclusiveSeconds"] for r in rows), 2),
        meanInput=round(mean(r["usage"]["input_tokens"] for r in rows), 1),
        meanCachedInput=round(mean(r["usage"]["cached_input_tokens"] for r in rows), 1),
        meanOutput=round(mean(r["usage"]["output_tokens"] for r in rows), 1),
        meanProviderTokens=round(mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows), 1),
    )


def billing(out):
    guard = study.read(out / "quota-guard.json")
    logs = defaultdict(list)
    for path in (out / "sessions").rglob("receipt.json"):
        item = study.read(path)
        if "usage" not in item:
            final = item["attempts"][-1]["n"]
            wire = gzip.decompress((path.parent / f"events-{final}.jsonl.gz").read_bytes())
            metered = interactive.extract(wire)["usages"]
            assert len(metered) == 1
            item = {**item, "usage": metered[0]}
        logs[path.relative_to(out / "sessions").parts[0]].append(item)
    phases = {
        typ: dict(
            sessions=len(items),
            attempts=sum(len(r["attempts"]) for r in items),
            aggregateSeconds=round(sum(a["elapsedMs"] for r in items for a in r["attempts"]) / 1000, 2),
            **{k: sum(r["usage"][k] for r in items) for k in ("input_tokens", "cached_input_tokens", "output_tokens")},
        )
        for typ, items in logs.items()
    }
    assert sum(v["attempts"] for v in phases.values()) == guard["providerAttemptReceipts"]
    failed = [study.read(p) for p in (out / "transport-archive").rglob("archive.json")]
    if failed:
        phases["archived incomplete transport"] = dict(
            sessions=len(failed),
            attempts=sum(r["attempts"] for r in failed),
            aggregateSeconds=round(sum(r["elapsedMs"] for r in failed) / 1000, 2),
            input_tokens=None,
            cached_input_tokens=None,
            output_tokens=None,
        )
    assert guard["guardObservations"] >= sum(v["attempts"] for v in phases.values())
    return dict(phases=phases, observations=guard["guardObservations"], cutoff=guard["cutoffPercent"])


def timing(stage, rows):
    answers = {(v["tier"], v["id"], v["arm"]): v for v in study.read(stage / "answers.json")}
    prior = defaultdict(list)
    for f in (stage / "transport-archive").rglob("archive.json"):
        archived = study.read(f)
        prior[archived["case"]].append(archived)
    for r in rows:
        a = answers[r["tier"], r["id"], r["arm"]]
        where = a["receipt"]
        receipt = study.read(stage / "sessions" / where / "receipt.json")
        r["providerAttempts"] = len(receipt["attempts"]) + sum(v["attempts"] for v in prior[where])
        r["successfulAttemptSeconds"] = (receipt["attempts"][-1]["elapsedMs"] + r["lookupMs"]) / 1000
        r["retryInclusiveSeconds"] = r["totalSeconds"] + sum(v["elapsedMs"] for v in prior[where]) / 1000
    return rows


def compile_results():
    path = select.OUT / "independent-audit" / "audit.json"
    ref = study.read(select.OUT / "original-reference.json")
    audit = study.read(path)
    assert audit["officialTargets"] == study.filehash(select.OUT / "original-reference.json")
    audited = {r["id"]: r["classification"] for r in audit["rows"]}
    stages = [bank.MAIN, bank.ORDINARY]
    with bank.mapped(), run.active_file_prompt():
        rows = [x for stage in stages for x in timing(stage, results.collect(stage))]
    groups = {
        "human": {r["id"] for r in ref if r["family"] != "contract"},
        "all": {r["id"] for r in ref},
        **{g: {r["id"] for r in ref if r["family"] == g} for g in ("privacy", "government", "contract")},
        "positive privacy key": {r["id"] for r in ref if r["family"] == "privacy" and r["originalEvidence"]},
        "empty privacy key": {r["id"] for r in ref if r["family"] == "privacy" and not r["originalEvidence"]},
        "negative contract key": {r["id"] for r in ref if r["family"] == "contract" and not r["originalEvidence"]},
        "audited valid only": {k for k, v in audited.items() if v == "valid"},
        "all except audited questionable": {r["id"] for r in ref if audited.get(r["id"], "valid") == "valid"},
    }
    pairs = defaultdict(dict)
    source = {r["id"]: r["document"] for r in ref}
    for r in rows:
        assert r["arm"] not in pairs[r["tier"], r["id"]]
        pairs[r["tier"], r["id"]][r["arm"]] = r
    assert len(pairs) == 80 and all(set(z) == set(ARMS) for z in pairs.values())
    data = {}
    for scope, ids in groups.items():
        if not ids:
            continue
        by_tier = {}
        for t in ("both", *study.native.MODELS):
            subset = {k: v for k, v in pairs.items() if k[1] in ids and (t == "both" or k[0] == t)}
            by_tier[t] = dict(
                arms={a: metrics([v[a] for v in subset.values()]) for a in ARMS},
                paired={b: analysis.paired(subset, b, "verified", source) for b in ("static", "flat", "nearby")},
            )
        data[scope] = by_tier
    receipts = {
        st.name: {
            n: study.filehash(st / n) for n in ("freeze.json", "answers.json", "reviews.json", "quota-guard.json")
        }
        for st in stages
    }
    return dict(
        metrics=data,
        sourceAudit=study.filehash(path),
        nativeReceipts=receipts,
        billing={st.name: billing(st) for st in stages},
        rows=rows,
    )


def render(d):
    mats = d["metrics"]
    body = [
        "# Verified reading menus on previously unused policy, government and contract files",
        (
            "Each of the two models answered 32 original user questions (16 privacy policies and 16 "
            "public-service pages) and eight additional expert-authored contract hypotheses. Each "
            "question had a different active file. All four paths knew its identity. Human questions "
            "form the primary estimate. Each paired interval resamples original files within family and "
            "keeps both models together."
        ),
        (
            "The interactive readers received identical ranked excerpts and the same two-attempt read "
            "tool. Verified menus showed applicable operations and source-token prices per hit. Flat "
            "and nearby readers instead spent their allowance in a single response. All paths had the "
            "same 1,200-token ceiling. Each of the 16 government files had usable authored structure. "
            "The other 24 released files contained transcripts without retained section markup. Only "
            "one of 40 cases would change the menu solely by switching from a file-wide to a per-hit "
            "list at equal prices, below the eight-file threshold to test that isolated change."
        ),
        "## Human questions",
        table(
            [
                "Interface",
                "Model",
                "Fully supported / 32",
                "Correct / 32",
                "Mean source tokens",
                "Mean input / cached / output tokens",
                "Median end-to-end s",
            ],
            [
                [
                    a,
                    MODEL_NAMES[t],
                    s["supported"],
                    s["correct"],
                    s["meanOriginalTokens"],
                    f"{s['meanInput']} / {s['meanCachedInput']} / {s['meanOutput']}",
                    s["medianSeconds"],
                ]
                for a in ARMS
                for t in MODEL_NAMES
                for s in [mats["human"][t]["arms"][a]]
            ],
        ),
        "## Fully supported answers by family",
        table(
            ["Cases (both tiers)", "General menu", "Verified menu", "Flat", "Nearby"],
            [
                [
                    f"{k} ({mats[k]['both']['arms']['static']['n']})",
                    *[mats[k]["both"]["arms"][a]["supported"] for a in ARMS],
                ]
                for k in (
                    "all",
                    "human",
                    "government",
                    "privacy",
                    "positive privacy key",
                    "empty privacy key",
                    "contract",
                    "negative contract key",
                    "audited valid only",
                    "all except audited questionable",
                )
                if k in mats
            ],
        ),
        "## Verified menu against controls",
        table(
            ["Population", "Control", "Wins / losses / ties", "Change, pp", "95% source-cluster interval, pp"],
            [
                [k, b, f"{v['wins']} / {v['losses']} / {v['ties']}", v["gainPP"], str(v["pairedClusterBootstrap95PP"])]
                for k in ("human", "all", "government", "privacy", "contract")
                for b, v in mats[k]["both"]["paired"].items()
            ],
        ),
        "## Tool behavior on all 40 files",
        table(
            ["Menu", "Model", "Opens by type", "Unsuccessful attempts", "No successful read / 40", "Mean menu tokens"],
            [
                [
                    a,
                    MODEL_NAMES[t],
                    ", ".join(f"{k} {n}" for k, n in v["successfulTypes"].items()),
                    v["failedCalls"],
                    v["sessionsWithNoRead"],
                    v["meanMenuTokens"],
                ]
                for a in ("static", "verified")
                for t in MODEL_NAMES
                for v in [mats["all"][t]["arms"][a]]
            ],
        ),
        "## Provider latency and recovery",
        table(
            [
                "Reader",
                "Model",
                "Provider attempts for 40 answers",
                "Cases with retries",
                "Median final successful attempt and lookup, seconds",
                "Median retry-inclusive seconds",
            ],
            [
                [
                    a,
                    MODEL_NAMES[t],
                    v["providerAttempts"],
                    v["casesWithRetries"],
                    v["medianSuccessfulAttemptSeconds"],
                    v["medianSeconds"],
                ]
                for a in ARMS
                for t in MODEL_NAMES
                for v in [mats["all"][t]["arms"][a]]
            ],
        ),
        "## Trial accounting",
        table(
            [
                "Stage",
                "Phase",
                "Distinct sessions",
                "Provider attempts",
                "Input",
                "Cached input",
                "Output",
                "Sum of session seconds",
            ],
            [
                [
                    st,
                    phase,
                    v["sessions"],
                    v["attempts"],
                    v["input_tokens"],
                    v["cached_input_tokens"],
                    v["output_tokens"],
                    v["aggregateSeconds"],
                ]
                for st, b in d["billing"].items()
                for phase, v in b["phases"].items()
            ],
        ),
        (
            "Cached tokens are included in input. Session wall time includes hosted model and local "
            "tool work; ordinary search latency per arm uses the common lookup plus the combined "
            "packing cost for both controls, a conservative upper bound. The account guard recorded "
            "every provider attempt. These totals describe included Codex sessions and provide no Azure "
            "price estimates."
        ),
        (
            "The graded answers used historical benchmark references and the exact originals each model "
            "saw. The judges allowed genuine source-backed alternatives. Four policy questions had zero "
            "marked relevant sentences and remained in all results. The three negative contract keys "
            "use a published absence classification. The separate 15-file blind source audit records "
            "reference weaknesses. All files were active at query time. Whole-library discovery, modern "
            "policy advice and other source formats need separate evidence."
        ),
    ]
    return "\n\n".join(body) + "\n"


if __name__ == "__main__":
    result = compile_results()
    study.write_once(bank.MAIN / "replication-results.json", result)
    (bank.MAIN / "replication-results.md").write_text(render(result))
