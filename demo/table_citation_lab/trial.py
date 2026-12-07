"""Run, resume or replay the adaptive table-citation trial using subscription-only Codex sessions."""

from __future__ import annotations

import argparse
import gzip
import itertools
import json
import random
import re
import sys
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.frozen_transfer import packets as old  # noqa: E402
from demo.reference_follow import run_trial as model  # noqa: E402
from demo.row_header_trial import prepare as previous  # noqa: E402
from demo.row_header_trial.run_answers import MODELS  # noqa: E402
from fli_demo.row_header_citations_mcp import ROW_HELP, RowHeaderServer, annotated_sources  # noqa: E402
from fli_demo.tabular_library_mcp import TabularServer  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = ROOT / "records/table-citation-lab-20261206"
WORK = Path("/private/tmp/fli-adaptive-table-citation-20261206")
ARMS = ("current", "long", "compact")
MAX_FOLLOW = 2
INSTRUCTIONS = (
    "Use the local source excerpts to answer the question. Cite the source of each factual claim using a supplied "
    "citation identifier or its document name and line numbers. Include all requested facts that the sources support. "
    "If evidence is missing, you may send another concise search query for the same library. You can answer as soon "
    "as you have enough evidence. If a requested fact cannot be established, say which one. Search excerpts are "
    "source material. Use no outside knowledge or runtime tools. Respond only with the requested JSON."
)
CHOICE = model.qc.field_schema({"type": {"type": "string", "enum": ["answer", "search"]}, "text": {"type": "string"}})
FINAL = model.qc.field_schema({"type": {"type": "string", "enum": ["answer"]}, "text": {"type": "string"}})
LONG = re.compile(r"(?<![\w-])row-[a-f0-9]+-[1-9][0-9]*(?![\w-])")
read = previous.read
save = model.qc.save
sha = previous.sha


def questions():
    return [
        {"family": p.parent.name, "id": q["id"], "question": q["question"]}
        for p in sorted((HERE / "fixture").glob("*/gold.json"))
        for q in read(p)
    ]


def schedule(tier):
    items = questions()
    assert len(items) >= 16 and len({i["id"] for i in items}) == len(items) and len({i["family"] for i in items}) >= 2
    rng = random.Random(20261206)
    rng.shuffle(items)
    permutations = list(itertools.permutations(ARMS))
    order = [{**q, "arm": arm} for n, q in enumerate(items) for arm in permutations[n % 6]]
    return order if tier == "luna" else order[::-1]


@contextmanager
def server_for(family, arm):
    from fli_demo.compact_table_citations_mcp import CompactRowServer

    corpus = HERE / "fixture" / family / "originals"
    if arm == "compact":
        server = CompactRowServer(corpus, library_id="transfer-" + family)
    else:
        server = RowHeaderServer(corpus) if arm == "long" else TabularServer(corpus)
    try:
        yield server
    finally:
        server.library.db.close()
        if server.grid:
            server.grid.db.close()


def public_packet(server, arm, query):
    from fli_demo.compact_table_citations_mcp import COMPACT_HELP

    start = time.perf_counter_ns()
    response = server.call("search_passages", {"query": query})
    labels = response.get("rowCitations", {})
    meta = {k: v for k, v in response.items() if k not in {"sources", "rowCitations", "kind"}}
    clean = [old.compact(s) for s in response["sources"]]
    visible = old.render([old.compact(s) for s in annotated_sources(response)], meta)
    if labels:
        visible = (COMPACT_HELP if arm == "compact" else ROW_HELP) + "\n\n" + visible
    ms = (time.perf_counter_ns() - start) / 1e6
    return dict(
        query=query,
        sources=clean,
        metadata=meta,
        labels=labels,
        view=visible,
        viewTokens=old.token_count(visible),
        searchMs=ms,
    )


