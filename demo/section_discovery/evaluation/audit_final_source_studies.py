"""Independently count the final published Office and native-client outcomes from their individual trajectories."""

import hashlib
import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from statistics import median
from zipfile import ZipFile

from audit_prose_results import MODELS, RECORDS, ROOT, earned, factual, sha

SOL, LUNA = MODELS


def record(stem):
    return json.loads((RECORDS / (stem + "-20261203.json")).read_bytes())


def receipt_totals(rows):
    out = defaultdict(list)
    for r in rows:
        grade = r["grade"]
        method = r.get("method", r.get("config"))
        blocked = (
            r.get("invalidCitations")
            or grade.get("invalidAnswerCitations")
            or grade.get("invalidSupport")
            or r.get("nativeCitationIssue")
            or r.get("citationIssue")
            or r.get("review", {}).get("invalid")
        )
        assert (earned(grade) and not blocked) == r["pass"], (r["id"], method)
        out[(r["model"], method)].append(r)
    nums = {}
    for k, chosen in out.items():
        inp = sum(r["usage"]["input_tokens"] for r in chosen)
        nums[k] = {
            "attempts": len(chosen),
            "supported": sum(r["pass"] for r in chosen),
            "facts": sum(factual(r["grade"]) for r in chosen),
            "inputTokens": inp,
            "uncachedInput": inp - sum(r["usage"]["cached_input_tokens"] for r in chosen),
            "medianSeconds": median(r.get("seconds", r.get("elapsedSeconds")) for r in chosen),
            "nativeToolAttempts": sum(len(r.get("calls", [])) for r in chosen),
        }
    return nums


def verify_scores(totals, methods, sol, luna):
    assert [[totals[m, c]["supported"] for c in methods] for m in MODELS] == [sol, luna]


def fixed_transfers():
    out = {}
    for name in ("earlier-census", "edition-transfer"):
        stem = "local-context-" + name
        data = record(stem)
        rows = data["trials"]
        values = receipt_totals(rows)
        primary = RECORDS / (stem + "-20261203.json")
        evidence = record(stem + "-evidence")
        assert sha(primary) == evidence["scorecardSHA256"]

        def key(r):
            return r["model"], r.get("method", r.get("arm")), r["id"], r["repeat"]

        per = {key(r): r for r in rows}
        alt = record(stem + "-contiguous")
        assert len(per) == len(alt["trials"]) == 144 and all(
            r["strict"] == r["pass"] == per[key(r)]["pass"] for r in alt["trials"]
        )
        own = {}
        if name == "earlier-census":
            methods = ("plain", "grid_paths", "dated_cells")
            verify_scores(values, methods, [4, 24, 24], [4, 12, 17])
            assert [values[LUNA, c]["facts"] for c in methods] == [4, 17, 21]
            pairs = Counter(
                (per[LUNA, "grid_paths", r["id"], r["repeat"]]["pass"], r["pass"])
                for r in rows
                if (r["model"], r["method"]) == (LUNA, "dated_cells")
            )
            assert (pairs[False, True], pairs[True, False], pairs[False, False] + pairs[True, True]) == (8, 3, 13)
            assert [sum(per[LUNA, c, "E01", rep]["pass"] for rep in (1, 2)) for c in methods[1:]] == [0, 2]
            assert all(
                "lost" in per[LUNA, "dated_cells", "E05", rep]["answer"].lower()
                and "762" in per[LUNA, "dated_cells", "E05", rep]["answer"]
                for rep in (1, 2)
            )
            assert [(values[LUNA, c]["inputTokens"], values[LUNA, c]["uncachedInput"]) for c in methods[1:]] == [
                (308272, 80944),
                (317892, 123844),
            ]
            bound = record(stem + "-native-bindings")
            assert bound["unchangedOriginalRowsAndLabels"] is True
            assert (
                sum(len(r["verifiedCells"]) for r in bound["questions"]) == 87
                and sum(r["verifiedEnclosingHeaders"] for r in bound["questions"]) == 197
            )
            miss = next(r for r in bound["questions"] if r["id"] == "E05")
            assert {v[1] for v in miss["expectedOriginalCells"]} == {"L35", "N35"} and {
                v[1] for v in miss["expectedCellsInReadingAid"]
            } == {"N35"}
            shot = record(stem + "-shorthand")
            assert shot["primarySHA256"] == sha(primary)
            for m, expected in [("grid_paths", 13), ("dated_cells", 18)]:
                affected = [r for r in shot["trials"] if r["model"] == LUNA and r["method"] == m]
                assert len(affected) == 24
                assert sum(r["expanded"] for r in affected) == sum(r["rawRescored"] for r in affected) == expected
            own.update(
                pairedLuna={"wins": 8, "losses": 3, "ties": 13},
                separateShorthandSensitivity=[13, 18],
                nativeBindings=87,
                enclosingHeaders=197,
            )
        else:
            methods = ("passages", "indexed", "tabular")
            verify_scores(values, methods, [10, 12, 22], [10, 11, 18])
            assert all(values[m, "tabular"]["facts"] == 22 for m in MODELS)
            changed = {
                i
                for i, p in evidence["questionPackets"].items()
                if p["indexed"]["packetSHA256"] != p["tabular"]["packetSHA256"]
            }
            assert sorted(changed) == sorted(evidence["changedQuestionIDs"]) and len(changed) == 5
            subset = [r for r in rows if r["id"] in changed]
            scoped = receipt_totals(subset)
            assert [(scoped[m, "indexed"]["supported"], scoped[m, "tabular"]["supported"]) for m in MODELS] == [
                (0, 10),
                (0, 9),
            ]
            assert all(not packet["allListedEvidence"] for packet in evidence["questionPackets"]["E06"].values())
            for m in MODELS:
                for rep in (1, 2):
                    a = per[m, "tabular", "E04", rep]
                    assert a["pass"] and "133" in a["answer"] and "114" in a["answer"]
                assert all(
                    per[m, "tabular", r["id"], r["repeat"]]["grade"]["claims"][i]["correct"]
                    for r in subset
                    if r["model"] == m and r["method"] == "indexed"
                    for i, c in enumerate(r["grade"]["claims"])
                    if c["correct"]
                )
            ratios = {
                m: [round(values[m, c]["inputTokens"] / values[m, c]["supported"]) for c in ("passages", "tabular")]
                for m in MODELS
            }
            assert list(ratios.values()) == [[34928, 16421], [30003, 17334]]
            percentages = [
                round(100 * (values[m, "tabular"]["inputTokens"] / values[m, "passages"]["inputTokens"] - 1), 1)
                for m in MODELS
            ]
            assert percentages == [3.4, 4.0]
            history = record("local-context-historical-reader-answer-audit")
            assert (
                history["primarySHA256"] == sha(primary)
                and history["modelTotals"][LUNA]["tabular"]["blankOnlyBridgeSensitivity"] == 19
            )
            own.update(changedOpeningIDs=sorted(changed), inputPerSupported=ratios, blankOnlySensitivityLuna=19)
        out[name] = {
            "states": {"/".join(k): v for k, v in values.items()},
            "strictAndContiguousAgreeOnAllAttempts": True,
            **own,
        }
    return out


