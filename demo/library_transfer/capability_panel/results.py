"""Join signed original packets, accepted and rejected native opens, provider usage and blind support."""

import gzip
import json
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row
from demo.library_transfer.reader.engine import tokens

from . import fixtures, prepare, service

STAGES = ("capability-menu-independent", "capability-menu-granularity", "capability-menu-passages")
NAMES = {
    "static": "General tool descriptions",
    "exhaustive": "Every hit and action",
    "verified": "Per-hit actions and price",
    "filewide": "File-wide actions, fixed ceiling",
    "regionwide": "Per-hit actions, fixed ceiling",
    "flat": "Single return, ordinary passages",
    "nearby": "Single return, passages and neighbors",
}


def ranges(items):
    by = defaultdict(list)
    for s in items:
        for i, part in enumerate(s["text"].splitlines(), s["start_line"]):
            if not part:
                continue
            key = (s["document"], i)
            by[key].append(part)
    return by


def collect(out):
    design, neutral = study.verify_seal(out)
    answers = {(a["tier"], a["id"], a["arm"]): a for a in study.read(out / "answers.json")}
    grades = study.read(out / "reviews.json")
    assert grades["answersSHA256"] == study.filehash(out / "answers.json")
    bank = study.read(prepare.OUT / "bank.json")["queries"]
    times = {v["id"]: v for v in study.read(prepare.OUT / "local-timing.json")["queryTimings"]}
    rows = []
    for z in grades["rows"]:
        t, q, arm = z["tier"], z["id"], z["arm"]
        a = answers[t, q, arm]
        question = neutral[q]
        pkt = question[arm]
        ops = bank[q]["hits"]
        err, success = [], []
        followups = a.get("followups", [])
        parts = list(pkt["sources"])
        bytes_added, source_used, menus = 0, pkt["tokens"], pkt.get("menuTokens", 0)
        double = 0
        if "followups" in a:
            receipt = out / "sessions" / a["receipt"]
            final = len(study.read(receipt / "receipt.json")["attempts"])
            for ln in gzip.decompress((receipt / f"events-{final}.jsonl.gz").read_bytes()).splitlines():
                if not ln.startswith(b"{"):
                    continue
                x = json.loads(ln)
                it = x.get("item", {})
                if x["type"] == "item.completed" and it.get("type") == "mcp_tool_call":
                    args = it.get("arguments", {})
                    ok = (
                        it.get("status") == "completed"
                        and not it.get("error")
                        and not (it.get("result") or {}).get("isError")
                    )
                    if ok:
                        success.append(args)
                    else:
                        err.append({"args": args, "reason": (it.get("result") or {}).get("content") or it.get("error")})
            assert success == [f["args"] for f in followups]
            assert len(err) + len(success) == a["attemptedCalls"]
            for f in followups:
                body = f["packet"]
                previous = ranges(parts)
                added = sum(
                    len(piece)
                    for loc, values in ranges(body["sources"]).items()
                    for piece in values
                    if not any(piece in old for old in previous[loc])
                )
                double += not added
                bytes_added += added
                source_used += body["tokens"]
                parts.extend(body["sources"])
            application = tokens(prepare.prompt(question, arm)) + source_used - pkt["tokens"]
            retrieval_ms = times[q]["lookupAndMenuMs"]
        else:
            application = tokens(study.native.prompt(question["question"], pkt["text"]))
            # Both control packets were prepared in a common operation. This is a conservative upper bound per arm.
            retrieval_ms = times[q]["commonRetrievalMs"] + times[q]["additionalPackingBothOrdinaryMs"]
        available = set(k for d in ops.values() for k in d)
        applied = set(x["kind"] for x in success)
        rows.append(
            {
                "tier": t,
                "id": q,
                "arm": arm,
                "genre": question["genre"],
                "scope": question["scope"],
                "document": question["document"],
                "supported": z["supported"],
                "correct": z["correct"],
                "availableKinds": sorted(available),
                "successful": success,
                "errors": err,
                "tableAvailableIgnored": "table" in available and "table" not in applied,
                "sectionAvailableIgnored": "section" in available and "section" not in applied,
                "whollyRepeatedOpens": double,
                "additionalUnseenLineCharacters": bytes_added,
                "evidenceTokens": source_used,
                "menuTokens": menus,
                "applicationTokens": application,
                "nativeSeconds": a["elapsedMs"] / 1000,
                "lookupMs": retrieval_ms,
                "totalSeconds": a["elapsedMs"] / 1000 + retrieval_ms / 1000,
                "usage": a["usage"],
            }
        )
    return rows