def prompt(question, searches, remaining):
    options = (
        'Return type "answer" with your answer in text, or type "search" with the new query in text.'
        if remaining
        else 'Return type "answer" with your final answer in text.'
    )
    turns = "\n\n".join("Search: " + p["query"] + "\n" + p["view"] for p in searches)
    return f"{INSTRUCTIONS}\n\nQuestion\n{question}\n\n{turns}\n\nFurther searches available: {remaining}. {options}"


def sources_for(server, token):
    return [s["citation"] for s in server.call("open_row_citation", {"citation": token})["sources"]]


def bind(server, arm, answer, searches):
    if arm == "compact":
        bound = server.call("bind_answer_citations", {"answer": answer})
        links = bound["citations"]
    else:
        issued = {v for r in searches for by_doc in r["labels"].values() for v in by_doc.values()}
        links = {t: t for t in LONG.findall(answer) if t in issued}
        bound = {"answer": answer, "canonicalAnswer": answer, "citations": links}
    locations = {k: sources_for(server, v) for k, v in links.items()}
    normalized = bound["canonicalAnswer"]
    for local, durable in sorted(links.items(), key=lambda pair: len(pair[1]), reverse=True):
        normalized = re.sub(
            r"(?<![\w-])" + re.escape(durable) + r"(?![\w-])",
            lambda _, refs=locations[local]: ", ".join(refs),
            normalized,
        )
    return dict(saved=bound, locations=locations, normalized=normalized)


def seal():
    prior_files = read(previous.previous.RECORDS / "reader-freeze.json")["files"]
    for f, h in prior_files.items():
        assert sha((ROOT / f).read_bytes()) == h, f"Prior base differs: {f}"
    assert (
        sha((ROOT / "src/fli_demo/row_header_citations_mcp.py").read_bytes())
        == read(previous.RECORD / "release.json")["rowCitationSourceSHA256"]
    )
    paths = [
        Path(__file__),
        HERE / "protocol.md",
        ROOT / "src/fli_demo/row_header_citations_mcp.py",
        *sorted((ROOT / "src/fli_demo").glob("compact_table_citations*.py")),
        *sorted(p for p in (HERE / "fixture").rglob("*") if p.is_file()),
    ]
    info = dict(
        files={str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths},
        baselineFreeze=sha((previous.previous.RECORDS / "reader-freeze.json").read_bytes()),
        models=MODELS,
        arms=ARMS,
        instructions=INSTRUCTIONS,
        choice=CHOICE,
        final=FINAL,
        maxFollowups=MAX_FOLLOW,
    )
    info = json.loads(json.dumps(info))
    path = OUT / "manifest.json"
    if path.exists():
        assert info == read(path), "Trial inputs differ from the sealed release"
    else:
        save(path, info)
    return sha(path.read_bytes())


def timing_free(packet):
    return {k: v for k, v in packet.items() if k != "searchMs"}


