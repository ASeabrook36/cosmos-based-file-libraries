"""Verify the frozen fixture's named references and recorded agent trajectories over local MCP stdio."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from fli_demo.section_mcp import PROTOCOL

ROOT = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).resolve().parent / "fixture/corpus"
RECORD = ROOT / "records/local-reference-follow-trials-20261204.json"
SEALED_MODULE = "demo.reference_follow.server"
COMPAT_MODULE = "demo.reference_follow"
OUTPUT = ROOT / "records/local-reference-follow-mcp-20261204.json"

# Manually transcribed from original procedures, independent of the reader and evaluation labels.
# Each row is the origin file and line followed by the printed destination file and entry.
REFERENCES = (
    ("canal-survey-table", 8, "instrument-bench", "K2"),
    ("canal-survey-table", 13, "instrument-bench", "G8"),
    ("canal-survey-table", 14, "field-service", "P3"),
    ("canal-survey-table", 19, "instrument-bench", "R9"),
    ("listening-post-service", 8, "field-service", "G8"),
    ("listening-post-service", 14, "loan-counter", "K2"),
    ("listening-post-service", 20, "instrument-bench", "P3"),
    ("listening-post-service", 21, "loan-counter", "G8"),
    ("pattern-trunk-visits", 8, "cloth-bench", "G8"),
    ("portrait-screen-loans", 9, "cloth-bench", "P3"),
    ("portrait-screen-loans", 14, "field-service", "K2"),
    ("portrait-screen-loans", 20, "cloth-bench", "K2"),
    ("portrait-screen-loans", 21, "custody-desk", "P3"),
    ("quayside-intake", 9, "casework", "P3"),
    ("quayside-intake", 15, "custody-desk", "G8"),
)

# A secondary score specified from the fresh questions and originals before inspecting model runs.
# Each question needs these routing sentences in addition to every frozen required fact.
# F11 asks for the edition in effect on January 9. F14's withdrawal and referral are already
# in the frozen gold. The two direct questions have no directory link.
CONNECTING_LINES = {
    "F01": [("quayside-intake.md", 9)],
    "F02": [("quayside-intake.md", 15)],
    "F03": [("portrait-screen-loans.md", 9)],
    "F04": [("portrait-screen-loans.md", 14)],
    "F05": [("listening-post-service.md", 8)],
    "F06": [("listening-post-service.md", 14)],
    "F07": [("pattern-trunk-visits.md", 8)],
    "F08": [("canal-survey-table.md", 8)],
    "F09": [("portrait-screen-loans.md", 20), ("portrait-screen-loans.md", 21)],
    "F10": [("listening-post-service.md", 20), ("listening-post-service.md", 21)],
    "F11": [("canal-survey-table.md", 14)],
    "F12": [],
    "F13": [],
    "F14": [("canal-survey-table.md", 19)],
}


def documents():
    return {p.name: p.read_text().splitlines() for p in sorted(CORPUS.glob("*.md"))}


def original_targets(sources):
    titles = {}
    entries = {}
    for filename, lines in sources.items():
        if not lines[0].endswith((" Directory", " Register")):
            continue
        titles[filename] = lines[0].removeprefix("# ")
        markers = [(i, line.removeprefix("## ")) for i, line in enumerate(lines, 1) if line.startswith("## ")]
        for index, (start, code) in enumerate(markers):
            end = markers[index + 1][0] - 1 if index + 1 < len(markers) else len(lines)
            while not lines[end - 1].strip():
                end -= 1
            assert (filename, code) not in entries
            entries[filename, code] = [start, end]
    found = {
        (filename, i)
        for filename, lines in sources.items()
        if filename not in titles
        for i, line in enumerate(lines, 1)
        if any(title in line for title in titles.values())
    }
    assert found == {(source + ".md", i) for source, i, _, _ in REFERENCES}
    refs = []
    for origin_stem, line, target_stem, code in REFERENCES:
        origin, target = origin_stem + ".md", target_stem + ".md"
        source = sources[origin][line - 1]
        assert code in source and titles[target] in source
        span = entries.get((target, code))
        assert bool(span) == ((target, code) != ("instrument-bench.md", "R9"))
        refs.append(
            {
                "origin": origin,
                "line": line,
                "sourceText": source,
                "directory": titles[target],
                "code": code,
                "target": target,
                "entryLines": span,
            }
        )
    return refs, titles, entries


def session(module, arm, calls):
    """Use a fresh real server process for every session, with lifecycle and tool discovery."""

    def request(i, method, params):
        return {"jsonrpc": "2.0", "id": i, "method": method, "params": params}

    messages = [
        request(
            1,
            "initialize",
            {"clientInfo": {"name": "wire-replay", "version": "1"}, "protocolVersion": PROTOCOL, "capabilities": {}},
        ),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request(2, "tools/list", {}),
    ]
    for idx, (name, args) in enumerate(calls, 3):
        messages.append(request(idx, "tools/call", {"name": name, "arguments": args}))
    proc = subprocess.run(
        [sys.executable, "-m", module, str(CORPUS), "--arm", arm],
        input="".join(json.dumps(x, ensure_ascii=False) + "\n" for x in messages),
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
        timeout=30,
    )
    results = list(map(json.loads, proc.stdout.splitlines()))
    assert len(results) == len(calls) + 2 and "tools" in results[0]["result"]["capabilities"]
    assert results[0]["result"]["protocolVersion"] == PROTOCOL
    tools = results[1]["result"]["tools"]
    packets = []
    for idx, result in enumerate(results[2:], 3):
        assert result["id"] == idx
        payload = result["result"]
        assert len(payload["content"]) == 1 and payload["content"][0]["type"] == "text"
        assert "structuredContent" not in payload
        packet = {"view": payload["content"][0]["text"], **payload["_meta"]}
        if payload["isError"]:
            packet["error"] = True
        packets.append(packet)
    return tools, packets


def exact_entry(sources, reference, packet):
    target = reference["target"]
    start, end = reference["entryLines"]
    permitted = set(range(start, end + 1)) | {1}
    seen = set()
    sha = hashlib.sha256((CORPUS / target).read_bytes()).hexdigest()
    for span in packet["evidence"]:
        assert span["document"] == target and span["source_sha256"] == sha
        lo, hi = span["start_line"], span["end_line"]
        assert 1 <= lo <= hi <= len(sources[target])
        assert f"{target}:L{lo}-L{hi}\n" + "\n".join(sources[target][lo - 1 : hi]) in packet["view"]
        seen.update(i for i in range(lo, hi + 1) if sources[target][i - 1].strip())
    assert seen == {i for i in permitted if sources[target][i - 1].strip()}
    assert not packet.get("error") and not packet["hits"]


def audit_directory(module, sources, refs, titles, entries):
    _, [outline] = session(module, "follow", [("outline", {})])
    docs = {name: ident for ident, name in re.findall(r"^document (\S+) \| (\S+\.md) \|", outline["view"], re.M)}
    assert docs.keys() == sources.keys()
    results = []
    for ref in refs:
        origin = ref["origin"]
        cite = f"{origin}:L{ref['line']}"
        other = next(doc for doc in sorted(titles) if doc != ref["target"] and (doc, ref["code"]) in entries)
        args = {"id": cite}
        calls = [
            ("follow_reference", args),
            ("read", {"id": docs[origin], "start_line": ref["line"]}),
            ("follow_reference", args),
            ("follow_reference", {**args, "code": ref["code"], "directory": titles[other]}),
        ]
        if not ref["entryLines"]:
            calls.append(("read", {"id": docs[ref["target"]], "start_line": 4}))
        _, packets = session(module, "follow", calls)
        unseen, opened, follow, wrong = packets[:4]
        assert unseen.get("error") and not unseen["evidence"]
        assert ref["sourceText"] in opened["view"]
        assert not wrong["evidence"] and not wrong["hits"]
        if ref["entryLines"]:
            exact_entry(sources, ref, follow)
        else:
            assert not follow.get("error") and not follow["evidence"] and not follow["hits"]
            assert ref["code"] in follow["view"] and ref["directory"] in follow["view"]
            # An unresolved follow cannot establish withdrawal. The directory's own front matter can.
            assert all(line in packets[4]["view"] for line in sources[ref["target"]][3:5])
        results.append(
            {
                **ref,
                "wrongDirectoryChecked": titles[other],
                "unseenSourceRejected": True,
                "wireEvidence": follow["evidence"],
                "wireView": follow["view"],
            }
        )
    collisions = defaultdict(list)
    for doc, code in entries:
        collisions[code].append(titles[doc])
    return {
        "references": results,
        "directoryEntries": len(entries),
        "directoriesContainingEachEntry": dict(sorted(collisions.items())),
        "resolved": sum(bool(r["entryLines"]) for r in refs),
        "withdrawn": 1,
    }


def candidate_references(args, previous, sources, refs):
    identifier = args.get("id", "")
    by_id = {}
    for observation in previous:
        packet = observation["packet"]
        by_id.update({h["passage_id"]: h for h in packet["hits"]})
        if observation["name"] == "read" and packet["evidence"]:
            opened = observation["arguments"]["id"]
            if opened.startswith("P"):
                by_id.setdefault(opened, packet["evidence"][0])
    if identifier in by_id:
        hit = by_id[identifier]
        doc, lo, hi = hit["document"], hit["start_line"], hit["end_line"]
    elif match := re.fullmatch(r"(.+\.md):L(\d+)(?:[-–]L?(\d+))?", identifier):
        doc, lo, hi = match[1], int(match[2]), int(match[3] or match[2])
    else:
        return []
    allowed = {
        line
        for obs in previous
        for span in obs["packet"]["evidence"]
        if span["document"] == doc
        for line in range(span["start_line"], span["end_line"] + 1)
    }
    if doc not in sources or not 1 <= lo <= hi <= len(sources[doc]) or not set(range(lo, hi + 1)) <= allowed:
        return []
    return [
        r
        for r in refs
        if r["origin"] == doc
        and lo <= r["line"] <= hi
        and ("code" not in args or args["code"].strip().casefold() == r["code"].casefold())
        and ("directory" not in args or norm(args["directory"]) == norm(r["directory"]))
    ]


def norm(value):
    return " ".join(value.casefold().split()).removeprefix("the ")


def frozen_paths(sources):
    raw = json.loads((CORPUS.parent / "evaluation/gold.json").read_bytes())
    lookup = {}
    for question in raw:
        claim_paths = []
        for claim in question["claims"]:
            options = []
            for option in claim["alternatives"]:
                required = set()
                for span in option:
                    doc, lo, hi = span["document"], span["start_line"], span["end_line"]
                    assert span["quote"] == "\n".join(sources[doc][lo - 1 : hi])
                    required.update((doc, n) for n in range(lo, hi + 1))
                options.append(required)
            claim_paths.append(options)
        lookup[question["id"]] = claim_paths
    assert lookup.keys() == CONNECTING_LINES.keys()
    return lookup


def follow_chain(t, required, targets, sources, entries):
    routing = set(CONNECTING_LINES[t["id"]])
    wanted = {targets[line] for line in routing}
    misdirected = set()
    seen = set()
    first = None
    for step, obs in enumerate(t["observations"]):
        for span in obs["packet"]["evidence"]:
            doc, lo, hi = span["document"], span["start_line"], span["end_line"]
            seen.update((doc, n) for n in range(lo, hi + 1))
            for (target, code), (head, last) in entries.items():
                if target != doc or (target, code) in wanted or not any(c == code for _, c in wanted):
                    continue
                # Use actual entry body lines, avoiding mere title mentions or blank separators.
                body = range(max(head + 1, lo), min(hi, last) + 1)
                if any(sources[doc][n - 1].strip() for n in body):
                    misdirected.add((target, code))
        if first is None and routing <= seen and all(any(option <= seen for option in paths) for paths in required):
            u = obs["usageToIssue"]
            first = {
                "step": step,
                "elapsedMs": obs["elapsedMs"],
                "providerTokensToIssue": u.get("input_tokens", 0) + u.get("output_tokens", 0),
            }
    return {
        "id": t["id"],
        "arm": t["arm"],
        "repeat": t["repeat"],
        "firstComplete": first,
        "missingConnectingLines": sorted([list(x) for x in routing - seen]),
        "otherDirectoriesSameCodesSeen": sorted([list(x) for x in misdirected]),
    }


def chain_summary(rows):
    data = defaultdict(dict)
    arms = {}
    for r in rows:
        data[r["id"], r["repeat"]][r["arm"]] = r["firstComplete"]
    for arm in ("current", "follow"):
        cohort = [r for r in rows if r["arm"] == arm]
        found = [r["firstComplete"] for r in cohort if r["firstComplete"] is not None]
        arms[arm] = {
            "runs": len(cohort),
            "complete": len(found),
            "atOpening": sum(c["step"] == 0 for c in found),
            "sawSameCodeOtherDirectory": sum(bool(r["otherDirectoriesSameCodesSeen"]) for r in cohort),
        }
    qualifying = []
    for pair in data.values():
        if "current" not in pair or "follow" not in pair:
            continue
        a, b = pair["current"], pair["follow"]
        if a and b and a["step"] > 0:
            assert b["step"] > 0
            qualifying.append((a, b))
    matched = {}
    for metric in ("step", "elapsedMs", "providerTokensToIssue"):
        a = [x[metric] for x, _ in qualifying]
        b = [x[metric] for _, x in qualifying]
        deltas = [y - x for x, y in zip(a, b, strict=True)]
        matched[metric] = {
            "pairs": len(qualifying),
            "currentTotal": sum(a),
            "followTotal": sum(b),
            "currentMedian": median(a) if a else None,
            "followMedian": median(b) if b else None,
            "medianPairedChange": median(deltas) if deltas else None,
            "lower": sum(d < 0 for d in deltas),
            "equal": deltas.count(0),
            "higher": sum(d > 0 for d in deltas),
        }
    return {
        "connectingLines": {q: [list(x) for x in ls] for q, ls in CONNECTING_LINES.items()},
        "arms": arms,
        "bothCompleteAfterOpening": matched,
        "runs": rows,
    }


def trajectory_check(module, record, sources, refs, entries):
    gold = frozen_paths(sources)
    target_by_origin = {(r["origin"], r["line"]): (r["target"], r["code"]) for r in refs}
    chains = []
    counts = Counter()
    uses = []
    for t in record["trials"]:
        calls = [(o["name"], o["arguments"]) for o in t["observations"]]
        advertised, packets = session(module, t["arm"], calls)
        for spec in advertised:
            assert spec.pop("annotations") == {"readOnlyHint": True, "openWorldHint": False}
        assert advertised == record["freeze"]["tools"][t["arm"]]
        for i, (observation, packet) in enumerate(zip(t["observations"], packets, strict=True)):
            assert packet == observation["packet"], (t["id"], t["repeat"], t["arm"], i)
            counts[t["arm"] + "Packets"] += 1
            if observation["name"] != "follow_reference":
                continue
            candidates = candidate_references(observation["arguments"], t["observations"][:i], sources, refs)
            targets = {(r["target"], r["code"]) for r in candidates}
            if packet["evidence"]:
                assert len(targets) == 1 and candidates[0]["entryLines"]
                exact_entry(sources, candidates[0], packet)
                disposition = "exact named entry"
            elif packet.get("error"):
                disposition = "request error"
            elif len(targets) > 1:
                disposition = "ambiguous source"
            elif candidates and not candidates[0]["entryLines"]:
                disposition = "withdrawn entry"
            elif not candidates:
                disposition = "no matching reference"
            else:
                raise AssertionError(("Unresolved unique documented reference", t["id"], candidates))
            uses.append(
                {
                    "id": t["id"],
                    "repeat": t["repeat"],
                    "step": i,
                    "args": observation["arguments"],
                    "targets": sorted([list(x) for x in targets]),
                    "disposition": disposition,
                }
            )
        counts[t["arm"] + "Sessions"] += 1
        chains.append(follow_chain(t, gold[t["id"]], target_by_origin, sources, entries))
    return {
        "trialRecordSHA256": hashlib.sha256(RECORD.read_bytes()).hexdigest(),
        "wireReplays": dict(counts),
        "completeSourceChains": chain_summary(chains),
        "referenceCalls": uses,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", choices=(SEALED_MODULE, COMPAT_MODULE), default=SEALED_MODULE)
    parser.add_argument("--census-only", action="store_true")
    parser.add_argument("--write", action="store_true")
    opts = parser.parse_args()
    sources = documents()
    refs, titles, entries = original_targets(sources)
    out = OUTPUT if opts.module == SEALED_MODULE else OUTPUT.with_name(OUTPUT.name.replace("-mcp-", "-compatible-mcp-"))
    result = {"module": opts.module, "fixture": audit_directory(opts.module, sources, refs, titles, entries)}
    if not opts.census_only:
        result["trajectories"] = trajectory_check(opts.module, json.loads(RECORD.read_bytes()), sources, refs, entries)
        if opts.write:
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        else:
            assert json.loads(out.read_bytes()) == result
        print(result["trajectories"]["wireReplays"])
        print(Counter(r["disposition"] for r in result["trajectories"]["referenceCalls"]))
    print("Named references:", len(refs), "; exact entries:", result["fixture"]["resolved"], "; withdrawn:", 1)


if __name__ == "__main__":
    main()
