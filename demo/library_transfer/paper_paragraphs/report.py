"""Combine only completed paired blocks, checking source receipts and both initial blind votes."""

from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.menu_replication import judges

from . import native, prepare, retrieve, score

OUT = prepare.OUT / "native-results"
USAGE_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens")


def resources(stage):
    phases = defaultdict(lambda: dict(sessions=0, attempts=0, elapsedMs=0.0, **{k: 0 for k in USAGE_KEYS}))
    archived = defaultdict(lambda: dict(milliseconds=0.0, attempts=0, **{k: 0 for k in USAGE_KEYS}))

    def add(phase, usage, attempts, elapsed):
        dest = phases[phase]
        dest["sessions"] += 1
        dest["attempts"] += attempts
        dest["elapsedMs"] += elapsed
        for key in USAGE_KEYS:
            dest[key] += usage.get(key, 0)

    for root, default in (
        (stage / "sessions", None),
        (stage / "incomplete-judge-returns", "discarded incomplete grade"),
    ):
        for path in root.rglob("receipt.json"):
            r = study.read(path)
            phase = default or path.relative_to(root).parts[0]
            add(phase, r["usage"], len(r["attempts"]), sum(n["elapsedMs"] for n in r["attempts"]))
    for path in (stage / "transport-archive").rglob("archive.json"):
        r = study.read(path)
        add("discarded provider throttle", {}, r["attempts"], r["elapsedMs"])
        archived[r["case"]]["milliseconds"] += r["elapsedMs"]
        archived[r["case"]]["attempts"] += r["attempts"]
    for path in (stage / "protocol-exclusions").rglob("*.json"):
        r = study.read(path)
        retained = Path(r["retainedPath"])
        files = sorted(retained.glob("events-*.jsonl"))
        assert [study.filehash(f) for f in files] == r["eventHashes"]
        # Native validation can reject before it writes attempt metadata. Preserve any measured times separately.
        elapsed = 0.0
        for f in files:
            meta = retained / ("attempt-" + f.stem.split("-")[-1] + ".json")
            if meta.exists():
                elapsed += study.read(meta)["elapsedMs"]
            else:
                err = retained / ("errors-" + f.stem.split("-")[-1] + ".txt")
                if err.exists():
                    elapsed += max(0.0, 1000 * (max(err.stat().st_mtime, f.stat().st_mtime) - f.stat().st_birthtime))
        add("discarded empty inventory (timing may use file timestamps)", r["usage"], len(files), elapsed)
        key = str(path.parent.relative_to(stage / "protocol-exclusions"))
        a = archived[key]
        a["milliseconds"] += elapsed
        a["attempts"] += len(files)
        for k in USAGE_KEYS:
            a[k] += r["usage"].get(k, 0)
    guard = study.read(stage / "quota-guard.json")
    assert sum(v["attempts"] for v in phases.values()) <= guard["guardObservations"]
    assert sum(phases[k]["attempts"] for k in ("answer", "review")) == guard["providerAttemptReceipts"]
    return dict(
        phases=phases,
        guard=study.filehash(stage / "quota-guard.json"),
        observations=guard["guardObservations"],
        cutoff=guard["cutoffPercent"],
    ), archived


def load(panel, block):
    stage = native.stage(panel, block)
    _, packets = study.verify_seal(stage)
    final = study.read(stage / "reviews.json")
    assert final["answersSHA256"] == study.filehash(stage / "answers.json")
    votes = {(v["id"], v["tier"], v["arm"]): v for v in judges.judgments(stage, retrieve.NATIVE)}
    aa = {(a["id"], a["tier"], a["arm"]): a for a in study.read(stage / "answers.json")}
    src = {r["id"]: r for r in study.read(score.OUT / (panel + ".json"))["rows"]}
    originals = {r["id"]: r for r in study.read(prepare.OUT / panel / "neutral.json")}
    totals, archived = resources(stage)
    records = []
    for g in final["rows"]:
        k = (g["id"], g["tier"], g["arm"])
        uid, t, a = k
        z = aa[k]
        vote = votes[k]
        receipt = study.read(stage / "sessions" / z["receipt"] / "receipt.json")
        assert z["usage"] == receipt["usage"]
        assert sum(h["elapsedMs"] for h in receipt["attempts"]) == z["elapsedMs"]
        source = src[uid]["views"][a]
        assert source["tokens"] == packets[uid][a]["tokens"] and vote["final"] == g["supported"]
        extra = archived[z["receipt"]]
        records.append(
            dict(
                id=uid,
                tier=t,
                arm=a,
                panel=panel,
                block=block,
                document=originals[uid]["document"],
                genre=originals[uid]["topic"],
                kind=originals[uid]["kind"],
                status=src[uid]["status"],
                correct=g["correct"],
                supported=g["supported"],
                initial1=vote["first"],
                initial2=vote["second"],
                adjudicated=vote["adjudicated"],
                highlight=source["highlight"],
                literal=source["literal"],
                input=z["usage"]["input_tokens"] + extra["input_tokens"],
                cached=z["usage"]["cached_input_tokens"] + extra["cached_input_tokens"],
                output=z["usage"]["output_tokens"] + extra["output_tokens"],
                sourceTokens=source["tokens"],
                ms=source["ms"],
                totalSeconds=(z["elapsedMs"] + source["ms"] + extra["milliseconds"]) / 1000,
                attempts=len(receipt["attempts"]) + extra["attempts"],
                viewSHA256=study.qc.digest(packets[uid][a]["text"].encode()),
            )
        )
    assert len(records) == 16 * 2 * len(retrieve.NATIVE)
    return records, totals