def native_studies():
    source = record("local-native-historical-gsa-mcp")
    rows = source["trials"]
    stat = receipt_totals(rows)
    verify_scores(stat, ["passages", "library", "tabular"], [12, 11, 12], [7, 8, 11])
    assert len(rows) == 72
    costs = {}
    for m, expected in [
        (SOL, [(36, 880568, 14.20), (28, 962097, 14.89)]),
        (LUNA, [(26, 742054, 11.89), (16, 674597, 10.46)]),
    ]:
        actual = [
            (stat[m, c]["nativeToolAttempts"], stat[m, c]["inputTokens"], round(stat[m, c]["medianSeconds"], 2))
            for c in ["passages", "tabular"]
        ]
        assert actual == expected
        costs[m] = actual
    assert all(sum(c["nativeStatus"] == "completed" for c in r["calls"]) <= 4 for r in rows)
    attempts = [(r["id"], r["model"], r["config"]) for r in rows if len(r["calls"]) > 4]
    assert attempts == [("E01", SOL, "library")]
    lookups = [c for r in rows for c in r["calls"] if c["tool"] == "lookup_rows"]
    assert len(lookups) == 36 and sum(c["nativeStatus"] == "completed" for c in lookups) == 26
    recover = [r for r in rows if r["id"] == "E06"]
    assert len(recover) == 6 and all(r["pass"] for r in recover)
    assert sum(any(c["tool"] == "lookup_rows" for c in r["calls"]) for r in recover) == 4
    assert (
        sum(
            any(
                c["tool"] == "lookup_rows" and c["nativeStatus"] == "failed" and c["arguments"].get("table")
                for c in r["calls"]
            )
            for r in recover
        )
        == 3
    )
    assert all(
        len({c["arguments"]["query"] for c in r["calls"] if c["tool"] == "search_passages"}) > 1
        for r in recover
        if r["config"] == "passages"
    )
    named = record("local-context-native-table-scope-replay")
    assert named["sourceRecordSHA256"] == sha(RECORDS / "local-native-historical-gsa-mcp-20261203.json")
    assert len(named["scopedCalls"]) == 10 and sum(bool(r.get("originalCitations")) for r in named["scopedCalls"]) == 7
    assert sum(bool(r.get("sameAsLaterActualCall")) for r in named["scopedCalls"]) == 6
    initial = record("local-native-census-cell-receipts")["trials"]
    selected = [r for r in initial if r["config"] == "cell_receipts"]
    assert len(selected) == 24 and not any(r["usedReceipts"] for r in selected)
    neutral = record("local-native-census-cell-citation-choice")["trials"]
    choose = receipt_totals(neutral)
    adopt = [r for r in neutral if r["config"] == "cell_receipts" and r["usedReceipts"]]
    assert (
        len(adopt) == 13
        and sum(len(r["usedReceipts"]) for r in adopt) == 26
        and sum(r["rawPass"] for r in adopt) == 0
        and sum(r["pass"] for r in adopt) == 11
    )
    assert all(factual(r["grade"]) for r in adopt if r["pass"])
    assert [(c["id"], c["repeat"]) for c in adopt if not c["pass"]] == [("CH08", 1), ("CH08", 2)]
    assert [(choose[LUNA, c]["supported"], choose[LUNA, c]["facts"]) for c in ["ordinary", "cell_receipts"]] == [
        (18, 19),
        (19, 21),
    ]
    assert (
        round(100 * (choose[LUNA, "cell_receipts"]["inputTokens"] / choose[LUNA, "ordinary"]["inputTokens"] - 1), 1)
        == 1.3
    )
    indexed = record("local-context-indexed-mixed-library")["trials"]
    checked = receipt_totals(indexed)
    verify_scores(checked, ["passages", "library", "indexed"], [12, 10, 11], [6, 7, 9])
    per = {(r["model"], r["id"], r["config"]): r for r in indexed}
    trigger = {
        i
        for m, i, c in per
        if c == "indexed"
        and per[m, i, c]["calls"][0]["packetSHA256"] != per[m, i, "library"]["calls"][0]["packetSHA256"]
    }
    assert len(trigger) == 6
    focused = receipt_totals([r for r in indexed if r["id"] in trigger])
    assert [(focused[m, c]["supported"]) for m in MODELS for c in ("library", "indexed")] == [6, 6, 5, 5]
    inp = [
        round(100 * (1 - focused[m, "indexed"]["inputTokens"] / focused[m, "library"]["inputTokens"]), 1)
        for m in MODELS
    ]
    assert inp == [16.9, 24.5]
    # A successful historical call carries the digest of its returned packet.
    calls = [
        sum(1 for r in indexed if r["id"] in trigger and r["config"] == c for a in r["calls"] if "packetSHA256" in a)
        for c in ("library", "indexed")
    ]
    assert calls == [25, 14], calls
    serial = record("local-context-indexed-serial-timing")
    sessions = serial["sessions"]
    pairs = defaultdict(dict)
    for r in sessions:
        pairs[r["id"], r["model"], r["repeat"]][r["mode"]] = r
    assert len(pairs) == 16 and len(sessions) == 32
    saves = [p["library"]["elapsedNativeSeconds"] - p["indexed"]["elapsedNativeSeconds"] for p in pairs.values()]
    assert sum(v > 0 for v in saves) == 11 and round(median(saves), 2) == 1.47
    totals = []
    for mode in ["library", "indexed"]:
        use = [r for r in sessions if r["mode"] == mode]
        total = sum(r["usage"]["input_tokens"] for r in use)
        cached = sum(r["usage"]["cached_input_tokens"] for r in use)
        totals.append([sum(r["fullySupported"] for r in use), total, total - cached])
        positive = [r for r in use if r["id"] == "gsa-new_F01"]
        assert len(positive) == 4 and all(r["fullySupported"] for r in positive)
    assert totals == [[13, 1282672, 200176], [10, 1167188, 232404]]
    eq = record("local-context-indexed-serial-packet-equality")
    assert eq["byQuestion"]["mixed_M10"]["identicalCompleteTrajectories"] == 8
    return {
        "historicalNativeCosts": costs,
        "historicalAttemptsOverFourEmittedCalls": attempts,
        "nativeE06Recoveries": 6,
        "recordedLookupAttempts": len(lookups),
        "resolvedNamedScopes": 7,
        "sameLaterReferences": 6,
        "neutralCellCitationCount": 26,
        "cellCitationAdopters": len(adopt),
        "neutralExpandedPasses": 11,
        "indexedOpeningTriggers": sorted(trigger),
        "triggeredSuccessfulCalls": calls,
        "serialPairedPositiveSavings": 11,
        "serialInputAndSupport": totals,
    }