def report():
    rows, receipts = [], {}
    for stage in STAGES:
        out = study.root_for(stage)
        if (out / "reviews.json").exists():
            rows.extend(collect(out))
            receipts[stage] = study.filehash(out / "reviews.json")
    arms = list(dict.fromkeys(r["arm"] for r in rows))
    pairs = defaultdict(dict)
    docs = {}
    for r in rows:
        pairs[r["tier"], r["id"]][r["arm"]] = r
        docs[r["id"]] = r["document"]
    assert rows and all(set(v) == set(arms) for v in pairs.values())
    contrasts = [
        ("verified", b) for b in ("static", "exhaustive", "filewide", "regionwide", "flat", "nearby") if b in arms
    ]
    if "filewide" in arms:
        contrasts.append(("regionwide", "filewide"))
    metrics, compares = {}, {}
    scopes = {
        **{k: [r for r in rows if r["genre"] == k] for k in ("financial", "scientific", "fiction")},
        "all": rows,
        "table available": [r for r in rows if "table" in r["availableKinds"]],
        "whole library": [r for r in rows if r["scope"] == "whole-library"],
        "active file": [r for r in rows if r["scope"] == "active-file"],
    }
    for scope, visible in scopes.items():
        if not visible:
            continue
        selected = {r["id"] for r in visible}
        for x, b in contrasts:
            compares[f"{scope}/{x}/{b}"] = analysis.paired(
                {k: v for k, v in pairs.items() if k[1] in selected}, b, x, docs
            )
        for t in study.native.MODELS:
            for arm in arms:
                subset = [r for r in visible if r["tier"] == t and r["arm"] == arm]
                metrics[f"{scope}/{t}/{arm}"] = {
                    "n": len(subset),
                    "supported": sum(r["supported"] for r in subset),
                    "correct": sum(r["correct"] for r in subset),
                    "opened": dict(Counter(v["kind"] for r in subset for v in r["successful"])),
                    "zeroSuccessful": sum(not r["successful"] for r in subset),
                    "twoSuccessful": sum(len(r["successful"]) == 2 for r in subset),
                    "attemptErrors": sum(len(r["errors"]) for r in subset),
                    "questionsWithErrors": sum(bool(r["errors"]) for r in subset),
                    "whollyRepeatedOpens": sum(r["whollyRepeatedOpens"] for r in subset),
                    "tableAvailableIgnored": sum(r["tableAvailableIgnored"] for r in subset),
                    "sectionAvailableIgnored": sum(r["sectionAvailableIgnored"] for r in subset),
                    **{
                        k: round(mean(r[k] for r in subset), 2)
                        for k in ("evidenceTokens", "menuTokens", "applicationTokens")
                    },
                    "medianLocalMs": round(median(r["lookupMs"] for r in subset), 2),
                    "medianTotalSeconds": round(median(r["totalSeconds"] for r in subset), 2),
                    **{
                        k: round(mean(r["usage"][k] for r in subset), 1)
                        for k in ("input_tokens", "cached_input_tokens", "output_tokens")
                    },
                }
    result = {
        "reviewSHA256": receipts,
        "questions": len(docs),
        "originals": len(set(docs.values())),
        "arms": arms,
        "comparison": compares,
        "metrics": metrics,
        "rows": rows,
    }
    target = prepare.OUT / f"results-{len(arms)}-arms.json"
    study.write_once(target, result)
    render(result, target)