def metrics(rows):
    n = len(rows)
    return dict(
        n=n,
        correct=sum(r["correct"] for r in rows),
        supported=sum(r["supported"] for r in rows),
        initial1=sum(r["initial1"] for r in rows),
        initial2=sum(r["initial2"] for r in rows),
        disagreements=sum(r["initial1"] != r["initial2"] for r in rows),
        adjudicated=sum(r["adjudicated"] for r in rows),
        averageSourceTokens=round(mean(r["sourceTokens"] for r in rows), 2),
        medianLocalMs=round(median(r["ms"] for r in rows), 2),
        medianSeconds=round(median(r["totalSeconds"] for r in rows), 2),
        averageSeconds=round(mean(r["totalSeconds"] for r in rows), 2),
        **{k: round(mean(r[k] for r in rows), 2) for k in ("input", "cached", "output")},
        noCompleteHighlight=sum(r["highlight"] is False for r in rows),
        supportedOutsideFullHighlight=sum(r["supported"] and r["highlight"] is False for r in rows),
    )


def compile_report(blocks):
    rows = []
    bills = {}
    for panel, block in blocks:
        got, bills[panel + str(block)] = load(panel, block)
        rows += got
    cases = defaultdict(dict)
    ids = {}
    for r in rows:
        cases[r["tier"], r["id"]][r["arm"]] = r
        ids[r["id"]] = r["document"]
    assert all(set(d) == set(retrieve.NATIVE) for d in cases.values()) and len(set(ids.values())) == len(ids)
    audit_path = prepare.OUT / "independent-reference-audit/review.json"
    audit = {r["id"]: r["decision"] for r in study.read(audit_path)}
    assert len(audit) == 8
    repeats = study.read(prepare.OUT / "packet-conservation.json")["pairs"]["flat425/near425"]["identical"]
    ordinary_repeats = {}
    for tier in study.native.MODELS:
        same = [v for (t, uid), v in cases.items() if t == tier and uid in repeats]
        assert all(v["flat425"]["viewSHA256"] == v["near425"]["viewSHA256"] for v in same)
        ordinary_repeats[tier] = dict(
            identicalPrompts=len(same),
            flatOnly=sum(v["flat425"]["supported"] and not v["near425"]["supported"] for v in same),
            nearbyOnly=sum(v["near425"]["supported"] and not v["flat425"]["supported"] for v in same),
        )
    data = {}
    for group, test in (
        ("all", lambda r: True),
        ("A", lambda r: r["panel"] == "A"),
        ("B", lambda r: r["panel"] == "B"),
        ("positive", lambda r: r["status"] in ("positive", "multiple positive alternatives")),
        ("abstention only", lambda r: r["status"] == "abstention only"),
        ("mixed abstention", lambda r: r["status"] == "mixed abstention"),
        ("multiple positive alternatives", lambda r: r["status"] == "multiple positive alternatives"),
        ("excluding four independently flagged references", lambda r: audit.get(r["id"], "usable") == "usable"),
    ):
        for tier in ("both", *study.native.MODELS):
            matching = {k: v for k, v in cases.items() if (tier == "both" or k[0] == tier) and test(v["paragraph"])}
            if not matching:
                continue
            data[group + "/" + tier] = dict(
                arms={a: metrics([v[a] for v in matching.values()]) for a in retrieve.NATIVE},
                comparisons={
                    a: analysis.paired(matching, a, "paragraph", ids) for a in ("shifted", "flat425", "near425")
                },
            )
    return dict(
        blocks=[p + str(b) for p, b in blocks],
        files=len(ids),
        rows=rows,
        metrics=data,
        billing=bills,
        independentAuditSHA256=study.filehash(audit_path),
        repeatedOrdinaryPrompts=ordinary_repeats,
    )