def period_answers():
    report = record("local-context-period-answers")
    raw = report["trials"]
    summary = receipt_totals(raw)
    assert report["receiptVerification"][LUNA]["fixed-decisions"]["uniqueEphemeralSessions"] == len(raw) == 36
    order = ["plain", "dated_cells", "precise_dates"]
    assert all(summary[LUNA, m]["attempts"] == 12 and summary[LUNA, m]["supported"] == 11 for m in order)
    assert [summary[LUNA, m]["facts"] for m in order] == [11, 11, 12]
    scores = {m: {} for m in order}
    for r in raw:
        scores[r["method"]][r["id"]] = {"supported": r["pass"], "facts": factual(r["grade"])}
    misses = {m: [q for q, g in per.items() if not g["supported"]] for m, per in scores.items()}
    assert misses == {"plain": ["P08"], "dated_cells": ["P05"], "precise_dates": ["P04"]}
    p04 = {r["method"]: r for r in raw if r["id"] == "P04"}
    a, b = p04["dated_cells"], p04["precise_dates"]
    assert a["sourceCitations"] == b["sourceCitations"]
    for t in (a, b):
        assert "307" in t["answer"] and "March 4, 2024" in t["answer"]
        assert re.findall(r"attendance.xlsx.md:L[0-9]+(?:-L[0-9]+)?", t["answer"]) == ["attendance.xlsx.md:L7-L7"]
    source = json.loads((RECORDS / "local-context-precise-date-xml-20261203.json").read_bytes())
    assert [(r["value"], r["leaf"]) for r in source["questions"]["P04"]["physicalValues"].values()] == [
        ("307", "March 4, 2024")
    ]
    alternate = record("local-context-period-citation-sensitivity")
    assert alternate["originalGradeRecordSHA256"] == sha(RECORDS / "local-context-period-answers-20261203.json")
    scrutinized = {(r["id"], r["method"]): r for r in alternate["trials"]}
    counter = Counter()

    def citation_lines(text):
        return {i for a, b in re.findall(r"(?<!\w)L(\d+)(?:-L?(\d+))?", text) for i in range(int(a), int(b or a) + 1)}

    for r in raw:
        review = scrutinized[r["id"], r["method"]]
        assert review["answerSHA256"] == zip_sha(r["answer"].encode())
        written = citation_lines(r["answer"])
        delivered = citation_lines(" ".join(r["sourceCitations"]))
        assert written <= delivered
        want = set((3, 4, 7) if source["questions"][r["id"]]["required"] else (3, 4))
        meets = want <= written and factual(r["grade"]) and not r["grade"]["materialExtra"]
        assert (
            review["missingRequiredLines"] == sorted(want - written) and review["factualAndCitationCoverage"] == meets
        )
        counter[r["method"]] += int(meets)
    assert [counter[m] for m in order] == [11, 9, 9]
    return {
        "individualAnswerTotals": {m: summary[LUNA, m] for m in order},
        "primaryMissIDs": misses,
        "P04SameWrittenReferenceSameValueOppositeSupportDecisions": True,
        "physicalSourceAuditSHA256": sha(RECORDS / "local-context-precise-date-xml-20261203.json"),
        "factualAndExplicitPhysicalCitations": dict(counter),
    }