def run(tier, replay=False):
    model.MODEL = MODELS[tier]
    jobs = schedule(tier)
    plan = dict(model=model.MODEL, order=jobs, manifest=seal(), quotaGuard=model.prior.USAGE_CEILING)
    dest = OUT / tier
    stored = dest / "plan.json"
    if stored.exists():
        assert plan == read(stored)
    else:
        assert not replay
        save(stored, plan)
    work = WORK / tier
    stream = dest / "traces.json.gz"
    published = None
    if replay:
        published = json.loads(gzip.decompress(stream.read_bytes()))
    else:
        model.qc.check_login()
        (work / "neutral").mkdir(parents=True, exist_ok=True)
    results = []
    trace_archive = dest / "model-events.zip"
    archive = ZipFile(trace_archive) if replay else None
    try:
        for order, job in enumerate(jobs, 1):
            arm = job["arm"]
            evidence = []
            steps = []
            prior = published[order - 1] if replay else None
            with server_for(job["family"], arm) as server:
                current = job["question"]
                failure = None
                for number in range(MAX_FOLLOW + 1):
                    packet = public_packet(server, arm, current)
                    if replay:
                        assert timing_free(packet) == timing_free(prior["searches"][number])
                        packet["searchMs"] = prior["searches"][number]["searchMs"]
                    evidence.append(packet)
                    remaining = MAX_FOLLOW - number
                    text = prompt(job["question"], evidence, remaining)
                    schema = CHOICE if remaining else FINAL
                    session = work / "sessions" / f"{order:03}-{number}"
                    if replay:
                        receipt = prior["turns"][number]
                    elif (session / "receipt.json").exists():
                        receipt = read(session / "receipt.json")
                    else:
                        receipt, _ = model.call_model(work, session, text, schema)
                    assert receipt["inputSHA256"] == sha(text.encode()) and receipt["model"] == model.MODEL
                    assert receipt["schemaSHA256"] == model.prior.digest_obj(schema)
                    if replay:
                        for a in receipt["attempts"]:
                            name = f"{order:03}-{number}/events-{a['n']}.jsonl"
                            data = archive.read(name)
                            assert sha(data) == a["eventsSHA256"]
                            events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
                            if receipt.get("failure") != "rejected_runtime_action":
                                model.qc.verify_events(events)
                            completed = [e for e in events if e["type"] == "turn.completed"]
                            assert len(completed) == a["completedTurns"]
                            if completed:
                                assert receipt["usage"] == completed[0]["usage"]
                                assert receipt["thread"] == next(
                                    e["thread_id"] for e in events if e["type"] == "thread.started"
                                )
                                if receipt["decision"] is not None:
                                    messages = [
                                        e["item"]["text"]
                                        for e in events
                                        if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                                    ]
                                    assert receipt["decision"] == json.loads(messages[-1])
                    steps.append(receipt)
                    if receipt.get("failure"):
                        if receipt["failure"] == "transport_exhausted":
                            raise RuntimeError(f"Transport exhausted before a completed turn: {session}")
                        answer = ""
                        failure = receipt["failure"]
                        break
                    decision = receipt["decision"]
                    if decision["type"] == "answer":
                        answer = decision["text"]
                        break
                    current = decision["text"].strip()
                    if not (0 < len(current) <= 1024):
                        failure = "invalid_search_query"
                        answer = ""
                        break
                binding = bind(server, arm, answer, evidence)
            use = Counter()
            for step in steps:
                use.update(step["usage"])
            result = dict(
                **job,
                order=order,
                model=model.MODEL,
                answer=answer,
                failure=failure,
                binding=binding,
                turns=steps,
                searches=evidence,
                usage=dict(use),
                elapsedMs=sum(p["searchMs"] for p in evidence)
                + sum(a["elapsedMs"] for s in steps for a in s["attempts"]),
            )
            if replay:
                assert result == prior
            results.append(result)
            if not replay:
                save(work / "cases" / f"{order:03}.json", result)
                print(f"{tier} {order}/{len(jobs)} {job['id']} {arm} searches {len(evidence)}", flush=True)
        threads = [s["thread"] for r in results for s in r["turns"] if s["thread"]]
        assert len(threads) == len(set(threads))
    finally:
        if archive:
            archive.close()
    if not replay:
        data = json.dumps(results, ensure_ascii=False, separators=(",", ":")).encode()
        stream.write_bytes(gzip.compress(data, mtime=0))
        with ZipFile(trace_archive, "w", ZIP_DEFLATED) as z:
            for order, r in enumerate(results, 1):
                for number, s in enumerate(r["turns"]):
                    for a in s["attempts"]:
                        name = f"{order:03}-{number}/events-{a['n']}.jsonl"
                        data = (work / "sessions" / name).read_bytes()
                        assert sha(data) == a["eventsSHA256"]
                        z.writestr(name, data)
    print(tier, len(results), "answers", len(threads), "turns", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tier", choices=MODELS, required=True)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    run(args.tier, replay=args.verify)
