"""Independently rebuild the prose study scores, question-paired intervals and public demonstration checks."""

import argparse
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]
RECORDS = ROOT / "records"
MODELS = ["gpt-6.2-sol", "gpt-6-luna"]
RELEASES = [
    "main",
    "confirm",
    "reserve",
    "mixed",
    "confirm-governing-development",
    "confirm-masthead-development",
    "mixed-masthead-development",
    "native-depth",
    "native-guided-depth",
]
DOCUMENTS = ["automatic-source-context-20261203.md", "local-context-accuracy-and-provenance-20261203.md"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def file_for(name):
    return RECORDS / ("local-context-" + name + "-20261203.json")


def earned(grade):
    claims = grade.get("claims", [])
    return bool(claims) and all(c["correct"] and c["supported"] for c in claims) and not grade["materialExtra"]


def factual(grade):
    return bool(grade.get("claims")) and all(c["correct"] for c in grade["claims"])


def normalize(study):
    primary = file_for(study)
    report = read(primary)
    native = study.startswith("native-")
    hashes = {"primary": sha(primary)}
    alternate = {}
    if not native:
        sensitivity = file_for(study + "-contiguous")
        check = read(sensitivity)
        assert sha(primary) == check["primarySHA256"]
        hashes["continuous"] = sha(sensitivity)
        alternate = {(r["model"], r["arm"], r["id"], r["repeat"]): r for r in check["trials"]}
    all_rows = {}
    for r in report["trials"]:
        arm = r["config"] if native else r["arm"]
        key = (r["model"], arm, r["id"], r.get("repeat", 1))
        if native:
            grade = r.get("grade", {})
            evidence = grade.get("grade", {})
            correct = earned(evidence) and r["attemptStatus"] == "completed" and r.get("evidenceCalls", 0) > 0
            supported = correct and not grade.get("invalid") and not r.get("nativeCitationIssue")
            assert bool(supported) == r["pass"]
            strict = supported and not grade.get("spanning")
            if "singleResultReferencePass" in r:
                assert bool(strict) == r["singleResultReferencePass"]
            cf, sf = factual(evidence), factual(evidence)
        else:
            strict = r["status"] == "answer" and earned(r) and not r["invalidCitations"]
            assert bool(strict) == r["pass"]
            alt = alternate[key]
            assert r["pass"] == alt["strict"]
            updated = alt.get("review", {}).get("grade")
            if updated:
                assert not alt["invalid"] and alt["spanning"]
            supported = earned(updated) if updated else bool(strict)
            assert supported == alt["pass"]
            cf, sf = factual(updated or r), factual(r)
        assert key not in all_rows
        all_rows[key] = {
            "strict": int(bool(strict)),
            "continuous": int(bool(supported)),
            "strictFacts": int(sf),
            "continuousFacts": int(cf),
            "seconds": r.get("wallSeconds", r.get("elapsedSeconds")),
            "input": r["usage"].get("input_tokens", 0),
            "reportedUsage": bool(r["usage"]),
        }
    assert native or len(alternate) == len(all_rows)
    return all_rows, hashes


def sums(rows):
    return {
        k: sum(r[k] for r in rows)
        for k in ["strict", "continuous", "strictFacts", "continuousFacts", "input", "reportedUsage"]
    } | {"n": len(rows), "medianSeconds": round(statistics.median(r["seconds"] for r in rows), 2)}


def paired(left, right, outcome):
    assert left.keys() == right.keys()
    groups = defaultdict(list)
    for (q, rep), val in left.items():
        groups[q].append(right[q, rep][outcome] - val[outcome])
    repeat_counts = {len(values) for values in groups.values()}
    assert len(repeat_counts) == 1
    n = len(groups)
    denom = len(left)
    differences = Counter(sum(v) for v in groups.values())
    # The empirical question bootstrap has n**n equally weighted ordered draws. Convolution
    # yields the exact discrete interval; all attempts for a sampled question stay together.
    distribution = {0: 1}
    for _ in range(n):
        nxt = Counter()
        for x, a in distribution.items():
            for y, b in differences.items():
                nxt[x + y] += a * b
        distribution = nxt
    total = sum(distribution.values())
    assert total == n**n

    def percentile(numerator):
        cumulative = 0
        for d, ways in sorted(distribution.items()):
            cumulative += ways
            if cumulative * 40 >= numerator * total:
                return round(100 * d / denom, 2)

    return {
        "questions": n,
        "attemptsPerArm": denom,
        "passes": [sum(r[outcome] for r in t.values()) for t in [left, right]],
        "rightFavoredIDs": sorted(q for q, v in groups.items() if sum(v) > 0),
        "leftFavoredIDs": sorted(q for q, v in groups.items() if sum(v) < 0),
        "ties": differences[0],
        "differencePoints": round(100 * sum(sum(v) for v in groups.values()) / denom, 2),
        "questionBootstrapPercentiles95": [percentile(1), percentile(39)],
    }


def slice_arm(rows, model, arm):
    return {(q, i): v for (m, a, q, i), v in rows.items() if (m, a) == (model, arm)}


def benchmark_checks():
    def proj(name):
        return read(file_for(name))["results"]["scale"]["512"]

    before, after = proj("projection-broad-postings"), proj("projection")
    assert before["sourceParity"] == after["sourceParity"]
    ms = after["warm"]["searchWithContext"]
    assert (before["candidateDocsPerSearch"]["p50"], after["candidateDocsPerSearch"]["p50"]) == (473, 3)
    assert (round(ms["p50Ms"], 2), round(ms["p95Ms"], 2)) == (2.68, 8.03)
    return {
        "candidateDocumentsP50": [473, 3],
        "localSearchMs": [ms["p50Ms"], ms["p95Ms"]],
        "sourceParity": after["sourceParity"],
    }


def workbooks(directory):
    from openpyxl import load_workbook

    by = {}
    for year in [2026, 2027]:
        path = directory / f"zip{year % 100}.xlsx"
        w = load_workbook(path, read_only=True, data_only=True)
        try:
            assert len(w.sheetnames) == 1
            sheet = w.active
            rows = sheet.iter_rows(values_only=True)
            header = [str(x).lower() for x in next(rows)]
            fields = {k: header.index(k) for k in ["zip", "county", "meals", "fiscalyear"]}
            seen = Counter()
            example = []
            cells = 0
            nonblank_cells = 0
            for i, row in enumerate(rows, 2):
                code = row[fields["zip"]]
                assert isinstance(code, str) and re.fullmatch(r"\d{5}", code) and row[fields["fiscalyear"]] == year
                seen[code] += 1
                cells += len(row)
                nonblank_cells += sum(value is not None and value != "" for value in row)
                if code == "02554":
                    example.append({"row": i, "county": row[fields["county"]], "meals": row[fields["meals"]]})
            by[str(year)] = {
                "workbookSHA256": sha(path),
                "sheet": sheet.title,
                "rows": sum(seen.values()),
                "cellPositions": cells,
                "nonblankCells": nonblank_cells,
                "multirowZIPs": sum(n > 1 for n in seen.values()),
                "ZIP02554": example,
            }
        finally:
            w.close()
    measured = read(RECORDS / "local-complete-gsa-key-lookup-20261203.json")
    assert all(r["multirowZIPs"] == 1839 for r in by.values())
    assert sum(r["rows"] for r in by.values()) == measured["completeOriginalRows"]["checkedRows"] == 84716
    assert sum(r["cellPositions"] for r in by.values()) == measured["completeOriginalRows"]["boundCells"] == 1694320
    assert sorted((r["county"], r["meals"]) for r in by["2026"]["ZIP02554"]) == [
        ("Nantucket County, MA", 92),
        ("Plymouth County, MA", 80),
    ]
    assert [round(measured["lookupBoundMs"][k], 2) for k in ["p50", "p95"]] == [0.12, 0.22] and round(
        measured["buildSeconds"], 2
    ) == 4.38
    return by


def census_workbook(path):
    from openpyxl import load_workbook

    w = load_workbook(path, data_only=True)
    try:
        sheet = w["NST-EST2025-CHG"]
        assert sheet["A52"].value == ".South Dakota"
        assert sheet["P52"].value == 7984 and sheet["R52"].value == 48438
        assert sheet["P5"].value == sheet["R5"].value == "Number"
        assert [sheet[c].value for c in ["T52", "V52"]] == [34, 33]
        assert all(c in {str(m) for m in sheet.merged_cells.ranges} for c in ["P3:Q4", "R3:S4", "T3:W3"])
        assert "2024" in sheet["P3"].value and "2020" in sheet["R3"].value and "Rank" in sheet["T3"].value
        return {
            "workbookSHA256": sha(path),
            "sheet": sheet.title,
            "stateCell": "A52",
            "annualCell": "P52",
            "annual": 7984,
            "cumulativeCell": "R52",
            "cumulative": 48438,
            "rankCells": ["T52", "V52"],
            "rankValues": [34, 33],
        }
    finally:
        w.close()


def public_headlines():
    dashboard = read(RECORDS / "local-source-context-comparison-20261203.json")["studies"]
    pairs = {}
    for name, left, right, n, sol, luna in [
        ("census", "plain", "grid_paths", 16, (3, 15), (3, 12)),
        ("cell-live", "passages", "worksheet", 12, (9, 12), (1, 8)),
        ("office", "plain", "row_context", 52, (28, 48), (23, 39)),
        ("collisions", "plain", "family", 32, (20, 32), (18, 29)),
        ("full-library", "passages", "library", 12, (9, 10), (4, 8)),
        ("depth", "search", "adaptive", 16, (15, 12), (9, 8)),
        ("office-live", "plain", "context", 26, (26, 26), (20, 21)),
        ("time-live", "search", "computation", 12, (9, 12), (2, 7)),
    ]:
        scores = dashboard[name]["scores"]
        for m, expected in zip(MODELS, [sol, luna], strict=True):
            assert [scores[m][c]["n"] for c in [left, right]] == [n, n]
            assert tuple(scores[m][c]["pass"] for c in [left, right]) == expected
        pairs[name] = {"methods": [left, right], "attemptsPerArm": n, "solPasses": sol, "lunaPasses": luna}
    office = dashboard["office-live"]["scores"]
    assert [round(office[MODELS[0]][c]["seconds"], 1) for c in ["plain", "context"]] == [38.9, 32.8]
    assert [office[MODELS[0]][c]["input"] for c in ["plain", "context"]] == [61550, 55447]
    assert office[MODELS[1]]["compact"]["pass"] == 23
    receipt = dashboard["receipts"]["scores"][MODELS[1]]
    assert [(receipt[c]["pass"], receipt[c]["facts"]) for c in ["ordinary", "receipts"]] == [(16, 24), (24, 24)]
    receipt_input_change = round(100 * (receipt["receipts"]["input"] / receipt["ordinary"]["input"] - 1), 1)
    assert receipt_input_change == 11.8
    original = read(RECORDS / "local-iana-result-citation-qualification-20261203.json")["checks"]["sourceBindings"]
    assert original == 59402
    evidence = read(file_for("full-library-evidence"))["byModel"][MODELS[1]]
    assert (
        evidence["library"]["finalHadAll"],
        evidence["passages"]["finalHadAll"],
        evidence["library"]["failedAfterAllListedVisible"],
    ) == (10, 1, 3)
    citations = read(file_for("census-cell-citations"))["byModel"]
    assert all(c["grid_paths"]["dataRowCited"] == c["grid_paths"]["dataRowVisible"] == 13 for c in citations.values())
    wca = read(file_for("wca-section-opportunity"))["opening"]
    assert [wca["methods"][m]["medianSourceBytesPerTrajectory"] for m in ["plain", "sections"]] == [3143, 15517]
    assert [wca["methods"][m]["allSubstantiveRanges"] for m in ["plain", "nearby2", "sections"]] == [16, 18, 18]
    assert (
        wca["firstCompleteSubstantiveScope"]["unrankedDocument"] + wca["firstCompleteSubstantiveScope"]["documents"]
        == 15
    )
    staging = read(RECORDS / "local-native-key-staging-20261203.json")
    paused = staging["pausedWriterFreshCLI"]
    assert (paused["nextItem"], paused["plannedItems"]) == (240, 5914)
    warm = staging["freshStdio"]["milliseconds"]
    assert warm["mcpThroughFirstToolResult"]["n"] == 15 and round(warm["mcpThroughFirstToolResult"]["p50"]) == 149
    assert round(warm["warmStdioToolCall"]["p50"], 2) == 0.35
    buckets = read(RECORDS / "local-native-key-buckets-20261203.json")["layouts"]
    assert [round(buckets[k]["physicalDatabaseBytes"] / 1e6, 2) for k in ["buckets4096", "per-key"]] == [30.66, 65.45]
    rebuild = read(RECORDS / "local-native-key-projection-20261203.json")["freshProcessFirstLookup"]["fullTable"][
        "milliseconds"
    ]
    assert rebuild["n"] == 7 and round(rebuild["p50"] / 1000, 2) == 3.42
    routing = read(RECORDS / "local-reader-routing-replay-20261203.json")["results"]
    routed = {}
    for arm in ["alwaysSmall", "sourceRouted", "alwaysLarge"]:
        subset = [v["policies"][arm] for v in routing.values()]
        routed[arm] = {
            "n": sum(s["questions"] for s in subset),
            "passes": sum(s["fullySupported"] for s in subset),
            "facts": sum(s["allFactsCorrect"] for s in subset),
            "input": sum(s["providerTokens"]["input_tokens"] for s in subset),
            "smallModelUsed": sum(s["modelCounts"].get(MODELS[1], 0) for s in subset),
        }
    assert [(routed[c]["n"], routed[c]["passes"], routed[c]["facts"], routed[c]["smallModelUsed"]) for c in routed] == [
        (42, 37, 39, 42),
        (42, 40, 42, 9),
        (42, 40, 42, 0),
    ]
    assert round(100 * (1 - routed["sourceRouted"]["input"] / routed["alwaysLarge"]["input"]), 1) == 3.7
    return {
        "outcomeRows": pairs,
        "ianaContributingRecords": original,
        "ianaReceiptInputChangePercent": receipt_input_change,
        "routing": routed,
        "checkedCensusRowCitationsPerModel": 13,
    }


def links():
    report = {}
    demos = {}
    for name in DOCUMENTS:
        p = ROOT / "docs" / name
        text = p.read_text()
        found = []
        for url in re.findall(r"\]\(([^)]+)\)", text):
            parts = urlsplit(url)
            if parts.scheme or not parts.path:
                continue
            target = (p.parent / unquote(parts.path)).resolve()
            assert target.exists(), (name, url)
            if parts.fragment and target.suffix == ".md":
                headings = [
                    re.sub(r"[^\w -]", "", t.lower()).replace(" ", "-")
                    for t in re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                ]
                assert parts.fragment in headings, (name, url)
            if parts.fragment.startswith("panel=") and target.suffix == ".html":
                if target not in demos:
                    block = re.search(
                        r'<script type="application/json" id="study-data">(.*?)</script>', target.read_text(), re.S
                    )
                    demos[target] = {p["key"]: p for p in json.loads(block[1])["panels"]}
                fields = {k: v[0] for k, v in parse_qs(parts.fragment).items()}
                panel = demos[target][fields["panel"]]
                question = fields.get("q")
                model = fields.get("model", panel["models"][0])
                assert model in panel["models"] and (question is None or question in panel["questions"])
                for side in ["left", "right"]:
                    if side not in fields:
                        continue
                    assert fields[side] in panel["methods"]
                    assert any(
                        (question is None or r["id"] == question)
                        and (r["model"], r["method"], r["repeat"]) == (model, fields[side], int(fields.get("rep", 1)))
                        for r in panel["trials"]
                    )
            found.append(url)
        report[name] = {"documentSHA256": sha(p), "verifiedLocalTargets": len(found)}
    return report


def recent_source_checks():
    fixture = ROOT / "demo/source_context/public_census/earlier_editions"
    manifest = read(fixture / "evaluation/manifest.json")
    hashes = {
        "questionsSHA256": "evaluation/questions.json",
        "goldSHA256": "evaluation/gold.json",
        "nativeValidationSHA256": "provenance/independent-gold-check.json",
        "caseSpecSHA256": "cases.py",
        "verifierSHA256": "seal.py",
    }
    assert all(sha(fixture / name) == manifest[key] for key, name in hashes.items())
    assert {p.name: sha(p) for p in (fixture / "corpus").glob("*.md")} == manifest["documents"]
    sources = read(fixture / "provenance/sources.json")
    originals = [*fixture.glob("originals/*"), *fixture.glob("validation/*")]
    assert len(originals) == len(sources) == 4 and all(p.is_file() and not p.is_symlink() for p in originals)
    assert all(sha(p) == sources[p.name]["sha256"] for p in originals)
    observations = read(fixture / "provenance/independent-gold-check.json")["observations"]
    assert len(observations) == 19 and sum(v["csvComputed"] is not None for v in observations) == 18
    lines = {p.name: p.read_text().splitlines() for p in (fixture / "corpus").glob("*.md")}
    cited = 0
    for case in read(fixture / "evaluation/gold.json"):
        for claim in case["claims"]:
            for span in claim.get("evidence", []):
                assert "\n".join(lines[span["file"]][span["start"] - 1 : span["end"]]) == span["quote"]
                cited += 1

    bench = read(RECORDS / "local-census-worksheet-store-20261203.json")
    assert sha(ROOT / "src/fli_demo/worksheet_store.py") == bench["implementationSHA256"]
    rows = positions = 0
    for name, record in bench["verification"]["workbooks"].items():
        candidates = [
            folder / "originals" / name for folder in [fixture, ROOT / "demo/source_context/libraries/census"]
        ]
        (source,) = [p for p in candidates if p.is_file()]
        profile = read(source.parent.parent / "provenance" / (name + ".md.grid.json"))
        assert sha(source) == record["workbookSHA256"] == profile["workbookSHA256"]
        n, width = len(profile["rowLabels"]), len(profile["columnPaths"])
        assert (n, width) == (record["bodyRows"], record["columns"])
        rows += n
        positions += n * width
    assert (rows, positions) == (342, 4731)
    layouts = bench["layouts"]
    assert [layouts[m]["serializedItemBytes"] for m in ["inline", "shared"]] == [659092, 199389]
    assert round(100 * (1 - 199389 / 659092), 2) == 69.75
    examples = re.findall(
        r"```json\n(.*?)\n```", (ROOT / "demo/source_context/census-worksheet-store.md").read_text(), re.S
    )
    row_example, header_example = map(json.loads, examples)
    assert all(bench["samples"]["rowItem"][k] == v for k, v in row_example.items())
    assert all(bench["samples"]["headerItemExcerpt"][k] == v for k, v in header_example.items())
    assert row_example["headerId"] == header_example["id"]
    original = bench["samples"]["reconstructedRequestedCells"]["matches"][0]["values"]
    assert [original[c]["value"] for c in ("P", "R")] == ["7984", "48438"]

    flat = read(RECORDS / "local-tabular-development-20261203.json")
    assert all(sha(ROOT / f) == h for f, h in flat["implementationSHA256"].items())
    assert {k for k, rec in flat["cases"].items() if rec["changed"]} == {"F02", "F06"}
    perf = read(RECORDS / "local-tabular-development-performance-20261203.json")["corpora"]
    for name, scope in perf.items():
        assert scope["matchedProcessPairs"] == len(scope["measuredPairs"]) == 12
        m = scope["modes"]
        assert [
            sum(v["presentTargetRows"] for v in m[arm]["perQuestion"].values()) for arm in ["indexed", "tabular"]
        ] == [int(name == "five"), 3]
    return {
        "earlierCensusQuestions": 12,
        "earlierCensusOriginalSpans": cited,
        "earlierCensusPositiveFacts": len(observations),
        "nativeStorePhysicalRows": rows,
        "nativeStorePhysicalCellPositions": positions,
        "storePayloadBytes": {k: v["serializedItemBytes"] for k, v in layouts.items()},
        "controlledFlatDevelopmentPackets": len(flat["cases"]),
        "balancedPerformancePairsPerLibrary": 12,
    }


def source_annotations():
    result = {}
    for cohort in ["main", "confirm", "reserve", "mixed"]:
        library = ROOT / "demo/source_context/libraries" / cohort
        manifest = read(library / "evaluation/manifest.json")
        paths = {p.name: p for p in (library / "corpus").glob("*.md")}
        assert {name: sha(p) for name, p in paths.items()} == manifest["documents"]
        docs = {name: p.read_text().splitlines() for name, p in paths.items()}
        gold = library / "evaluation/gold.json"
        assert sha(gold) == manifest["goldSHA256"]
        cases = read(gold)
        verified = 0
        for case in cases:
            for claim in case["claims"]:
                for e in claim.get("evidence", []):
                    assert 0 < e["start"] <= e["end"] <= len(docs[e["file"]])
                    assert "\n".join(docs[e["file"]][e["start"] - 1 : e["end"]]).strip() == e["quote"].strip()
                    verified += 1
        result[cohort] = {"questions": len(cases), "documents": len(paths), "verifiedQuotedSourceRanges": verified}
    return result


def demonstration_cases():
    checks = {}
    for cohort, q, arms in [
        ("reserve", "Z06", ["plain", "nearby", "context", "governing_context"]),
        ("confirm", "H08", ["plain", "context"]),
    ]:
        rows = [r for r in read(file_for(cohort))["trials"] if r["id"] == q and r["model"] == "gpt-6-luna"]
        checked = {}
        for arm in arms:
            chosen = sorted((r for r in rows if r["arm"] == arm), key=lambda r: r["repeat"])
            assert [r["repeat"] for r in chosen] == [1, 2]
            sources = chosen[0]["actions"][0]["sources"]
            original = []
            for s in sources:
                path = ROOT / "demo/source_context/libraries" / cohort / "corpus" / s["document"]
                assert sha(path) == s["sourceSHA256"]
                match = re.fullmatch(r"(.+):L(\d+)-L(\d+)", s["citation"])
                assert match and match[1] == s["document"]
                original.extend(path.read_text().splitlines()[int(match[2]) - 1 : int(match[3])])
            contains_columns = any("Mark date" in ln and "Segment start" in ln for ln in original)
            if q == "Z06" and arm != "nearby":
                assert contains_columns == (arm in ["context", "governing_context"])
            checked[arm] = {
                "passes": sum(r["pass"] for r in chosen),
                "callsPerRepeat": [len(r["actions"]) for r in chosen],
            }
            if q == "Z06":
                checked[arm]["receivedOriginalLedgerColumnNamesOnOpening"] = contains_columns
            if q == "H08" and arm == "plain":
                assert all("Marrow Reed" in r["answer"] and "Meter Rack 7" in r["answer"] for r in chosen)
        checks[q] = checked
    assert [z["passes"] for z in checks["Z06"].values()] == [0, 0, 2, 1]
    assert [(z["passes"], z["callsPerRepeat"]) for z in checks["H08"].values()] == [(2, [2, 2]), (0, [1, 1])]
    return checks


def viewer_checks(datasets, physical=False):
    from audit_final_source_studies import native_viewer_actions, offline_packaging, viewer_provenance

    html = ROOT / "output/source-context-demo.html"
    packed = json.loads(
        re.search(r'<script type="application/json" id="study-data">(.*?)</script>', html.read_text(), re.S)[1]
    )
    summary = read(RECORDS / "local-source-context-comparison-20261203.json")["studies"]
    lookup = {
        "main": "main",
        "confirm": "confirm",
        "reserve": "reserve",
        "mixed": "mixed",
        "depth": "native-depth",
        "guided": "native-guided-depth",
    }
    result = {}
    other_trials = {}
    office_ranges = Counter()
    for p in packed["panels"]:
        record = RECORDS / p["record"]
        assert sha(record) == p["sha"], p["key"]
        assert p["scores"] == summary[p["key"]]["scores"]
        if p["key"] not in lookup:
            recorded = read(record)["trials"]

            def key_for(r):
                return r["model"], r.get("arm", r.get("method", r.get("config"))), r["id"], r.get("repeat", 1)

            altfile = record.with_name(record.name.replace("-20261203.json", "-contiguous-20261203.json"))
            adjustments = {}
            if altfile.exists():
                alt = read(altfile)
                assert alt["primarySHA256"] == sha(record)
                adjustments = {key_for(r): r for r in alt["trials"]}
            native = {key_for(r): r for r in recorded}
            assert len(native) == len(p["trials"])
            groups = defaultdict(list)
            for displayed in p["trials"]:
                key = key_for(displayed)
                original = native[key]
                adjustment = adjustments.get(key, {})
                actual = adjustment.get("pass", original["pass"])
                assert displayed["answer"] == original["answer"] and displayed["usage"] == original["usage"], key
                assert displayed["pass"] == actual, key
                grade = adjustment.get("review", {}).get("grade") or original.get("grade", original)
                grade = grade.get("grade", grade)
                assert displayed["factPass"] == factual(grade), key
                if p["key"] in {
                    "earlier-census",
                    "period-answers",
                    "editions",
                    "edition-agents",
                    "indexed-live",
                    "cell-receipts",
                    "cell-citation-choice",
                }:
                    office_ranges[p["key"]] += native_viewer_actions(displayed, original)
                groups[key[:2]].append((actual, factual(grade)))
            for (model, arm), trials in groups.items():
                stats = p["scores"][model][arm]
                assert (stats["n"], stats["pass"], stats["facts"]) == (
                    len(trials),
                    sum(v[0] for v in trials),
                    sum(v[1] for v in trials),
                )
            other_trials[p["key"]] = len(recorded)
            continue
        cohort = lookup[p["key"]]
        raw = read(record)
        indexed = {(r["model"], r.get("arm", r.get("config")), r["id"], r.get("repeat", 1)): r for r in raw["trials"]}
        count = Counter()
        for t in p["trials"]:
            k = t["model"], t["method"], t["id"], t["repeat"]
            r, independently = indexed[k], datasets[cohort][k]
            assert t["answer"] == r["answer"] and t["usage"] == r["usage"]
            assert t["pass"] == bool(independently["continuous"]) and t["strict"] == bool(independently["strict"]), k
            assert bool(t["facts"]) and all(f["correct"] for f in t["facts"]) == bool(
                independently["continuousFacts"]
            ), k
            if "actions" in r:
                expected = [[s["citation"] for s in a["sources"]] for a in r["actions"]]
            else:
                expected = [a.get("originalCitations", []) for a in r["calls"]]
            assert [call["refs"] for call in t["actions"]] == expected, k
            count["trials"] += 1
            count["originalReturnedRanges"] += sum(map(len, expected))
        assert len(p["trials"]) == len(indexed) == len(datasets[cohort])
        for model, arms in p["scores"].items():
            for arm, published in arms.items():
                independent = sums(list(slice_arm(datasets[cohort], model, arm).values()))
                assert (published["pass"], published["strict"], published["facts"], published["n"]) == (
                    independent["continuous"],
                    independent["strict"],
                    independent["continuousFacts"],
                    independent["n"],
                )
        for original, doc in packed["libraries"][p["cohort"]].items():
            files = [
                f for f in (ROOT / "demo/source_context/libraries").glob("*/corpus/" + original) if sha(f) == doc["sha"]
            ]
            assert files and files[0].read_text().splitlines() == doc["lines"], original
        result[p["key"]] = dict(count)
    assert set(result) == set(lookup), "Publish all six synthetic/native viewer panels before final verification"
    return {
        "embeddedPanelsChecked": len(packed["panels"]),
        "viewerSHA256": sha(html),
        "additionalReturnedRangesChecked": dict(office_ranges),
        "allPanelProvenance": viewer_provenance(packed),
        "offlineArchive": offline_packaging(packed, physical),
        "independentlyCheckedProsePanels": result,
        "additionalViewerAnswersComparedToSourceScorecards": other_trials,
    }


def ceiling_check():
    ceiling = read(file_for("evidence-ceiling"))
    audit = read(file_for("evidence-ceiling-audit"))
    assert audit["ceilingScorecardSHA256"] == sha(file_for("evidence-ceiling"))
    for t in ceiling["trials"]:
        assert t["pass"] == (earned(t["grade"]) and not t["invalidCitations"])
    ids = set(audit["previouslyAlwaysMissedAfterContinuousCitationByModel"]["gpt-6-luna"])
    rows = [r for r in ceiling["trials"] if r["model"] == "gpt-6-luna" and r["id"] in ids]
    assert (
        len(ceiling["trials"]),
        len(ids),
        len(rows),
        sum(r["pass"] for r in rows),
        sum(factual(r["grade"]) for r in rows),
    ) == (60, 8, 16, 13, 14)
    return {
        "trials": 60,
        "persistentLunaMissQuestions": len(ids),
        "subsequentPasses": 13,
        "subsequentFactuallyCorrect": 14,
    }


def main():
    from audit_final_source_studies import completed_storage_soak, fixed_transfers, native_studies, period_answers

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-workbooks", type=Path, help="Verified original GSA ZIP workbook folder")
    parser.add_argument("--census-workbook", type=Path, help="Original 2025 Census state population change workbook")
    parser.add_argument(
        "--historical-cells",
        action="store_true",
        help="Read every cell and printed span in the four original historical GSA workbooks in the deliverable ZIP",
    )
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    datasets = {}
    studies = {}
    for study in RELEASES:
        rows, h = normalize(study)
        datasets[study] = rows
        studies[study] = {
            "hashes": h,
            "answerReceipts": len(rows),
            "byModel": {
                m: {arm: sums(list(slice_arm(rows, m, arm).values())) for arm in sorted({k[1] for k in rows})}
                for m in MODELS
            },
        }
    choices = [(k, "plain", k, "context") for k in ["main", "confirm", "reserve", "mixed"]]
    choices += [(k, "nearby", k, "context") for k in ["reserve", "mixed"]] + [
        (k, "context", k, "governing_context") for k in ["reserve", "mixed"]
    ]
    choices += [
        ("confirm", "context", "confirm-governing-development", "governing_context"),
        ("confirm-governing-development", "governing_context", "confirm-masthead-development", "masthead_context"),
        ("mixed-masthead-development", "first_lines", "mixed-masthead-development", "masthead_context"),
        ("native-depth", "search", "native-depth", "adaptive"),
        ("native-guided-depth", "adaptive", "native-guided-depth", "guided"),
    ]
    pairs = {}
    for before, before_arm, after, after_arm in choices:
        key = f"{before}/{before_arm} to {after}/{after_arm}"
        pairs[key] = {
            m: {
                k: paired(slice_arm(datasets[before], m, before_arm), slice_arm(datasets[after], m, after_arm), k)
                for k in ["strict", "continuous", "strictFacts"]
            }
            for m in MODELS
        }
    result = {
        "studies": studies,
        "pairs": pairs,
        "bootstrap": (
            "Exact empirical question bootstrap, separately within each model and collection. Retain all repeats "
            "per sampled question. Intervals measure sensitivity to the chosen question mix."
        ),
        "projectionBenchmark": benchmark_checks(),
        "additionalPublicHeadlines": public_headlines(),
        "additionalPublicSourceChecks": recent_source_checks(),
        "sourceAnnotations": source_annotations(),
        "demonstrationCases": demonstration_cases(),
        "originalEvidenceCeiling": ceiling_check(),
        "fixedTransfersFromIndividualAnswers": fixed_transfers(),
        "nativeStudiesFromIndividualAnswers": native_studies(),
        "calendarSourceAndAnswerStudy": period_answers(),
        "completedStorageSoak": completed_storage_soak(),
        "viewer": viewer_checks(datasets, a.historical_cells),
        "documents": links(),
    }
    if a.original_workbooks:
        result["originalGSAWorkbooks"] = workbooks(a.original_workbooks)
    if a.census_workbook:
        result["originalCensusWorkbook"] = census_workbook(a.census_workbook)
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(sum(len(r) for r in datasets.values()), "answer attempts checked;", len(pairs), "paired comparisons per tier")


if __name__ == "__main__":
    main()