def completed_storage_soak():
    main = record("local-context-lifecycle-soak")
    proof = record("local-context-lifecycle-soak-reconciliation")
    assert main["state"] == "completed" and proof["soakSHA256"] == sha(
        RECORDS / "local-context-lifecycle-soak-20261203.json"
    )
    counts = main["counts"]
    assert (
        proof["searches"]
        == counts["coldSearch"] + counts["warmSearch"]
        == counts["exactRead"] + counts["concurrentRevisionFences"]
    )
    assert (
        proof["sourceRanges"] == counts["sourceRanges"]
        and proof["contextRangesIncludedInSourceRanges"] == counts["contextRanges"]
    )
    assert (
        proof["totalReplacementsRecoveredFromPersistedGenerations"]
        == counts["publication"]
        == counts["retiredHandleFences"]
    )
    return {
        "sourceSHA256": proof["soakSHA256"],
        "closedStoreChecksSHA256": sha(RECORDS / "local-context-lifecycle-soak-reconciliation-20261203.json"),
        "searches": proof["searches"],
        "elapsedSeconds": proof["elapsedSeconds"],
        "replacements": counts["publication"],
        "rowsWithVerifiedBodyAndStructure": sum(x["documents"] for x in proof["checkedLibraryStores"]),
        "verifiedPersistedRankedPassages": sum(
            x["verifiedPassageTextsAndHeadingPaths"] for x in proof["checkedLibraryStores"]
        ),
    }


