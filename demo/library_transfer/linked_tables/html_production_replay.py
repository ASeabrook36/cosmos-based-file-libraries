"""Verify the lean MCP reader against the original implementation on unchanged source files."""

import argparse
import hashlib
import json
from collections import Counter, deque
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from time import perf_counter

from demo.library_transfer.compact_usability import product as native
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from .html_compact import CompactMixed
from .html_mixed import mixed_server
from .html_mixed_replay import source_manifest
from .html_production import production_server
from .html_search import compact


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def rpc(server, name, args):
    req = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name=name, arguments=args))
    start = perf_counter()
    response = server.handle(req)
    result = response["result"]
    assert not result["isError"], result
    elapsed = (perf_counter() - start) * 1000
    req_bytes, res_bytes = (len((compact(x) + "\n").encode()) for x in (req, response))
    return result, dict(
        ms=elapsed, requestBytes=req_bytes, responseBytes=res_bytes, sdkTokens=tokens(result["content"][0]["text"])
    )


def without_timings(result):
    return {k: v for k, v in result["structuredContent"].items() if k not in {"timingMs", "payloadTokens"}}


def compact_server(reader):
    short = CompactMixed(reader)
    short.prefix = "PARITY"
    short.initialized = short.ready = True
    return short


def compact_opens(servers, first):
    assert first[0]["content"] == first[1]["content"] and without_timings(first[0]) == without_timings(first[1])
    pending = deque(first[0]["structuredContent"]["openings"])
    seen = set()
    counts = Counter()
    proofs = []
    for item in iter(lambda: pending.popleft() if pending else None, None):
        ref, kind = item["ref"], item["kind"]
        if ref in seen:
            continue
        seen.add(ref)
        args = {"ref": ref}
        if kind == "worksheet":
            args["cell"] = "C7"
        opened = [rpc(s, "open_result", args)[0] for s in servers]
        assert opened[0] == opened[1], (kind, item)
        counts[kind] += 1
        proofs.append(digest(compact(opened[0])))
        if kind == "more":
            pending.extend(opened[0]["structuredContent"]["openings"])
    return dict(counts), digest(compact(sorted(proofs)))


def queries(servers, questions, budget):
    result = []
    for n, (qid, question, scope) in enumerate(questions):
        for j, mode in enumerate(("guarded", "passage", "nearby")):
            args = dict(query=question, mode=mode, max_tokens=budget)
            if scope:
                args["document"] = scope
            order = [0, 1] if (n + j) % 2 == 0 else [1, 0]
            ordered = sorted(((i, *rpc(servers[i], "search_library", args)) for i in order), key=lambda row: row[0])
            first, second = (r[1] for r in ordered)
            payload = without_timings(first)
            assert payload == without_timings(second), (qid, mode)
            readers = [compact_server(s) for s in servers]
            visible = [rpc(s, "search_library", args)[0] for s in readers]
            assert visible[0]["content"] == visible[1]["content"] and without_timings(visible[0]) == without_timings(
                visible[1]
            )
            counts, proof_hash = compact_opens(readers, visible) if mode == "guarded" else ({}, None)
            result.append(
                dict(
                    question=qid,
                    scope=scope,
                    mode=mode,
                    route=payload["route"],
                    bytes=len(payload["evidence"].encode()),
                    evidenceSHA256=digest(payload["evidence"]),
                    sourceBindingsSHA256=digest(compact(payload)),
                    visibleMessageSHA256=digest(visible[0]["content"][0]["text"]),
                    sourceReadKinds=counts,
                    sourceReadReceiptsSHA256=proof_hash,
                    frozen=ordered[0][2],
                    production=ordered[1][2],
                )
            )
    return result


