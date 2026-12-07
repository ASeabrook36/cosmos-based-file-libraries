"""Summarize the paired choices, source citations, original costs and supported answers."""

import re
from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row
from demo.library_transfer.reader.engine import tokens

from . import fixture, prepare, reader
from .trial import verify_choices


def intersects(source, lo, hi):
    return max(source["start_line"], lo) <= min(source["end_line"], hi)


def summarize():
    out = prepare.OUT
    verify_choices()
    _, qmap = study.verify_seal(out)
    inventory = {r["id"]: r for r in study.read(out / "option-inventory.json")}
    timings = {r["id"]: r for r in study.read(out / "timing.json")}
    audit = study.root_for("hierarchy-navigation-layout-audit")
    layout = study.read(audit / "decisions.json")
    checked = {tuple(span): layout["decisions"][k] for k, span in study.read(audit / "original-ranges.json").items()}
    offered = study.read(out / "option-bank.json")["queries"]

    def confirmed(q, option):
        o = offered[q]["arms"]["headings"][option]
        if o["sourceKind"] not in ("section", "chapter"):
            return False
        r = checked[offered[q]["document"], *o["range"], o["sourceKind"]]
        return all(r[k] == "yes" for k in ("start", "end", "level"))

    decisions = {(r["id"], r["tier"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    samples = []
    pairs = defaultdict(dict)
    for a in study.read(out / "answers.json"):
        q, t, arm = a["id"], a["tier"], a["arm"]
        packet = qmap[q][arm]
        chosen = [ev["packet"] for ev in a["followups"]]
        texts = packet["sources"]
        extra = [s for v in chosen for s in v["sources"]]
        doc = qmap[q]["document"]
        cites = [
            (int(x), int(y or x)) for x, y in re.findall(re.escape(doc) + r":L?(\d+)(?:[-–]L?(\d+))?", a["answer"])
        ]
        absent = [(lo, hi) for lo, hi in cites if not any(intersects(s, lo, hi) for s in texts)]
        reviewed = decisions[q, t, arm]
        sources = packet["tokens"] + sum(v["tokens"] for v in chosen)
        amounts = defaultdict(list)
        for s in texts + extra:
            amounts[s["document"]].append((s["absolute_start"], s["absolute_end"]))
        unique = 0
        for name, slices in amounts.items():
            original = (fixture.OUT / "corpus" / name).read_bytes().decode()
            merged = []
            for lo, hi in sorted(slices):
                if merged and lo <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], hi)
                else:
                    merged.append([lo, hi])
            unique += sum(tokens(original[lo:hi]) for lo, hi in merged)
        row = {
            "id": q,
            "tier": t,
            "arm": arm,
            "genre": qmap[q]["genre"],
            "correct": reviewed["correct"],
            "supported": reviewed["supported"],
            "successfulCalls": a["followupCalls"],
            "attemptedCalls": a["attemptedCalls"],
            "choiceKinds": [v["kind"] for v in chosen],
            "matchedChoiceKinds": [v["pairedKind"] for v in chosen],
            "choices": [v["option"] for v in chosen],
            "materialChoices": [v["kind"] for v in chosen if not v["sameSpan"]],
            "independentLayoutConfirmedChoices": [v["pairedKind"] for v in chosen if confirmed(q, v["option"])],
            "independentLayoutAvailable": any(
                confirmed(q, k) and not v["sameSpan"] for k, v in offered[q]["arms"]["headings"].items()
            ),
            "eligible": bool(inventory[q]["differentOffers"]),
            "openingTokens": packet["tokens"],
            "menuTokens": packet["menuTokens"],
            "sourceTokens": sources,
            "uniqueOriginalTokens": unique,
            "applicationTokens": tokens(prepare.prompt(qmap[q], arm)) + sum(v["tokens"] for v in chosen),
            "usage": a["usage"],
            "nativeSeconds": a["elapsedMs"] / 1000,
            "includingInitialLookupSeconds": (a["elapsedMs"] + timings[q]["queryMs"]) / 1000,
            "recognizedCitations": len(cites),
            "citationsEntirelyOutsideOpening": len(absent),
            "laterReadCited": any(intersects(s, lo, hi) for lo, hi in absent for s in extra),
            "allRecognizedCitationsRequireRead": bool(cites)
            and len(absent) == len(cites)
            and all(any(intersects(s, lo, hi) for s in extra) for lo, hi in absent),
        }
        assert row["sourceTokens"] <= reader.CAP and row["successfulCalls"] <= 2
        samples.append(row)
        pairs[t, q][arm] = row
    assert all(set(z) == set(reader.ARMS) for z in pairs.values())
    cohorts = {
        "all": samples,
        "differentAuthoredOption": [r for r in samples if r["eligible"]],
        "confirmedDifferentOption": [r for r in samples if r["independentLayoutAvailable"]],
    }
    metrics = {}
    comparisons = {}
    for cohort, rows in cohorts.items():
        if not rows:
            continue
        selected = {r["id"] for r in rows}
        comparisons[cohort] = analysis.paired(
            {k: v for k, v in pairs.items() if k[1] in selected}, "windows", "headings", {q: q for q in selected}
        )
        for t in study.native.MODELS:
            for arm in reader.ARMS:
                rs = [r for r in rows if r["tier"] == t and r["arm"] == arm]
                metrics[f"{cohort}/{t}/{arm}"] = {
                    "n": len(rs),
                    "correct": sum(r["correct"] for r in rs),
                    "supported": sum(r["supported"] for r in rs),
                    "calls": dict(Counter(str(r["successfulCalls"]) for r in rs)),
                    "attempts": sum(r["attemptedCalls"] for r in rs),
                    "opened": dict(Counter(k for r in rs for k in r["choiceKinds"])),
                    "matchedOfferedTypeChosen": dict(Counter(k for r in rs for k in r["matchedChoiceKinds"])),
                    "nonidenticalOpened": dict(Counter(k for r in rs for k in r["materialChoices"])),
                    **{
                        k: round(mean(r[k] for r in rs), 1)
                        for k in ("sourceTokens", "uniqueOriginalTokens", "menuTokens", "applicationTokens")
                    },
                    "nativeSecondsMedian": round(median(r["nativeSeconds"] for r in rs), 2),
                    "totalSecondsMedian": round(median(r["includingInitialLookupSeconds"] for r in rs), 2),
                    "grossInput": round(mean(r["usage"]["input_tokens"] for r in rs), 1),
                    "cachedInput": round(mean(r["usage"]["cached_input_tokens"] for r in rs), 1),
                    "output": round(mean(r["usage"]["output_tokens"] for r in rs), 1),
                    "supportedWithNewCitedLines": sum(r["supported"] and r["laterReadCited"] for r in rs),
                    "supportedOnlyPostOpeningCitations": sum(
                        r["supported"] and r["allRecognizedCitationsRequireRead"] for r in rs
                    ),
                }
    result = {
        "scope": "Original questions with their upstream-selected document. Each original file contributes "
        "one question. The paired bootstrap resamples original files within publication family. "
        "Newly cited lines count only recognizable filename-and-line citations that were wholly absent "
        "from every initial hit and appeared in a successful later original-source read.",
        "reviewsSHA256": study.filehash(out / "reviews.json"),
        "blindBoundaryAuditSHA256": study.filehash(audit / "decisions.json"),
        "boundaryAudit": layout["summary"],
        "answersSHA256": study.filehash(out / "answers.json"),
        "metrics": metrics,
        "comparisons": comparisons,
        "rows": samples,
    }
    study.write_once(out / "navigation-results.json", result)
    return result


def render(result):
    out = prepare.OUT
    manifest = study.read(fixture.OUT / "selection.json")
    inventory = study.read(out / "option-inventory.json")
    timing = study.read(out / "timing.json")
    count = sum(bool(r["differentOffers"]) for r in inventory)
    body = [
        "# When do agents open a nearby passage, a section or a chapter?",
        "",
        f"Both models got the same opening hits from {len(inventory)} previously unseen documents. "
        "The published questions came with an active file. Within that file, the models chose among up to nine priced "
        "source reads. The two interfaces gave corresponding options exactly the same cost. One used real headings "
        "and their source boundaries and the other offered contiguous ordinary windows. Each model could make two "
        "reads within a cumulative 5,500-token source allowance, or answer immediately.",
        "",
        f"The files contained {sum(r['words'] for r in manifest['originals'].values()):,} words across six families. "
        f"On {count}/{len(inventory)} questions at least one affordable authored option differed materially from its "
        "ordinary window. Other questions stayed in the comparison, including misses by the heading parser.",
        "",
    ]
    cohorts = {
        "all": "Every question",
        "differentAuthoredOption": "A distinct inferred range was available",
        "confirmedDifferentOption": "An independently confirmed distinct range was available",
    }
    for cohort, label in cohorts.items():
        if cohort not in result["comparisons"]:
            continue
        body.extend(
            [
                "## " + label,
                "",
                table_row(
                    [
                        "Model and interface",
                        "Correct / supported",
                        "Zero / one / two reads",
                        "Mean source tokens",
                        "Mean menu tokens",
                        "Median total seconds",
                        "Mean provider input / output",
                    ]
                ),
                table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:"]),
            ]
        )
        for t in study.native.MODELS:
            for arm in reader.ARMS:
                v = result["metrics"][f"{cohort}/{t}/{arm}"]
                calls = v["calls"]
                body.append(
                    table_row(
                        [
                            f"{t.title()} · {arm}",
                            f"{v['correct']} / {v['supported']}",
                            " / ".join(str(calls.get(str(i), 0)) for i in range(3)),
                            v["sourceTokens"],
                            v["menuTokens"],
                            v["totalSecondsMedian"],
                            f"{v['grossInput']} / {v['output']}",
                        ]
                    )
                )
        p = result["comparisons"][cohort]
        lower, upper = p["pairedClusterBootstrap95PP"]
        body.extend(
            [
                "",
                f"For fully supported answers, the heading interface had {p['wins']} paired wins, "
                f"{p['losses']} losses and {p['ties']} ties. Its change was {p['gainPP']:+.2f} percentage "
                f"points with a 95% paired interval of {lower:+.2f} to {upper:+.2f} points.",
                "",
            ]
        )
    body.extend(
        [
            "## Which source did the agent open?",
            "",
            table_row(
                [
                    "Model and interface",
                    "Nearby",
                    "Intermediate / section",
                    "Long / chapter",
                    "Whole inferred sections / chapters opened",
                    "Opens paired with a verified whole unit",
                    "Fully supported answers citing newly opened lines",
                ]
            ),
            table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:"]),
        ]
    )
    for t in study.native.MODELS:
        for arm in reader.ARMS:
            rows = [r for r in result["rows"] if r["arm"] == arm and r["tier"] == t]
            codes = Counter(i[-1] for r in rows for i in r["choices"])
            v = result["metrics"][f"all/{t}/{arm}"]
            body.append(
                table_row(
                    [
                        f"{t.title()} · {arm}",
                        codes["N"],
                        codes["M"],
                        codes["L"],
                        f"{v['opened'].get('section', 0)} / {v['opened'].get('chapter', 0)}",
                        sum(len(r["independentLayoutConfirmedChoices"]) for r in rows),
                        v["supportedWithNewCitedLines"],
                    ]
                )
            )
    body.extend(
        [
            "",
            "Intermediate and long choices fall back to the ordinary window when an authored level is absent "
            "or too large. The detailed results distinguish actual whole-section and whole-chapter reads. "
            "A newly cited line means an original line range absent from the opening and supplied by a real tool call.",
            "",
            f"A separate blind source-layout review confirmed the beginning, ending and claimed level of "
            f"{result['boundaryAudit']['allThreeYes']}/{result['boundaryAudit']['units']} distinct inferred "
            "source units. These judgments stayed hidden from the search and answering models.",
            "",
            f"Across the selected files, the ordinary hybrid indexes used "
            f"{sum(r['ftsBytes'] + r['vectorBytes'] for r in timing) / 1e6:.2f} MB. "
            f"Initial retrieval with both menus took {median(r['queryMs'] for r in timing):.1f} ms "
            "at the median on the local machine. These times are included in total latency. Model calls also "
            "include CLI startup, tool handling and provider scheduling. No Azure service was involved.",
            "",
            f"[Recorded reads and provider usage]({out.name}/navigation-results.json) · "
            f"[Frozen input and option costs]({out.name}/freeze.json) · "
            "[Independent layout audit](hierarchy-navigation-layout-audit/decisions.json) · "
            "[Original document inventory](hierarchy-navigation-files/selection.json)",
            "",
        ]
    )
    destination = study.RECORDS / "hierarchy-navigation-independent.md"
    value = "\n".join(body)
    if destination.exists():
        assert value == destination.read_text()
    else:
        destination.write_text(value)
    print(destination, flush=True)


if __name__ == "__main__":
    render(summarize())