def render(r, target):
    p = study.read(fixtures.OUT / "selection.json")
    timing = study.read(prepare.OUT / "local-timing.json")
    rows = r["rows"]
    m = r["metrics"]
    body = [
        "# Do agents use reading tools that fit the source?",
        "",
        f"Both models answered the same {r['questions']} original questions over {len(p['sources'])} fresh files "
        f"and {sum(x['words'] for x in p['sources'].values()):,} words. The sources were eight company filing "
        "pages containing both original tables and prose, eight scientific papers with published section names, "
        "and eight works of fiction. Four independently identifiable story questions searched the whole library. "
        "The other 20 kept the active document supplied by their benchmark.",
        "",
        "All tool menus begin with identical verbatim hits. The same read operation can open nearby text, the current "
        "source section, or a verified table row and its headers. Every request, including an unavailable action, "
        "uses one of two attempts. A read costs up to 480 tokens, with 1,200 allowed including the opening. "
        "The verified menu advertises only supported actions for the specific hit, with exact source prices.",
        "",
        table_row(
            [
                "Interface",
                "Fully supported Luna / Sol",
                "Correct Luna / Sol",
                "Mean evidence tokens Luna / Sol",
                "Mean menu tokens",
                "Total time seconds Luna / Sol",
                "Mean input Luna / Sol",
                "Mean output Luna / Sol",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for arm in NAMES:
        if arm not in r["arms"]:
            continue
        v = [m["all/" + t + "/" + arm] for t in ("luna", "sol")]

        def metric(k, values):
            return " / ".join(str(w[k]) for w in values)

        body.append(
            table_row(
                [
                    NAMES[arm],
                    metric("supported", v),
                    metric("correct", v),
                    metric("evidenceTokens", v),
                    v[0]["menuTokens"],
                    metric("medianTotalSeconds", v),
                    metric("input_tokens", v),
                    metric("output_tokens", v),
                ]
            )
        )
    body.extend(
        [
            "",
            "## What the models chose",
            "",
            table_row(
                [
                    "Menu",
                    "Nearby / section / table opens",
                    "Failed attempts",
                    "Sessions stopping at opening",
                    "Sessions ignoring available table read",
                    "Sessions ignoring available section read",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
        ]
    )
    for arm in NAMES:
        if arm not in r["arms"] or arm in ("flat", "nearby"):
            continue
        subset = [v for v in rows if v["arm"] == arm]
        c = Counter(v["kind"] for z in subset for v in z["successful"])
        body.append(
            table_row(
                [
                    NAMES[arm],
                    " / ".join(str(c[k]) for k in service.KINDS),
                    sum(len(v["errors"]) for v in subset),
                    sum(not v["successful"] for v in subset),
                    sum(v["tableAvailableIgnored"] for v in subset),
                    sum(v["sectionAvailableIgnored"] for v in subset),
                ]
            )
        )
    body.extend(
        [
            "",
            "## Paired changes in full support",
            "",
            table_row(
                ["Candidate", "Comparison", "Wins / losses", "Change in points", "95% interval across original files"]
            ),
            table_row(["---", "---", "---:", "---:", "---:"]),
        ]
    )
    for key, value in r["comparison"].items():
        scope, arm, base = key.split("/")
        if scope != "all":
            continue
        lo, hi = value["pairedClusterBootstrap95PP"]
        body.append(
            table_row(
                [
                    NAMES[arm],
                    NAMES[base],
                    f"{value['wins']} / {value['losses']}",
                    f"{value['gainPP']:+.2f}",
                    f"{lo:+.2f} to {hi:+.2f}",
                ]
            )
        )
    body.extend(
        [
            "",
            f"The capability map took {timing['mapBuildSeconds']:.3f} seconds to create from all original "
            "projected files locally. Native timing includes tool handling, model execution, shared-host scheduling "
            "and initial lookup. The machine measured the combined time to pack both ordinary packets, "
            "which conservatively "
            "overstates the individual ordinary retrieval time. A successful answer required both factual correctness "
            "and visible citation support under two independent blind reviews with adjudication.",
            "",
            f"[Recorded sources, errors, supported answers and provider usage]({prepare.OUT.name}/{target.name}) · "
            "[Frozen source and tool presentations](capability-menu-independent/serving-freeze.json) · "
            "[Originals and independent source selection](capability-library-files/selection.json)",
            "",
        ]
    )
    path = study.RECORDS / f"capability-menu-{len(r['arms'])}-arms.md"
    text = "\n".join(body)
    if path.exists():
        assert path.read_text() == text
    else:
        path.write_text(text)
    print(path, flush=True)


if __name__ == "__main__":
    report()