def original_bindings(both, originals):
    a, b = both
    assert a.metadata == b.metadata and a.positions == b.positions
    names = source_manifest(originals)
    for m in a.metadata.values():
        assert m["sourceSHA256"] == names[m["file"]]
    assert a.adapter.units.keys() == b.adapter.units.keys()
    opened = 0
    raw_units = set(a.adapter.units)
    for key in raw_units:
        units = [s.call("open_source", {"unit_id": key}) for s in both]
        assert units[0] == units[1]
        v = units[0]
        begin, end = v["raw_bytes"]
        original = originals / v["document"]
        assert names[v["document"]] == v["revision"]
        assert original.read_bytes()[begin:end] == v["raw_html"].encode(a.adapter.documents[v["document"]].encoding)
        opened += 1
    assert a.adapter.links == b.adapter.links
    follows = 0
    fallback = 0
    for edge in a.adapter.links:
        params = {"edge_id": edge.id}
        first, second = (s.call("follow_link", params) for s in both)
        assert first == second
        if edge.status != "resolved":
            assert not first["targets"]
            fallback += 1
        for target in edge.target_ids:
            detail = [s.call("follow_link", {**params, "target_id": target}) for s in both]
            assert detail[0] == detail[1]
            v = detail[0]
            assert names[v["source"]["document"]] == v["source"]["revision"]
            assert names[v["target"]["document"]] == v["target"]["revision"]
            follows += 1
    return dict(
        physicalHtmlBlocksReopened=opened,
        authoredEdges=len(a.adapter.links),
        completeLinkTargets=follows,
        unavailableLinks=fallback,
        originalRevisions=names,
    )


def released_scoped(encoder):
    qs = native.study.read(native.OUT / "selection.json")["rows"]
    bank = native.study.read(native.OUT / "source-bank.json")
    checks = []
    for q in qs:
        with production_server(native.OUT / "originals", encoder, [q["original"]]) as prod:
            prod.ready = prod.initialized = True
            short = compact_server(prod)
            short.prefix = "R" + hashlib.sha256(("source-interface:" + q["id"]).encode()).hexdigest()[:7]
            full, thin = native.opening(q, prod, short)
            prev = bank[q["id"]]
            assert without_timings(full) == without_timings(prev["actualFullResponse"])
            assert thin["content"] == prev["actualCompactResponse"]["content"]
            assert without_timings(thin) == without_timings(prev["actualCompactResponse"])
            near = rpc(
                prod,
                "search_library",
                dict(query=q["question"], max_tokens=1200, mode="nearby", document=q["original"]),
            )[0]
            assert without_timings(near) == without_timings(prev["nearbyResponse"])
            checks.append(dict(id=q["id"], original=q["original"], searchSHA256=digest(thin["content"][0]["text"])))
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linked", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    qs = native.study.read(native.OUT / "selection.json")["rows"]
    examples = native.study.read(native.OUT.parent / "html-original-mixed-replay.json")["examples"]
    public = [(q["id"], q["question"], q["original"]) for q in qs]
    result = dict(
        method="All three ranked modes compared public source bytes, offers, source revisions, physical locations and "
        "detailed result content except runtime timings and their derived serialized token counts. Compact checks use "
        "the same injected session namespace for exact SDK text. Warm query timings cover the in-process MCP handler. "
        "Wire bytes count the serialized JSON-RPC request and response including newlines. The model did not run.",
        rows=[],
    )
    panels = (
        ("public", native.OUT / "originals", [*public, *((q, question, None) for q, question, _ in public)], 440),
        ("linked", args.linked, [(key, v["query"], None) for key, v in examples.items()], 900),
    )
    with DenseEncoder(args.cache) as encoder:
        result["sealedActiveFileCases"] = released_scoped(encoder)
        for label, root, asks, cap in panels:
            with ExitStack() as stack:
                both = [stack.enter_context(build(root, encoder)) for build in (mixed_server, production_server)]
                for s in both:
                    s.initialized = s.ready = True
                assert both[0].tool_list() == both[1].tool_list()
                result[label + "Bindings"] = original_bindings(both, root)
                values = queries(both, asks, cap)
            result["rows"].extend(dict(panel=label, **row) for row in values)
            result[label + "Summary"] = dict(
                queries=len(values),
                sourceReads=sum(sum(r["sourceReadKinds"].values()) for r in values),
                frozenMedianMs=median(r["frozen"]["ms"] for r in values),
                productionMedianMs=median(r["production"]["ms"] for r in values),
                frozenMedianReplyBytes=median(r["frozen"]["responseBytes"] for r in values),
                productionMedianReplyBytes=median(r["production"]["responseBytes"] for r in values),
            )
            print(label, result[label + "Summary"], flush=True)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