def returned_spans(original):
    if "actions" in original:
        return [[s["citation"] for s in a["sources"]] for a in original["actions"]]
    if "calls" in original or "tools" in original:
        return [
            a.get("sources", a.get("originalCitations", a.get("sourceCitations", [])))
            for a in original.get("calls", original.get("tools"))
        ]
    return [original["sourceCitations"]]


def viewer_provenance(packed):
    total = Counter()
    for docs in packed["libraries"].values():
        for doc in docs.values():
            assert any(
                zip_sha((ending.join(doc["lines"]) + suffix).encode()) == doc["sha"]
                for ending in ("\n", "\r\n")
                for suffix in (ending, "")
            )
            assert not doc["locations"] or len(doc["locations"]) == len(doc["lines"])
            total["embeddedOriginalEntries"] += 1
    for panel in packed["panels"]:
        docs = packed["libraries"][panel["cohort"]]
        source = json.loads((RECORDS / panel["record"]).read_bytes())

        def key(r):
            return r["model"], r.get("method", r.get("arm", r.get("config"))), r["id"], r.get("repeat", 1)

        raw = {key(r): r for r in source["trials"]}
        for displayed in panel["trials"]:
            refs = returned_spans(raw[key(displayed)])
            assert refs == [a["refs"] for a in displayed["actions"]]
            total["answerTrajectories"] += 1
            for hits in refs:
                for ref in hits:
                    m = re.fullmatch(r"(.+):L(\d+)(?:-L(\d+))?", ref)
                    assert m and m[1] in docs, (panel["key"], ref)
                    assert 1 <= int(m[2]) <= int(m[3] or m[2]) <= len(docs[m[1]]["lines"]), ref
                    total["returnedRangesMatchingReceiptsAndInBounds"] += 1
    with ZipFile(ROOT / "output/file-library-demo.zip") as bundle:
        manifest = json.loads(bundle.read("file-manifest.json"))["viewer"]
    assert total["answerTrajectories"] == manifest["answers"]
    assert total["embeddedOriginalEntries"] == manifest["verifiedSourceEntries"]
    assert len(packed["panels"]) == manifest["panels"]
    assert total["returnedRangesMatchingReceiptsAndInBounds"] >= total["answerTrajectories"]
    return dict(total)


def native_viewer_actions(displayed, original):
    if "calls" in original:
        expected = [c.get("sources", c.get("sourceCitations", [])) for c in original["calls"]]
        assert len(displayed["actions"]) == len(original["calls"])
        for visible, call in zip(displayed["actions"], original["calls"], strict=True):
            assert visible["tool"] == call["tool"] and visible.get("rejection") == call.get("localRejection")
            if call.get("nativeStatus") == "failed" or "localRejection" in call:
                assert visible["error"]
    else:
        expected = [original["sourceCitations"]]
    assert [v["refs"] for v in displayed["actions"]] == expected
    assert displayed["strict"] == (original["pass"] and not original.get("review", {}).get("spanning"))
    raw = original.get("rawAnswer")
    assert displayed["rawAnswer"] == (raw if raw is not None and raw != original["answer"] else None)
    if "usedReceipts" in original:
        assert displayed["selectedCitationCount"] == len(original["usedReceipts"])
    if original.get("rawReviewMode") == "independent_unexpanded":
        assert displayed["rawSupport"] == original["rawPass"]
    return sum(map(len, expected))


def zip_sha(data):
    return hashlib.sha256(data).hexdigest()


def distributed_record(path, data):
    original = ROOT.joinpath(*path.parts)
    core = {f"local-context-{key}-20261203.json" for key in ("confirm", "main", "mixed", "public-rates", "reserve")}
    if path.name not in core and path.name != "local-context-period-answer-audit-20261203.json":
        assert sha(original) == zip_sha(data), str(path)
        return False
    raw = json.loads(original.read_bytes())
    public = json.loads(data)
    assert public.pop("originalRecordSHA256") == sha(original), str(path)
    if path.name in core:
        assert raw["quotaGuard"].pop("accountWideMeterByTierAndArm")
    else:
        assert raw["privateReceipts"].pop("accountMeterStart")
        assert raw["privateReceipts"].pop("accountMeterAfterAllReviews")
    assert public == raw, str(path)
    return True


