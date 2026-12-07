"""Independently check each automatic attachment against the author's source map and replay the MCP wire."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict, deque
from contextlib import closing

import tiktoken

from demo.inline_reference.evaluate import ARMS, FIXTURE, ROOT, TRIAL, delta
from demo.reference_follow.compat import Library as OrdinaryLibrary
from demo.structure_visibility.score_trial import canonical, digest, load, total_tokens
from fli_demo.section_mcp import PROTOCOL

OUTPUT = ROOT / "records/local-inline-reference-audit-20261204.json"
HEADER = re.compile(r"\nReferenced entry for (P\d+) \(([^\n]+?):L(\d+)-L(\d+)\) → ([^\n]+?) / ([^\n]+)\n")
ENC = tiktoken.get_encoding("cl100k_base")


def coordinates(span):
    return {(span["document"], n) for n in range(span["start_line"], span["end_line"] + 1)}


def excerpt(sources, span):
    doc, lo, hi = span["document"], span["start_line"], span["end_line"]
    return "".join(sources[doc][lo - 1 : hi])


def labelled(sources, span):
    return f"{span['document']}:L{span['start_line']}-L{span['end_line']}\n" + excerpt(sources, span)


class Originals:
    """Ground truth is the original Markdown and independent author ledger; never call the automatic resolver."""

    def __init__(self, fixture=FIXTURE):
        self.fixture = fixture
        self.sources = {
            p.name: p.read_text().splitlines(keepends=True) for p in sorted((fixture / "corpus").glob("*.md"))
        }
        # Verify every published digest and every reference title, code heading and literal origin.
        self.hashes = {doc: digest((fixture / "corpus" / doc).read_bytes()) for doc in self.sources}
        self.claims = {}
        for q in load(fixture / "evaluation/gold.json"):
            claims = {}
            for c in q["claims"]:
                alternatives = []
                for option in c["alternatives"]:
                    required = set()
                    for span in option:
                        assert span["quote"] and span["quote"] in excerpt(self.sources, span)
                        required.update(coordinates(span))
                    assert required
                    alternatives.append(required)
                assert alternatives
                claims[c["id"]] = alternatives
            self.claims[q["id"]] = claims
        ledger = load(fixture / "evaluation/routes.json")
        self.links = {r["id"]: r for r in ledger["links"]}
        self.questions = {q["id"]: q for q in ledger["questions"]}
        assert set(self.questions) == set(self.claims) and len(self.links) == len(ledger["links"])
        self.dirs = {
            lines[0].strip().removeprefix("# "): doc
            for doc, lines in self.sources.items()
            if lines[0].strip().endswith((" Directory", " Register"))
        }
        self.dirs_by_doc = {doc: title for title, doc in self.dirs.items()}
        self.entry_codes = defaultdict(set)
        for doc in self.dirs_by_doc:
            for line in self.sources[doc]:
                if line.startswith("## "):
                    self.entry_codes[line.strip().removeprefix("## ")].add(doc)
        for link in self.links.values():
            s, target = link["source"], link["target"]
            assert excerpt(self.sources, s).rstrip("\n") == s["quote"] and link["code"] in s["quote"]
            if link["directory"]:
                assert link["directory"] in s["quote"]
            if target is None:
                if link["status"] == "withdrawn":
                    assert self.dirs[link["directory"]] not in self.entry_codes[link["code"]]
                else:
                    assert link["status"] == "ambiguous" and len(self.entry_codes[link["code"]]) > 1
                continue
            doc, lo, hi = target["document"], target["start_line"], target["end_line"]
            lines = self.sources[doc]
            assert link["status"] == "resolved" and self.dirs[link["directory"]] == doc
            assert lines[lo - 1].strip() == "## " + link["code"] and hi >= lo
            assert all(not line.startswith("#") for line in lines[lo:hi]) and lines[hi - 1].strip()
            after = next((line for line in lines[hi:] if line.strip()), "")
            assert not after or after.startswith("#")
        docs_with_mentions = {
            (doc, n)
            for doc, lines in self.sources.items()
            if doc not in self.dirs_by_doc
            for n, line in enumerate(lines, 1)
            if re.search(r"\b[A-Z][0-9]+\b", line)
        }
        assert docs_with_mentions == set().union(*(coordinates(r["source"]) for r in self.links.values()))

    def references_in(self, hit):
        hit_lines = coordinates(hit)
        return [ref for ref in self.links.values() if coordinates(ref["source"]) <= hit_lines]

    def packet_lines(self, packet):
        for span in packet["evidence"]:
            assert labelled(self.sources, span) in packet["view"]
        seen = set()
        for s in packet["evidence"]:
            doc = s["document"]
            assert s["source_sha256"] == self.hashes[doc] and 1 <= s["start_line"] <= s["end_line"] <= len(
                self.sources[doc]
            )
            seen.update(coordinates(s))
        return seen

    def body(self, target):
        return {
            (doc, n) for doc, n in coordinates(target) if n > target["start_line"] and self.sources[doc][n - 1].strip()
        }

    def complete(self, qid, lines):
        return {
            cid for cid, alternatives in self.claims[qid].items() if any(option <= lines for option in alternatives)
        }


def wire(fixture, arm, calls, module="demo.inline_reference"):
    def req(rid, method, params):
        return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}

    messages = [
        req(
            1,
            "initialize",
            {"clientInfo": {"name": "fli-audit", "version": "1"}, "protocolVersion": PROTOCOL, "capabilities": {}},
        ),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        req(2, "tools/list", {}),
    ]
    messages.extend(req(i, "tools/call", {"name": name, "arguments": args}) for i, (name, args) in enumerate(calls, 3))
    result = subprocess.run(
        [sys.executable, "-m", module, str(fixture / "corpus"), "--arm", arm],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        check=True,
        timeout=35,
        cwd=ROOT,
    )
    replies = [json.loads(s) for s in result.stdout.splitlines()]
    assert [r["id"] for r in replies] == list(range(1, len(calls) + 3))
    assert replies[0]["result"]["protocolVersion"] == PROTOCOL and "tools" in replies[0]["result"]["capabilities"]
    schemas = replies[1]["result"]["tools"]
    for tool in schemas:
        assert tool.pop("annotations") == {"readOnlyHint": True, "openWorldHint": False}
    packets = []
    for reply in replies[2:]:
        r = reply["result"]
        assert "structuredContent" not in r and len(r["content"]) == 1 and r["content"][0]["type"] == "text"
        packet = {"view": r["content"][0]["text"], **r["_meta"]}
        if r["isError"]:
            packet["error"] = True
        packets.append(packet)
    return schemas, packets


def attachments(sources, raw, shown):
    """Split the wire text at source-attribution headers, using actual original text to verify every byte."""
    assert raw["hits"] == shown["hits"] and raw["evidence"] == shown["evidence"][: len(raw["evidence"])]
    remaining = deque(shown["evidence"][len(raw["evidence"]) :])
    by_hit = {}
    original = []
    previous = 0
    for h in HEADER.finditer(shown["view"]):
        assert h.start() >= previous
        original.append(shown["view"][previous : h.start()])
        pid, doc, lo, hi, title, code = h.groups()
        assert pid not in by_hit
        # A correct target rendered beside a different hit would still be misleading.
        snippet = {"document": doc, "start_line": int(lo), "end_line": int(hi)}
        assert shown["view"][: h.start()].endswith(labelled(sources, snippet))
        pos = h.end()
        spans = []
        while remaining:
            text = ("\n" if spans else "") + labelled(sources, remaining[0])
            if not shown["view"].startswith(text, pos):
                break
            pos += len(text)
            spans.append(remaining.popleft())
        assert spans, (doc, lo, hi)
        by_hit[pid] = {
            "origin": (doc, int(lo), int(hi)),
            "title": title,
            "code": code,
            "spans": spans,
            "displayTokens": len(ENC.encode_ordinary(shown["view"][h.start() : pos])),
        }
        previous = pos
    original.append(shown["view"][previous:])
    assert not remaining and "".join(original) == raw["view"]
    return by_hit


def check_search(ledger, raw, shown, seen_before, applicable, qid=None):
    attached = attachments(ledger.sources, raw, shown)
    base_lines = ledger.packet_lines(raw)
    seen = seen_before | base_lines
    evidence = ledger.packet_lines(shown)
    used_tokens = 0
    visits = []
    for hit in raw["hits"]:
        pid = hit["passage_id"]
        refs = ledger.references_in(hit)
        link_ids = [r["id"] for r in refs]
        row = {"hit": pid, "origin": hit["document"], "links": link_ids}
        block = attached.pop(pid, None)
        if not refs:
            assert not block
            row["result"] = "no reference"
        elif len(refs) > 1:
            assert not block
            row["result"] = "multiple references"
        elif refs[0]["target"] is None:
            assert not block
            row["result"] = refs[0]["status"]
        else:
            ref = refs[0]
            target = ref["target"]
            permitted = coordinates(target) | {(target["document"], 1)}
            expected = {(doc, n) for doc, n in permitted if ledger.sources[doc][n - 1].strip()}
            size = len(ENC.encode_ordinary(ledger.sources[target["document"]][0])) + len(
                ENC.encode_ordinary(excerpt(ledger.sources, target))
            )
            if block:
                assert block["origin"] == (hit["document"], hit["start_line"], hit["end_line"])
                assert (block["title"], block["code"]) == (ref["directory"], ref["code"])
                added = set().union(*(coordinates(s) for s in block["spans"]))
                nonblank = {(doc, n) for doc, n in added if ledger.sources[doc][n - 1].strip()}
                # An entry section can end in a blank separator before the next entry.
                blank_tail = set()
                for n, line in enumerate(
                    ledger.sources[target["document"]][target["end_line"] :], target["end_line"] + 1
                ):
                    if line.strip():
                        break
                    blank_tail.add((target["document"], n))
                assert not (added & seen) and added <= (permitted | blank_tail)
                assert nonblank == expected - seen and ledger.body(target) - seen
                assert size <= 140
                added_tokens = sum(len(ENC.encode_ordinary(excerpt(ledger.sources, s))) for s in block["spans"])
                used_tokens += added_tokens
                assert used_tokens <= 240
                new_gold = sorted(ledger.complete(qid, seen | added) - ledger.complete(qid, seen)) if qid else []
                row.update(
                    result="attached",
                    relevant=bool(set(link_ids) & applicable),
                    sourceTokens=added_tokens,
                    displayTokens=block["displayTokens"],
                    newClaims=new_gold,
                    attachedLines=sorted([list(p) for p in nonblank]),
                )
                seen |= added
            elif size > 140:
                row["result"] = "over entry limit"
            elif not ledger.body(target) - seen:
                row["result"] = "already visible"
                body = ledger.body(target)
                row["duplicateSource"] = (
                    "earlier response"
                    if body <= seen_before
                    else "ranked hits"
                    if body <= base_lines
                    else "earlier response and ranked hits"
                    if body <= seen_before | base_lines
                    else "previous attachment in search"
                )
            elif used_tokens + size > 240:
                row["result"] = "insufficient remaining budget or conservative skip"
            else:
                row["result"] = "other conservative skip"
        visits.append(row)
    assert not attached and seen == seen_before | evidence
    return visits


def census(ledger, ordinary):
    docs = {node.doc.name: node.id for node in ordinary.nodes.values() if node.kind == "document"}
    results = []
    unique = {}
    for r in ledger.links.values():
        s = r["source"]
        unique[s["document"], s["start_line"]] = s
    for (doc, n), s in unique.items():
        args = {"query": s["quote"][:250], "scope": docs[doc]}
        calls = [("search", args), ("search", args)]
        _, [first, again] = wire(ledger.fixture, "inline", calls)
        base = ordinary.session("follow").call("search", args)
        ref_hit = next(h["passage_id"] for h in base["hits"] if (doc, n) in coordinates(h))
        visits = check_search(ledger, base, first, set(), set())
        dupe = check_search(ledger, base, again, ledger.packet_lines(first), set())
        assert not any(v["result"] == "attached" for v in dupe)
        visit = next(v for v in visits if v["hit"] == ref_hit)
        results.append({"source": f"{doc}:L{n}", "links": visit["links"], "result": visit["result"]})
    return results


def audit(record, ledger, ordinary):
    runs = []
    wire_counts = Counter()
    classes = Counter()
    for t in record["trials"]:
        arm, qid = t["arm"], t["id"]
        q = ledger.questions[qid]
        applicable = set(q["links"])
        routing = set().union(*(coordinates(ledger.links[link_id]["source"]) for link_id in applicable))
        calls = [(o["name"], o["arguments"]) for o in t["observations"]]
        advertised, packets = wire(ledger.fixture, arm, calls)
        assert advertised == record["freeze"]["tools"][arm]
        if arm == "follow":
            previous, previous_packets = wire(ledger.fixture, "follow", calls, "demo.reference_follow")
            assert previous == advertised and previous_packets == packets
        seen = set()
        first = None
        searches = []
        for i, (packet, obs) in enumerate(zip(packets, t["observations"], strict=True)):
            assert packet == obs["packet"], (qid, arm, t["repeat"], i)
            wire_counts[arm + "Packets"] += 1
            if obs["name"] == "search" and not packet.get("error"):
                raw = ordinary.session("follow").call("search", obs["arguments"])
                if arm == "inline":
                    rows = check_search(ledger, raw, packet, seen, applicable, qid)
                    searches.append(
                        {
                            "step": i,
                            "displayTokenDifference": len(ENC.encode_ordinary(packet["view"]))
                            - len(ENC.encode_ordinary(raw["view"])),
                            "hits": rows,
                        }
                    )
                    classes.update(r["result"] for r in rows)
                else:
                    assert raw == packet
            seen.update(ledger.packet_lines(packet))
            if first is None and routing <= seen and len(ledger.complete(qid, seen)) == len(ledger.claims[qid]):
                first = {
                    "step": i,
                    "elapsedMs": obs["elapsedMs"],
                    "providerTokensToIssue": total_tokens(obs["usageToIssue"]),
                }
        runs.append({"id": qid, "repeat": t["repeat"], "arm": arm, "firstCompleteChain": first, "searches": searches})
        wire_counts[arm + "Sessions"] += 1
    groups = defaultdict(dict)
    for r in runs:
        groups[r["id"], r["repeat"]][r["arm"]] = r
    both = [
        (g["follow"]["firstCompleteChain"], g["inline"]["firstCompleteChain"])
        for g in groups.values()
        if set(g) == set(ARMS) and all(v["firstCompleteChain"] is not None for v in g.values())
    ]
    matched = [(a, b) for a, b in both if a["step"] > 0]
    sums = {}
    for arm in ARMS:
        arm_runs = [r for r in runs if r["arm"] == arm]
        complete = [r["firstCompleteChain"] for r in arm_runs if r["firstCompleteChain"] is not None]
        sums[arm] = {
            "runs": len(arm_runs),
            "complete": len(complete),
            "atOpening": sum(f["step"] == 0 for f in complete),
        }
    attached = [
        (r["id"], s["step"], h) for r in runs for s in r["searches"] for h in s["hits"] if h["result"] == "attached"
    ]
    return {
        "trialRecordSHA256": digest(canonical(record)),
        "wire": {**wire_counts, "oldFollowPackets": wire_counts["followPackets"]},
        "hitOutcomes": dict(classes),
        "attachments": {
            "all": len(attached),
            "atOpening": sum(step == 0 for _, step, _ in attached),
            "applicable": sum(h["relevant"] for _, _, h in attached),
            "incidental": sum(not h["relevant"] for _, _, h in attached),
            "contributedClaim": sum(bool(h["newClaims"]) for _, _, h in attached),
            "newClaimDeliveries": sum(len(h["newClaims"]) for _, _, h in attached),
        },
        "sourceTokensByRelevance": {
            "applicable": sum(h["sourceTokens"] for _, _, h in attached if h["relevant"]),
            "incidental": sum(h["sourceTokens"] for _, _, h in attached if not h["relevant"]),
        },
        "displayTokensAddedAcrossAllInlineSearches": sum(
            s["displayTokenDifference"] for r in runs for s in r["searches"]
        ),
        "sourceChains": sums,
        "whenBothCompleteAndOrdinaryOpeningInsufficient": {
            field: delta(matched, lambda r, f=field: r[f]) for field in ("step", "elapsedMs", "providerTokensToIssue")
        },
        "runs": runs,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--census-only", action="store_true")
    cli.add_argument("--write", action="store_true")
    cli.add_argument("--transfer", action="store_true")
    opts = cli.parse_args()
    fixture = FIXTURE.parent / "transfer" if opts.transfer else FIXTURE
    trial = TRIAL.with_name(TRIAL.name.replace("-trials-", "-transfer-trials-")) if opts.transfer else TRIAL
    output = OUTPUT.with_name(OUTPUT.name.replace("-audit-", "-transfer-audit-")) if opts.transfer else OUTPUT
    ledger = Originals(fixture)
    with closing(OrdinaryLibrary(fixture / "corpus")) as ordinary:
        result = {
            "routesSHA256": hashlib.sha256((fixture / "evaluation/routes.json").read_bytes()).hexdigest(),
            "census": census(ledger, ordinary),
        }
        print(Counter(r["result"] for r in result["census"]))
        if opts.census_only:
            return
        result["trajectories"] = audit(load(trial), ledger, ordinary)
    if opts.write:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    else:
        assert load(output) == result
    print({k: v for k, v in result["trajectories"].items() if k != "runs"})


if __name__ == "__main__":
    main()
