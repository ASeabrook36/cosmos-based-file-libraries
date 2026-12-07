"""Report application overhead and measured model behavior without changing any study scores."""

import gzip
import json
from collections import Counter
from statistics import mean, median

from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row
from demo.library_transfer.linked_tables.html_protocol_costs import costs
from demo.library_transfer.reader.engine import tokens


def pct(x):
    return round(x, 2)


def action_kind(action, hits):
    method, args = action["method"], action["nativeArgs"]
    if method == "open_evidence":
        return next(
            (o["kind"] for h in hits for o in h["offers"] if o["handle"] == args["handle"]),
            "other source range",
        )
    if method == "open_source":
        return next(
            (
                "HTML " + loc["kind"]
                for h in hits
                for x in h["nativeLocations"]
                if (loc := x.get("location", {})).get("htmlUnit") == args.get("unit_id") and "kind" in loc
            ),
            "HTML original block",
        )
    return {"more": "option page", "follow_link": "authored link"}.get(method, method)


def report():
    result = study.read(p.OUT / "outcomes.json")
    reviewed = study.read(p.OUT / "reviews.json")["rows"]
    answers = study.read(p.OUT / "answers.json")
    _, questions = study.verify_seal(p.OUT)
    bank = study.read(p.OUT / "source-bank.json")
    installation = study.read(p.OUT / "source-install.json")
    independent = study.read(p.OUT / "independent-metadata.json")["audit"]["inSelectedSample"]
    supplement = study.read(p.OUT / "source-key-supplement.json")
    excluded = costs()
    valid = {qid for qid, status in independent.items() if status == "valid"}
    valid.update(r["id"] for r in supplement["rows"] if r["classification"] == "valid")
    grades = {(v["id"], v["tier"], v["arm"]): v for v in result["rows"]}
    rows = []
    for a in answers:
        q = questions[a["id"]]
        v = grades[q["id"], a["tier"], a["arm"]]
        arm = a["arm"]
        reason = Counter()
        actions = []
        elig = bank[q["id"]]["actualCompactResponse"]["structuredContent"]["openings"]
        turns = [z for z in a["transport"] if z["method"] == "tools/call"]
        boot = [z for z in a["transport"] if z["method"] != "tools/call"]
        issued = 0
        for z in turns:
            req = z["request"]["params"]
            resp = z["response"].get("result", {})
            mx = req.get("arguments", {})
            issued += tokens(p.compact(dict(name=req.get("name"), arguments=mx)))
            if resp.get("isError") or "error" in z["response"]:
                text = (resp.get("content") or [{}])[0].get("text", "").lower()
                label = next(
                    (
                        name
                        for s, name in (
                            ("exceed", "source budget"),
                            ("allowance", "source budget"),
                            ("two optional", "attempt limit"),
                            ("reference", "unknown reference"),
                            ("advertised", "unadvertised source"),
                            ("invalid", "invalid arguments"),
                        )
                        if s in text
                    ),
                    "other",
                )
                reason[label] += 1
        hits = bank[q["id"]]["actualFullResponse"]["structuredContent"]["hits"]
        kinds = Counter()
        for f in a["followups"]:
            actions.append(f["method"])
            kinds[action_kind(f, hits)] += 1
        wire = sum(z["requestWire"] + z["responseWire"] for z in a["transport"])
        boot_wire = sum(z["requestWire"] + z["responseWire"] for z in boot)
        # One incoming native search was preloaded. This is the size of the actual frozen response outside the model
        # harness, separately from follow-up protocol and SDK input already measured above.
        initial = bank[q["id"]][
            {"compact": "actualCompactResponse", "detailed": "actualFullResponse", "nearby": "nearbyResponse"}[arm]
        ]
        search_json = (
            tokens(p.compact(dict(jsonrpc="2.0", id=1, result=initial))) if arm != "nearby" else tokens(q[arm]["text"])
        )
        case = p.OUT / "sessions" / a["receipt"]
        attempts = study.read(case / "receipt.json")["attempts"]
        rate_limited = 0
        failed_wire = 0
        for attempt in attempts:
            ep = case / f"events-{attempt['n']}.jsonl.gz"
            if ep.exists() and b"429 Too Many Requests" in gzip.decompress(ep.read_bytes()):
                rate_limited += 1
            wire_trace = case / f"source-{attempt['n']}.transport.jsonl"
            if attempt is not attempts[-1] and wire_trace.exists():
                failed_wire += sum(
                    w["requestWire"] + w["responseWire"] for w in map(json.loads, wire_trace.read_text().splitlines())
                )
        discarded = excluded.get(a["receipt"], [])
        ext_gross = sum(item["usage"]["input_tokens"] for item in discarded)
        ext_cached = sum(item["usage"]["cached_input_tokens"] for item in discarded)
        ext_output = sum(item["usage"]["output_tokens"] for item in discarded)
        rows.append(
            dict(
                id=q["id"],
                tier=a["tier"],
                arm=arm,
                genre=q["group"],
                supported=v["supported"],
                sourceTokens=v["sourceTokens"],
                visible=v["actualPromptAndSDKToolText"] + issued,
                oneUseVisible=v["actualPromptAndSDKToolText"] + issued + v["firstUseSchemaInstructions"],
                amortizedVisible=v["actualPromptAndSDKToolText"] + issued + v["firstUseSchemaInstructions"] / 16,
                initialTransport=search_json,
                followupTransport=wire - boot_wire,
                firstUseTransport=boot_wire,
                emptyMenu=not elig,
                multiplePages=any(x["kind"] == "more" for x in elig),
                actions=actions,
                actionKinds=dict(kinds),
                errors=dict(reason),
                attemptsCount=len(attempts),
                rateLimitedAttempts=rate_limited,
                retryInclusiveSeconds=a["elapsedMs"] / 1000,
                completedAttemptSeconds=attempts[-1]["elapsedMs"] / 1000,
                incompleteAttemptSetupWire=failed_wire,
                rejectedNativeEpisodes=len(discarded),
                allAttemptGrossInput=v["grossInput"] + ext_gross,
                allAttemptUncachedInput=v["uncachedInput"] + ext_gross - ext_cached,
                allAttemptOutput=v["output"] + ext_output,
                allAttemptSeconds=a["elapsedMs"] / 1000 + sum(item["seconds"] for item in discarded),
            )
        )
    compact = [r for r in rows if r["arm"] == "compact"]
    supplemental = dict(
        rows=rows,
        protocolExclusions=excluded,
        installSHA256=study.filehash(p.OUT / "source-install.json"),
        supplementalAuditSHA256=study.filehash(p.OUT / "source-key-supplement.json"),
        validKeySensitivity={
            "files": len(valid),
            "supported": {
                t + "/" + arm: sum(
                    r["supported"] for r in rows if r["id"] in valid and r["tier"] == t and r["arm"] == arm
                )
                for t in study.native.MODELS
                for arm in p.ARMS
            },
        },
        openedMenuPages=sum(r["actions"].count("more") for r in compact),
        questionsOfferingFurtherPages=len({r["id"] for r in compact if r["multiplePages"]}),
    )
    by_case = {(a["tier"], a["id"], a["arm"]): a for a in answers}
    grade_by_case = {(a["tier"], a["id"], a["arm"]): a for a in reviewed}
    examples = []
    for comparator in ("nearby", "detailed"):
        for direction in (1, -1):
            for qid, tier in sorted((q["id"], t) for q in questions.values() for t in study.native.MODELS):
                chosen = {}
                for arm in ("compact", comparator):
                    session = by_case[tier, qid, arm]
                    review = grade_by_case[tier, qid, arm]
                    chosen[arm] = dict(
                        answer=session["answer"],
                        supported=review["supported"],
                        correct=review["correct"],
                        reviewerReason=review["reason"],
                        successfulActionsIncludingPages=session["followupCalls"],
                        receipt=session["receipt"],
                    )
                if int(chosen["compact"]["supported"]) - int(chosen[comparator]["supported"]) == direction:
                    examples.append(
                        dict(
                            id=qid,
                            tier=tier,
                            comparator=comparator,
                            compactGain=direction,
                            question=questions[qid]["question"],
                            arms=chosen,
                        )
                    )
                    break
    supplemental["illustrativeDiscordantCases"] = examples
    supplemental["exampleRule"] = "First question ID, then tier, within each comparison and direction of discordance."
    study.write_once(p.OUT / "transport-and-behavior.json", supplemental)
    md = [
        "# Can models use the shorter source interface?",
        "",
        "Sixteen held-out questions used sixteen named original documents. "
        "Four concerned Social Security, four Veterans Affairs, "
        "four company privacy policies and four nondisclosure agreements. "
        "Both models received the same active source authorized "
        "by the publisher. The government cases used original HTML. The "
        "others used the released source reading copies. The two model tiers were "
        f"`{study.native.MODELS['luna']}` and `{study.native.MODELS['sol']}`.",
        "",
        "Each interactive reader began with the same original evidence, up "
        "to 440 source tokens. The previously verified shorter "
        "interface let the agent select a session reference. The detailed "
        "interface required its original arguments. Each allowed "
        "two attempts and at most 380 original tokens per read. A single "
        "ordinary response could spend up to 1,200 tokens on "
        "passages and adjacent text. The registered sample preceded any model answers. A fully supported answer had "
        "to answer all required facts correctly and cite delivered original evidence for its claims. Two blind "
        f"reviewers graded each distinct answer/evidence pair. A third adjudicated "
        f"{len({r['caseId'] for r in reviewed if r['adjudicated']})} of {len({r['caseId'] for r in reviewed})} pairs.",
        "",
        table_row(
            [
                "Model and interface",
                "Supported / 16",
                "Correct / 16",
                "Mean original tokens",
                "Mean visible transcript¹",
                "Mean gross / uncached input",
                "Mean output",
                "Median native seconds",
                "Failed attempts",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for t in study.native.MODELS:
        for arm in p.ARMS:
            measure = result["metrics"][t + "/" + arm]
            rr = [x for x in rows if x["arm"] == arm and x["tier"] == t]
            md.append(
                table_row(
                    [
                        t.title() + " · " + arm,
                        measure["supported"],
                        measure["correct"],
                        measure["sourceTokens"],
                        pct(mean(r["oneUseVisible"] for r in rr)),
                        f"{measure['grossInput']} / {measure['uncachedInput']}",
                        measure["output"],
                        measure["medianSeconds"],
                        measure["failed"],
                    ]
                )
            )
    md.extend(
        [
            "",
            "¹ Actual model prompt, visible tool replies, issued argument text, and one copy of the tool schemas "
            "and initialization instructions. Provider counts also include "
            "native model runtime context. The JSON includes a "
            "16-question amortization of first-use instructions and measured wire costs. Setup entries cover observed "
            "request/reply pairs. One-way MCP notifications carry no source or model response.",
            "",
        ]
    )
    for arm, s in result["comparisons"].items():
        lo, hi = s["pairedClusterBootstrap95PP"]
        md.append(
            f"Compared with {arm}, the compact reader had {s['wins']} paired gains and {s['losses']} losses "
            f"across 32 model-question cases. The change was {s['gainPP']:+.2f} percentage points "
            f"(95% source-cluster bootstrap {lo:+.2f} to {hi:+.2f})."
        )
        md.append("")
    md.append(table_row(["Source family", "Question-model pairs", "Ordinary nearby", "Detailed", "Compact"]))
    md.append(table_row(["---", "---:", "---:", "---:", "---:"]))
    for group, label in (
        ("contract", "Nondisclosure agreements"),
        ("privacy", "Company privacy policies"),
        ("ssa", "Social Security"),
        ("va", "Veterans Affairs"),
    ):
        subset = [r for r in rows if r["genre"] == group]
        arms = ("nearby", "detailed", "compact")
        counts = [sum(r["supported"] for r in subset if r["arm"] == a) for a in arms]
        md.append(table_row([label, len(subset) // len(arms), *counts]))
    md.extend(["", "Each family has four independent files, with two model answers per file.", ""])
    first_path = study.root_for("mixed-mcp-first") / "outcomes.json"
    if first_path.exists():
        first = study.read(first_path)
        by_tier = first["supported"]
        comparison = first["compactVsFirstNearby"]
        md.extend(
            [
                "A separately locked sensitivity graded the first completed ordinary answer even when the model "
                f"tested an empty inventory. This replaced {first['replacedFirstOrdinary']} answers. The initial "
                f"ordinary replies were fully supported on {by_tier['luna/nearby']}/16 Luna questions and "
                f"{by_tier['sol/nearby']}/16 Sol questions. The compact reader had {comparison['wins']} gains and "
                f"{comparison['losses']} losses against this first-answer comparison. "
                "[First completed-answer sensitivity](mixed-mcp-first/outcomes.json)",
                "",
            ]
        )
    md.extend(
        [
            table_row(
                ["Model and interface", "Questions with no successful read", "Successful actions", "Tool errors"]
            ),
            table_row(["---", "---:", "---", "---:"]),
        ]
    )
    for tier in study.native.MODELS:
        for arm in ("compact", "detailed"):
            cases = [r for r in rows if r["tier"] == tier and r["arm"] == arm]
            counts = sum((Counter(r["actionKinds"]) for r in cases), Counter())
            md.append(
                table_row(
                    [
                        tier.title() + " · " + arm,
                        sum(not r["actions"] or set(r["actions"]) == {"more"} for r in cases),
                        ", ".join(f"{kind} {count}" for kind, count in counts.most_common()) or "None",
                        sum(sum(r["errors"].values()) for r in cases),
                    ]
                )
            )
    md.append("")
    if excluded:
        affected = [r for r in rows if r["rejectedNativeEpisodes"]]
        md.extend(
            [
                f"{sum(r['rejectedNativeEpisodes'] for r in affected)} completed native answers probed an empty "
                f"tool inventory across {len(affected)} ordinary-control episodes. The source-only protocol retained "
                "the originals, then requested the unchanged input again. The preceding table reports accepted "
                "answers. Charging every rejected completed answer gives these resource totals per original question.",
                "",
                table_row(
                    [
                        "Model and affected interface",
                        "Mean gross / uncached input",
                        "Mean output",
                        "Median elapsed seconds including exclusions",
                    ]
                ),
                table_row(["---", "---:", "---:", "---:"]),
            ]
        )
        affected_keys = sorted({(r["tier"], r["arm"]) for r in affected})
        for tier, arm in affected_keys:
            group = [r for r in rows if r["tier"] == tier and r["arm"] == arm]
            md.append(
                table_row(
                    [
                        tier.title() + " · " + arm,
                        f"{mean(r['allAttemptGrossInput'] for r in group):,.0f} / "
                        f"{mean(r['allAttemptUncachedInput'] for r in group):,.0f}",
                        f"{mean(r['allAttemptOutput'] for r in group):,.0f}",
                        f"{median(r['allAttemptSeconds'] for r in group):.1f}",
                    ]
                )
            )
        md.extend(
            [
                "",
                "For rejected turns, elapsed time is estimated from creation to final write of each "
                "original event log. Provider token counts came from the completed-turn usage records.",
                "",
            ]
        )
    cold, warm = installation["cold"], installation["warm"]
    md.extend(
        [
            f"Installing these 16 files together took {cold['totalStartupSeconds']:.2f} seconds locally with an "
            f"empty embedding cache and {warm['totalStartupSeconds']:.2f} seconds with the existing cache. The "
            f"source-endpoint scoring index added {cold['stages']['extraEndpointScoringIndex']['seconds']:.2f} seconds "
            f"at cold install and {cold['additionalEndpointIndex']['vectorBytes']:,} dense-vector bytes. The two tool "
            "presentations share the same stored index. These one-machine installation measurements are separate from "
            "the model episode times.",
            "",
        ]
    )
    md.append(
        f"{sum(r['attemptsCount'] > 1 for r in rows)} native answer episodes required a retry. "
        f"{sum(r['rateLimitedAttempts'] for r in rows)} attempts recorded a provider rate-limit response. "
        "The table includes retry time. The underlying records also give completed-attempt time. Each isolated "
        "interactive episode installed its single allowed file from a warm local vector cache on its first actual read."
    )
    md.append("")
    vs = supplemental["validKeySensitivity"]["supported"]
    md.extend(
        [
            "Eight questions initially offered a second page of options. Agents "
            f"opened {supplemental['openedMenuPages']} "
            "option pages. All 16 questions had at least one available source read. Original and compact reads were "
            "verified against the same source material for each file before the native trial. The independent dataset "
            "audit covered three selected questions and judged those three valid. A separate source-key review by a "
            "study author, before the complete answers and scores existed, judged seven more keys valid, four partial "
            "and two unresolved. For example, one published reply to a request for a benefit calculation supplies "
            "only the first input. All sixteen counted in the primary result.",
            "",
            f"On the ten responsive source keys, Luna had {vs['luna/nearby']}/10, {vs['luna/detailed']}/10 and "
            f"{vs['luna/compact']}/10 fully supported answers for ordinary nearby, detailed and compact respectively. "
            f"Sol had {vs['sol/nearby']}/10, {vs['sol/detailed']}/10 and {vs['sol/compact']}/10. This is a "
            "source-validity sensitivity within the same files.",
            "",
            "[Scores and per-case native usage](mixed-mcp-native/outcomes.json) · "
            "[Actual transcript and navigation measurements](mixed-mcp-native/transport-and-behavior.json) · "
            "[Measured 16-file installation](mixed-mcp-native/source-install.json) · "
            "[Study-author source-key review](mixed-mcp-native/source-key-supplement.json) · "
            "[Frozen cases and source identities](mixed-mcp-native/selection.json) · "
            "[Exact controls and audit intersection](mixed-mcp-native/independent-metadata.json)",
            "",
        ]
    )
    dest = p.OUT.parent / "mixed-mcp-native.md"
    initial_report = "\n".join(md)
    production_errors = study.read(p.OUT / "real-server-error-replay.json")["counts"]
    genuine = production_errors["rejected by actual server"]
    valid_requests = production_errors["successful original read outside matched actions"]
    paragraph = (
        f"The matched-action gate rejected {genuine + valid_requests} detailed calls. Direct replay against the actual "
        f"original-file API showed that {genuine} were genuine failures, all on Luna. Six used a different document "
        f"address and one had a stale revision. The other {valid_requests}, all on Sol, requested a valid alternative "
        "line within the advertised region. All eight returned evidence different from the offered fixed-anchor "
        "read. The compact interface made zero invalid attempts. The native comparison measures both models on the "
        "same fixed source locations. The detailed product also supports these additional line choices. "
        "[Real original-file replay of all rejected requests](mixed-mcp-native/real-server-error-replay.json)"
    )
    marker = "Each family has four independent files, with two model answers per file."
    text = initial_report.replace(marker, marker + "\n\n" + paragraph)
    if dest.exists():
        prior = dest.read_text()
        if prior == initial_report:
            dest.write_text(text)
        else:
            assert prior == text
    else:
        dest.write_text(text)
    print(dest)


if __name__ == "__main__":
    report()