def packaged_files(bundle, packed):
    files = json.loads(bundle.read("file-manifest.json"))["files"]
    assert set(files) == set(bundle.namelist()) - {"file-manifest.json"}
    assert len(files) + 1 == len(bundle.infolist())
    trimmed = []
    for entry in bundle.infolist():
        n = entry.filename
        path = PurePosixPath(n)
        assert not path.is_absolute() and ".." not in path.parts and (entry.external_attr >> 16) & 0o170000 != 0o120000
        if n == "file-manifest.json":
            continue
        data = bundle.read(n)
        assert (len(data), zip_sha(data)) == (files[n]["bytes"], files[n]["sha256"]), n
        if path.suffix in (".json", ".html", ".py", ".txt", ".md"):
            forbidden = (
                b'"accountWideMeterByTierAndArm"',
                b'"accountMeterStart"',
                b'"accountMeterAfterAllReviews"',
                b'"usedPercent"',
                b'"windowDurationMins"',
                b'"resetsAt"',
            )
            assert not any(key in data for key in forbidden), n
        if path.parts[0] == "records":
            if distributed_record(path, data):
                trimmed.append(n)
        elif path.parts[0] == "output":
            assert sha(ROOT / n) == files[n]["sha256"], n
    assert len(trimmed) == 6
    body = bundle.read("output/source-context-demo.html")
    assert not any(p in body for p in (str(Path.home()).encode() + b"/", b"/private/tmp/", b"file:///"))
    report = record("local-census-standalone-store")
    db = ROOT / "output/worksheet-cells.sqlite"
    assert (
        files["storage/worksheet-cells.sqlite"]["sha256"] == report["verifiedExport"]["database"]["sha256"] == sha(db)
    )
    sql = bundle.read("storage/south-dakota.sql").decode()
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        actual = connection.execute(sql).fetchall()
    assert [(r[0], r[1], r[2], r[3]) for r in actual] == [
        ("P52", ".South Dakota", "7984", "Number"),
        ("R52", ".South Dakota", "48438", "Number"),
    ]
    assert "July 1, 2024" in actual[0][4] and "April 1, 2020" in actual[1][4]
    assert all(r[5] and r[6] == "Release Date: January 2026" for r in actual)
    source = record("local-census-stored-worksheet-mcp")
    sweep = source["allPublishedRowsThroughRealStdio"]
    assert sum(b["rowLookups"] for b in source["books"].values()) == sweep["rowLookups"] == 342
    assert sum(b["valueCells"] for b in source["books"].values()) + sweep["rowLabelCells"] == 4731
    assert sweep["exactSourceRanges"] == 1020 and len(source["priorActualAgentCellCalls"]["replayedCoreSHA256"]) == 12
    sql_values = {r[0]: r[2] for r in actual}
    assert {v["cell"]: v["value"] for v in source["southDakota"]["cells"]} == sql_values
    measures = source["localStdioTiming"]["methods"]
    assert sorted(d["warmMs"]["p50"] for d in measures.values()) == [0.093, 0.159]
    qualification = record("local-census-cell-citation-qualification")
    assert sum(b["cells"] for b in qualification["workbooks"].values()) == 3135
    assert sum(b["parentAnchors"] for b in qualification["workbooks"].values()) == 7125
    native = record("local-context-historical-workbook-question-review")["sources"]
    for f, rec in native.items():
        assert files["originals/historical-editions/" + f]["sha256"] == rec["originalSHA256"]
        doc = packed["libraries"]["gsa-editions"][f + ".md"]
        assert zip_sha(("\n".join(doc["lines"]) + "\n").encode()) == doc["sha"] == rec["snapshotSHA256"]
        assert len(doc["locations"]) == len(doc["lines"])
        assert sum(bool(loc) for loc in doc["locations"]) == rec["populatedRows"]
    fixture = ROOT / "demo/source_context/public_census/earlier_editions"
    for name, doc in packed["libraries"]["earlier-census"].items():
        source = fixture / "corpus" / name
        assert doc["lines"] == source.read_text().splitlines()
        assert (
            doc["sha"] == sha(source)
            and sha(fixture / "originals" / doc["native"])
            == files["originals/earlier-census/" + doc["native"]]["sha256"]
        )
        for ln, location in zip(doc["lines"], doc["locations"], strict=True):
            coordinates = re.findall(r'(?:^| \| )([A-Z]+[0-9]+(?::[A-Z]+[0-9]+)?)="', ln)
            assert location == (
                doc["native"].removesuffix(".xlsx") + " · " + (", ".join(coordinates) if coordinates else "Blank row")
            )
    period_ok = False
    if "period-answers" in packed["libraries"]:
        fixture = ROOT / "demo/source_context/period_transfer"
        original = fixture / "attendance.xlsx"
        assert files["originals/box-office/attendance.xlsx"]["sha256"] == sha(original)
        view = packed["libraries"]["period-answers"]["attendance.xlsx.md"]
        assert view["native"] == original.name and view["sha"] == sha(fixture / "corpus/attendance.xlsx.md")
        assert view["lines"] == (fixture / "corpus/attendance.xlsx.md").read_text().splitlines()
        audit = record("local-context-precise-date-xml")
        for q in audit["questions"].values():
            for cell, vals in q["physicalValues"].items():
                assert cell in view["locations"][6].split(" · ")[1].split(", ")
                assert vals["header"] in view["locations"][2].split(" · ")[1].split(", ")
        period_ok = True
    return {
        "archiveSHA256": sha(ROOT / "output/file-library-demo.zip"),
        "manifestPayloadsVerified": len(files),
        "exactRawMinusPrivateMeterWithOriginalHash": sorted(trimmed),
        "physicalBoxOfficeOriginalAndViewerLinked": period_ok,
        "historicalWorkbookHashes": {f: v["originalSHA256"] for f, v in native.items()},
        "embeddedHistoricalPopulatedRows": sum(r["populatedRows"] for r in native.values()),
        "earlierCensusFullViews": len(packed["libraries"]["earlier-census"]),
        "symlinksInArchive": 0,
        "portableSQLVerifiedCells": sql_values,
        "sharedStoredItemBytes": report["verifiedExport"]["serializedItemsBytes"],
        "storedMCPComparedNativeRows": sweep["rowLookups"],
        "storedMCPComparedSourceRanges": sweep["exactSourceRanges"],
    }