def render(d):
    number = d["files"]
    out = [
        "# Do authored paper paragraphs improve fully supported model answers?",
        f"The completed comparison includes {number} original human questions on {number} distinct papers. "
        "Both models received the same prompt and 900-token evidence allowance on each path. The graders "
        "could accept any complete, substantiated original passage, including evidence outside the human-highlighted "
        "text. QASPER annotators select whole paragraphs for evidence; source-highlight counts are a separate outcome.",
        table(
            [
                "Model",
                "Reader",
                "Supported",
                "Correct",
                "Initial reviewers (1/2)",
                "Mean source tokens",
                "Median seconds",
                "Mean input / cached / output",
            ],
            [
                [
                    t,
                    a,
                    m["supported"],
                    m["correct"],
                    f"{m['initial1']} / {m['initial2']}",
                    m["averageSourceTokens"],
                    m["medianSeconds"],
                    f"{m['input']} / {m['cached']} / {m['output']}",
                ]
                for t in study.native.MODELS
                for a, m in d["metrics"]["all/" + t]["arms"].items()
            ],
        ),
        table(
            ["Group", "Paragraph compared with", "Wins", "Losses", "Ties", "Difference, pp", "95% paper interval"],
            [
                [g, a, v["wins"], v["losses"], v["ties"], v["gainPP"], v["pairedClusterBootstrap95PP"]]
                for g in (
                    "all",
                    "A",
                    "B",
                    "positive",
                    "abstention only",
                    "mixed abstention",
                    "excluding four independently flagged references",
                )
                if g + "/both" in d["metrics"]
                for a, v in d["metrics"][g + "/both"]["comparisons"].items()
            ],
        ),
        table(
            ["Model", "Reader", "Lacked complete publisher highlight", "Of these fully supported"],
            [
                [t, a, m["noCompleteHighlight"], m["supportedOutsideFullHighlight"]]
                for t in study.native.MODELS
                for a, m in d["metrics"]["all/" + t]["arms"].items()
            ],
        ),
        "The uncertainty interval keeps both model runs for each paper together and resamples within paper topic. "
        "All reserved cases remain in the primary analysis. Cached input is included in input. End-to-end times "
        "include observed provider retries and local search. Archive-only transport episodes can lack provider "
        "token usage and are retained in the separate complete accounting.",
        "In 19 of the 64 reserved questions the flat and nearby 425-token readers produced byte-identical "
        "answering prompts. Those two independently answered runs provide a check on how often fully supported "
        "answers differ even when the retrieved material is the same. The counts below include completed blocks.",
        table(
            ["Model", "Identical prompt pairs", "Only flat run supported", "Only nearby run supported"],
            [
                [t, v["identicalPrompts"], v["flatOnly"], v["nearbyOnly"]]
                for t, v in d["repeatedOrdinaryPrompts"].items()
            ],
        ),
        table(
            ["Block", "Phase", "Sessions", "Attempts", "Input", "Cached input", "Output", "Aggregate seconds"],
            [
                [
                    block,
                    phase,
                    m["sessions"],
                    m["attempts"],
                    m["input_tokens"],
                    m["cached_input_tokens"],
                    m["output_tokens"],
                    round(m["elapsedMs"] / 1000, 2),
                ]
                for block, b in d["billing"].items()
                for phase, m in b["phases"].items()
            ],
        ),
    ]
    return "\n\n".join(out) + "\n"


def emit():
    complete = [(p, b) for p in "AB" for b in (1, 2) if (native.stage(p, b) / "quota-guard.json").exists()]
    if not complete:
        return []
    data = compile_report(complete)
    OUT.mkdir(exist_ok=True)
    tag = "-".join(data["blocks"])
    study.write_once(OUT / (tag + ".json"), data)
    (OUT / (tag + ".md")).write_text(render(data))
    return complete


if __name__ == "__main__":
    emit()
