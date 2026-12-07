"""Replay WCA adaptive tool exchanges using coordinates for copied query text and publisher-owned source bytes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evidence_audit import BASE, Evidence, digest

sys.path.insert(0, str(BASE.parents[1] / "section_discovery/evaluation"))
from quota_cli import encode, load, save  # noqa: E402
from run_pilot import delivered_span  # noqa: E402
from run_source_context import ContextClient, describe_tools  # noqa: E402

MATCH = 12


class QueryCodec:
    """Replace verbatim strings present in the original files with half-open source character coordinates."""

    def __init__(self, texts):
        self.texts = texts
        self.index = {}

    def build(self):
        for name, original in sorted(self.texts.items()):
            for p in range(len(original) - MATCH + 1):
                self.index.setdefault(original[p : p + MATCH], (name, p))

    def compress(self, query):
        if not self.index:
            self.build()
        parts = []
        p = 0
        while p < len(query):
            first = self.index.get(query[p : p + MATCH])
            if not first:
                start = p
                p += 1
                while p < len(query) and query[p : p + MATCH] not in self.index:
                    p += 1
                parts.append(query[start:p])
                continue
            name, lo = first
            original = self.texts[name]
            n = MATCH
            while p + n < len(query) and lo + n < len(original) and query[p + n] == original[lo + n]:
                n += 1
            parts.append([name, lo, lo + n])
            p += n
        assert self.expand(parts) == query
        return parts

    def expand(self, parts):
        value = []
        for part in parts:
            if isinstance(part, str):
                value.append(part)
            else:
                name, lo, hi = part
                if not 0 <= lo < hi <= len(self.texts[name]):
                    raise ValueError("Bad original query reference")
                value.append(self.texts[name][lo:hi])
        return "".join(value)


def inputs(study):
    verified = Evidence(study)
    text = {f: (verified.corpus / f).read_bytes().decode() for f in verified.sources}
    return QueryCodec(text), {r["id"]: r["question"] for r in load(study / "evaluation/questions.json")}


def export(study, scorecard, output):
    codec, questions = inputs(study)
    card = load(scorecard)
    plans = {}
    actions_by_id = {}
    trials = []
    for r in card["trials"]:
        actions = []
        for i, action in enumerate(r["actions"]):
            q = action["arguments"]["query"]
            qid = digest(q.encode())
            if qid not in plans:
                plans[qid] = (
                    {"originalQuestion": r["id"]}
                    if i == 0 and questions[r["id"]] == q
                    else {"parts": codec.compress(q)}
                )
            result = {
                "q": qid,
                "baseCount": action["baseCount"],
                "baseSHA256": action["baseSHA256"],
                "responseSHA256": action["responseSHA256"],
                "returnedCitations": [s["citation"] for s in action["sources"]],
            }
            key = digest(encode(result).encode())
            actions_by_id[key] = result
            actions.append(key)
        from run_pilot import citations

        trials.append(
            {
                "id": r["id"],
                "repeat": r["repeat"],
                "model": r["model"],
                "arm": r["arm"],
                "actions": actions,
                "strict": r["pass"],
                "originalAnswerSHA256": digest(r["answer"].encode()),
                "actualAnswerCitations": sorted(citations(r["answer"])),
                "singleRangeInvalid": r["invalidCitations"],
            }
        )
    receipt = {
        "method": "Every literal sequence of at least twelve characters in a reformulation that also appears "
        "in the publisher files is addressable from source character offsets. Exact emitted queries are "
        "reconstructed locally with original bytes and checked by SHA-256. Responses, unchanged ranked "
        "prefixes and delivered citation ranges can then be replayed through the read-only MCP.",
        "scorecardSHA256": digest(scorecard.read_bytes()),
        "manifestSHA256": digest((study / "evaluation/manifest.json").read_bytes()),
        "module": card["freeze"]["module"],
        "arms": card["freeze"]["arms"],
        "queries": plans,
        "actions": actions_by_id,
        "trials": trials,
    }
    receipt["replay"] = verify(study, receipt)
    save(output, receipt)
    return receipt["replay"]


def verify(study, receipt):
    codec, questions = inputs(study)
    assert digest((study / "evaluation/manifest.json").read_bytes()) == receipt["manifestSHA256"]
    lines = {name: raw.splitlines(keepends=True) for name, raw in codec.texts.items()}
    original_hashes = load(study / "evaluation/manifest.json")["documents"]
    clients = {
        a: ContextClient(study / "corpus", a, receipt["module"]) for a in dict.fromkeys(["plain", *receipt["arms"]])
    }
    cache = {}
    n_actions = n_cites = n_base = 0
    try:
        tools = describe_tools(clients["plain"].tools)
        assert all(describe_tools(c.tools) == tools for c in clients.values())
        for r in receipt["trials"]:
            originals = []
            for index, key in enumerate(r["actions"]):
                a = receipt["actions"][key]
                assert digest(encode(a).encode()) == key
                plan = receipt["queries"][a["q"]]
                q = questions[plan["originalQuestion"]] if "originalQuestion" in plan else codec.expand(plan["parts"])
                assert digest(q.encode()) == a["q"]
                if index == 0:
                    assert q == questions[r["id"]]
                cache_key = r["arm"], a["q"]
                if cache_key not in cache:
                    base = clients["plain"].call("search_passages", {"query": q})
                    packet = base if r["arm"] == "plain" else clients[r["arm"]].call("search_passages", {"query": q})
                    if "error" in base:
                        assert base == packet
                    first = base.get("sources", [])
                    assert packet.get("sources", [])[: len(first)] == first and len(first) <= 3
                    for source in packet.get("sources", []):
                        doc, lo, hi = source["document"], source["start_line"], source["end_line"]
                        assert 1 <= lo <= hi <= len(lines[doc])
                        assert source["text"] == "".join(lines[doc][lo - 1 : hi])
                        assert source["source_sha256"] == original_hashes[doc]
                        assert source["reference"].startswith(f"{doc}@{original_hashes[doc]}#")
                        assert source["citation"] == f"{doc}:L{lo}-L{hi}"
                    cache[cache_key] = (packet, first)
                packet, first = cache[cache_key]
                assert (
                    digest(encode(packet).encode()) == a["responseSHA256"]
                    and digest(encode(first).encode()) == a["baseSHA256"]
                )
                assert a["baseCount"] == len(first) and a["returnedCitations"] == [
                    s["citation"] for s in packet.get("sources", [])
                ]
                originals.extend(packet.get("sources", []))
                n_base += len(first)
                n_actions += 1
            bad = [c for c in r["actualAnswerCitations"] if not delivered_span(c, originals)]
            assert encode(bad) == encode(r["singleRangeInvalid"])
            n_cites += len(r["actualAnswerCitations"])
        return {
            "trials": len(receipt["trials"]),
            "toolExchanges": n_actions,
            "distinctToolQueriesByArm": len(cache),
            "verifiedOpeningAndFollowupPassages": n_base,
            "answerReferences": n_cites,
        }
    finally:
        for c in clients.values():
            c.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["export", "verify"])
    p.add_argument("--study", required=True, type=Path)
    p.add_argument("--receipt", required=True, type=Path)
    p.add_argument("--private-scorecard", type=Path)
    args = p.parse_args()
    if args.mode == "export":
        result = export(args.study, args.private_scorecard, args.receipt)
    else:
        record = load(args.receipt)
        result = verify(args.study, record)
        assert result == record["replay"]
    print(json.dumps(result))