def native_historical_cells(bundle, packed):
    """Compare every projected historical GSA value with the archive's original Workbook object."""
    from openpyxl import load_workbook
    from openpyxl.utils.cell import column_index_from_string

    from fli_demo.native_source_audit import split_cells, underlying

    req = record("local-context-historical-workbook-question-review")
    wanted = defaultdict(lambda: defaultdict(dict))
    for cases in req["questions"].values():
        if isinstance(cases, list):
            for case in cases:
                vals = wanted[case["workbook"]]
                for key, v in case["cells"].items():
                    col, n = re.fullmatch(r"([A-Z]+)([0-9]+)", key).groups()
                    row = vals[int(n)]
                    colnum = column_index_from_string(col)
                    assert colnum not in row or row[colnum] == str(v)
                    row[colnum] = str(v)
    population = positions = checked = 0
    rochester, nebraska = [], []
    for name, rec in req["sources"].items():
        doc = packed["libraries"]["gsa-editions"][name + ".md"]
        addresses = {}
        for ln, location in zip(doc["lines"], doc["locations"], strict=True):
            if not location:
                assert not ln or bool(re.fullmatch(r"\| (?:--- \| )*--- \|", ln))
                continue
            sheet, span = location.split(" · ")
            m = re.fullmatch(r"([A-Z]+)([0-9]+):([A-Z]+)([0-9]+)", span)
            assert sheet == rec["sheet"] and m and m[2] == m[4]
            n = int(m[2])
            assert n not in addresses
            addresses[n] = (column_index_from_string(m[1]), column_index_from_string(m[3]), ln)
        native = load_workbook(
            io.BytesIO(bundle.read("originals/historical-editions/" + name)), read_only=True, data_only=False
        )
        count = 0
        try:
            assert native.sheetnames == [rec["sheet"]]
            ws = native[rec["sheet"]]
            ws.reset_dimensions()
            for n, cells in enumerate(ws.iter_rows(), 1):
                if n not in addresses:
                    assert all(c.value is None or not str(c.value).strip() for c in cells)
                    continue
                first, last, ln = addresses.pop(n)
                assert all(
                    c.value is None or not str(c.value).strip()
                    for j, c in enumerate(cells, 1)
                    if not first <= j <= last
                )
                values = [underlying(cells[j - 1]) if j <= len(cells) else "" for j in range(first, last + 1)]
                assert values == ([ln[2:]] if ln.startswith("# ") else split_cells(ln)), (name, n)
                if n == rec["headerPhysicalRow"]:
                    assert values == rec["headers"]
                for col, expected in wanted[name].pop(n, {}).items():
                    assert first <= col <= last and values[col - first] == expected
                    checked += 1
                if name == "rates22.xlsx" and n > rec["headerPhysicalRow"] and values[2] == "Rochester":
                    rochester.append((n, values[1], values[6]))
                if name == "zip23.xlsx" and n > rec["headerPhysicalRow"] and values[5] == "68046":
                    nebraska.append((n, values[1], values[6], values[15]))
                assert "voucher" not in ln.lower() and "occupancy tax" not in ln.lower()
                positions += len(values)
                count += 1
        finally:
            native.close()
        assert not addresses and not wanted[name] and count == rec["populatedRows"]
        population += count
    assert population == req["totalPopulatedRowsScanned"] == 86548
    assert rochester == [(369, "MN", "133"), (467, "NY", "114")]
    assert nebraska == [(30158, "Standard Rate", "2023", "98"), (30159, "Omaha", "2023", "110")]
    return {
        "populatedOriginalRows": population,
        "physicalValuesIncludingBlanks": positions,
        "namedGoldCoordinatesChecked": checked,
        "completeRochesterSourceRows": rochester,
        "completeFY2023Zip68046SourceRows": nebraska,
        "negativeControls": ["E09", "E10"],
    }


def portable_mcp(bundle):
    receipt = record("local-census-portable-worksheet-mcp")
    assert sum(b["rows"] for b in receipt["workbooks"].values()) == receipt["physicalRows"] == 342
    assert (
        sum(b["dataCells"] for b in receipt["workbooks"].values()) + 342
        == receipt["cellSlotsIncludingRowLabels"]
        == 4731
    )
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td) / "moved bundle" / "storage"
        folder.mkdir(parents=True)
        for name, digest in receipt["assets"].items():
            data = bundle.read("storage/" + name)
            assert zip_sha(data) == digest
            if name.endswith(".py"):
                assert data == (ROOT / "demo/source_context/standalone_store" / name).read_bytes()
            (folder / name).write_bytes(data)
        config = subprocess.run(
            [sys.executable, "-I", "-S", str(folder / "mcp_reader.py"), "--client-config"],
            cwd=td,
            capture_output=True,
            check=True,
            timeout=15,
            text=True,
        )
        server = json.loads(config.stdout)["mcpServers"]["worksheet-cells"]
        assert server["command"] == sys.executable and server["args"] == [
            "-I",
            "-S",
            str((folder / "mcp_reader.py").resolve()),
        ]
        asks = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "portable-proof", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
        ]
        for i, (workbook, row, cols) in enumerate(
            [
                ("census25-chg.xlsx", "South Dakota", ["P", "R"]),
                ("census25-chg.xlsx", "Nonexistent Province", ["P"]),
                ("census25-chg.xlsx", "South Dakota", ["ZZ"]),
            ],
            3,
        ):
            asks.append(
                {
                    "id": i,
                    "method": "tools/call",
                    "params": {
                        "name": "read_worksheet_cells",
                        "arguments": {"workbook": workbook, "row": row, "columns": cols},
                    },
                }
            )
        request = "".join(json.dumps({"jsonrpc": "2.0", **call}) + "\n" for call in asks)
        session = subprocess.run(
            [server["command"], *server["args"]],
            cwd=td,
            input=request,
            capture_output=True,
            check=True,
            timeout=15,
            text=True,
        )
        response = {r["id"]: r["result"] for r in map(json.loads, session.stdout.splitlines())}
        assert set(response) == {1, 2, 3, 4, 5}
        (definition,) = response[2]["tools"]
        assert definition["name"] == "read_worksheet_cells"
        actual = response[3]["structuredContent"]
        assert actual == json.loads(response[3]["content"][0]["text"]) == receipt["example"]
        assert [(r["cell"], r["value"], r["headers"][-1]) for r in actual["cells"]] == [
            ("P52", "7984", "Number"),
            ("R52", "48438", "Number"),
        ]
        assert response[4]["structuredContent"]["matchingRows"] == 0 and not response[4]["structuredContent"]["cells"]
        assert response[5]["isError"] and all(
            sha(folder / name) == digest for name, digest in receipt["assets"].items()
        )
    return {
        "handshake": True,
        "advertisedTool": definition["name"],
        "dataAndHeaderPathsMatchSourceReceipt": True,
        "successAndNegativeControls": 3,
        "assetsByteIdenticalAfterRun": True,
        "originalQualificationRows": 342,
        "originalQualificationPositions": 4731,
    }


def offline_packaging(packed, physical=False):
    with ZipFile(ROOT / "output/file-library-demo.zip") as bundle:
        result = packaged_files(bundle, packed)
        if physical:
            result["independentRelocatedStdio"] = portable_mcp(bundle)
            result["allFourNativeHistoricalWorkbooks"] = native_historical_cells(bundle, packed)
        return result
