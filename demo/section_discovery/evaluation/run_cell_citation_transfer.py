"""Freeze, answer, blind-review and replay a paired MCP worksheet citation trial."""

import argparse
import copy
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import quota_cli as qc
from mcp_client import LibraryClient
from openpyxl.utils import range_boundaries
from quota_cli import digest, encode, field_schema, load, save
from run_pilot import GRADE_SCHEMA, JUDGES, adjudication_flags, check_source_values, whole_pass

from fli_demo.citation_shorthand import expand_same_file
from fli_demo.section_mcp import PROTOCOL
from fli_demo.worksheet_cell_receipts import TAG_LIKE, anchors, handle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STUDY = ROOT / "demo/source_context/cell_citation_transfer"
OUTPUT = ROOT / "records/local-context-cell-citation-transfer-20261204.json"
MODELS = ("gpt-6-luna", "gpt-6.2-sol")
METHODS = {"current": "precise_worksheet_dates_mcp", "combined": "cited_worksheet_dates_mcp"}
JUDGE = "gpt-6.2-sol"
ANSWER = (
    "Answer the question using only the returned sources. Cite each substantive claim inline using the "
    "source line ranges or exact supplied cell citations that justify it, including the date or scope needed "
    "to interpret a value. If the requested fact is unavailable, say so and cite the evidence for that limitation. "
    "Keep the answer concise."
)
REVIEW = (
    "Judge one anonymous answer. The question and required facts specify the requested meaning. For every fact "
    "independently mark whether the answer states it correctly, and whether the answer supports it with its "
    "cited evidence. Accept equivalent wording and units. A correct fact can be unsupported. Judge only evidence "
    "actually attached to the statement. For a dated value the evidence must establish the quantity, entity, "
    "measure and requested date/scope. For an absence the cited evidence must show the available header scope. "
    "An unsupported guess or assertion, including an extra factual assertion without evidence, is material. "
    "For each supported fact list only the exact E labels (e.g. E1) in the answer that support that fact. "
    "For unsupported facts use an empty list. Do not infer support from the reference facts themselves. "
    "Mark materialExtra for substantive additional claims that are incorrect or unsupported; missing required "
    "facts are already covered by the individual fact flags. Each source contains original worksheet coordinates "
    "and their printed values. "
    "Where a source record quotes only selected coordinates, only those coordinates were cited. "
    "Assess every supplied fact ID once and briefly explain each decision."
)
ANSWER_SCHEMA = field_schema({"answer": {"type": "string"}})
LINE = re.compile(r"(?<![\w.%+-])(?P<doc>[\w.%+-]+\.md):L(?P<start>\d+)(?:[-–]L?(?P<end>\d+))?(?![\w–-])")
LOCATOR = re.compile(f"(?:{LINE.pattern})|(?i:{TAG_LIKE.pattern.removeprefix('(?i)')})")


def sha(value):
    return digest(encode(value).encode())


def signatures():
    paths = [
        Path(__file__),
        HERE / "cell_transfer_quota_gate.py",
        HERE / "mcp_client.py",
        HERE / "quota_cli.py",
        HERE / "run_source_context.py",
        HERE / "run_pilot.py",
    ]
    paths.extend(
        ROOT / "src/fli_demo" / (f + ".py")
        for f in [
            *METHODS.values(),
            "worksheet_cell_receipts",
            "worksheet_grid_mcp",
            "section_mcp",
            "worksheet_grid",
            "section_discovery",
            "dated_worksheet_mcp",
            "source_context_mcp",
            "citation_shorthand",
        ]
    )
    paths.extend(
        p
        for segment in ["originals", "corpus", "provenance", "evaluation"]
        for p in (STUDY / segment).glob("*")
        if p.is_file()
    )
    paths.extend(
        [STUDY.parent / "cell-citation-transfer-protocol.md", STUDY / "build_fixture.py", STUDY / "verify_originals.py"]
    )
    return {str(x.relative_to(ROOT)): digest(x.read_bytes()) for x in sorted(set(paths))}


class Reader(LibraryClient):
    def __init__(self, method):
        args = [sys.executable, "-m", "fli_demo." + METHODS[method], "--corpus", str(STUDY / "corpus")]
        if method == "combined":
            args += ["--originals", str(STUDY / "originals")]
        self.proc = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=ROOT, env=qc.clean_env(), bufsize=1
        )
        self.sequence = 0
        try:
            info = self.request(
                "initialize",
                {
                    "protocolVersion": PROTOCOL,
                    "capabilities": {},
                    "clientInfo": {"name": "citation-trial", "version": "1"},
                },
            )
            assert info["protocolVersion"] == PROTOCOL
            self.send({"method": "notifications/initialized"})
            names = {t["name"] for t in self.request("tools/list", {})["tools"]}
            assert "search_passages" in names and ("resolve_cell_citation" in names) == (method == "combined")
        except BaseException:
            self.close()
            raise


def ask_packet(method, question):
    client = Reader(method)
    try:
        start = time.monotonic()
        packet = client.call("search_passages", {"query": question})
        elapsed = time.monotonic() - start
        check_source_values(packet["sources"], STUDY / "corpus")
        proofs = {}
        stripped = copy.deepcopy(packet)
        for src in stripped["sources"]:
            for hint in src.get("valuesUnderRequestedDates", []):
                if "citation" not in hint:
                    continue
                tag = hint.pop("citation")
                assert method == "combined"
                if tag in proofs:
                    continue
                proof = client.call("resolve_cell_citation", {"citation": tag})
                body = {k: v for k, v in proof.items() if k not in ("references", "citation")}
                assert proof["citation"] == tag == "[" + handle(body) + "]"
                assert proof["document"] == src["document"] and proof["sourceSHA256"] == src["source_sha256"]
                assert proof["workbookSHA256"] == digest((STUDY / "originals" / proof["workbook"]).read_bytes())
                assert proof["cell"] == [hint["cell"], hint["value"]] and proof["row"][1] == hint["rowLabel"]
                assert proof["headers"] == [
                    list(pair) for pair in zip(hint["headerCells"], hint["printedHeaders"], strict=True)
                ]
                proofs[tag] = proof
        return packet, stripped, proofs, round(elapsed * 1000, 3)
    finally:
        client.close()


def freeze(work):
    signatures_now = signatures()
    questions = load(STUDY / "evaluation/questions.json")
    assert len(questions) == len({q["id"] for q in questions}) == 18
    packets = {m: {} for m in METHODS}
    times = {m: {} for m in METHODS}
    proofs = {}
    for q in questions:
        key = q["id"]
        baseline = None
        for method in METHODS:
            packet, stripped, tags, elapsed = ask_packet(method, q["question"])
            packets[method][key] = packet
            times[method][key] = elapsed
            if method == "current":
                baseline = packet
            else:
                assert stripped == baseline, f"Reader parity failed for {key}"
                proofs[key] = tags
    jobs = [(m, arm, q["id"]) for m in MODELS for q in questions for arm in METHODS]
    random.Random(122042).shuffle(jobs)
    fixed = {
        "files": signatures_now,
        "schedule": [list(x) for x in jobs],
        "questions": questions,
        "packets": packets,
        "resolutions": proofs,
        "protocol": {
            "models": list(MODELS),
            "judge": JUDGE,
            "answerPrompt": ANSWER,
            "judgePrompt": REVIEW,
            "answerSchema": ANSWER_SCHEMA,
            "judgeSchema": GRADE_SCHEMA,
            "judgeRoles": list(JUDGES),
        },
    }
    assert signatures() == signatures_now
    path = work / "freeze.json"
    if path.exists():
        assert load(path) == fixed, "Frozen readers, records or protocol changed"
    else:
        save(path, fixed)
        save(work / "search-ms.json", times)
    print(
        "frozen",
        sha(fixed),
        "questions",
        len(questions),
        "jobs",
        len(jobs),
        "issued",
        sum(map(len, proofs.values())),
        flush=True,
    )
    return fixed


def answer_prompt(frozen, job):
    _, method, key = job
    question = next(q["question"] for q in frozen["questions"] if q["id"] == key)
    return ANSWER + "\n" + encode({"question": question, "searchResult": frozen["packets"][method][key]})


def install_gate(work):
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("Missing Codex CLI")
    folder = work / "gate-bin"
    folder.mkdir(exist_ok=True)
    target = folder / "codex"
    script = "#!/bin/sh\nexec " + shlex.join([sys.executable, str(HERE / "cell_transfer_quota_gate.py")]) + ' "$@"\n'
    if not target.exists():
        target.write_text(script)
        target.chmod(0o700)
    assert target.read_text() == script
    os.environ.update(
        FLI_TRANSFER_CODEX=str(Path(executable).resolve()),
        FLI_TRANSFER_WORK=str(work),
        PATH=str(folder) + os.pathsep + os.environ["PATH"],
    )
    qc.check_login()


def session(work, job):
    return work / "sessions" / "-".join(job)


def response(work, folder, prompt, schema, model, live):
    if live:
        assert qc.MODEL == model
        qc.completion(prompt, schema, folder, work / "empty")
    r = load(folder / "receipt.json")
    assert (
        r["model"] == model
        and r["inputHash"] == digest(prompt.encode())
        and (folder / "input.txt").read_text() == prompt
    )
    assert r["schemaHash"] == sha(schema) and load(folder / "schema.json") == schema
    raw = (folder / r["output"]).read_bytes()
    assert r["outputHash"] == digest(raw)
    events = folder / f"events-{r['attempt']}.jsonl"
    assert r["eventsHash"] == digest(events.read_bytes())
    ev = [json.loads(line) for line in events.read_text().splitlines() if line.startswith("{")]
    qc.verify_events(ev)
    assert [e["usage"] for e in ev if e.get("type") == "turn.completed"] == [r["usage"]]
    threads = [e["thread_id"] for e in ev if e.get("type") == "thread.started"]
    assert len(threads) == 1
    for failure in folder.glob("failure-*.json"):
        trace = failure.with_name(failure.name.replace("failure-", "events-").replace(".json", ".jsonl"))
        assert all(
            json.loads(line).get("type") != "turn.completed"
            for line in trace.read_text().splitlines()
            if line.startswith("{")
        )
    return json.loads(raw), {**r, "thread": threads[0]}


def cited_sources(raw, packet, proofs):
    lines = {}
    for source in packet["sources"]:
        doc = source["document"]
        for n, line in enumerate(source["text"].splitlines(), source["start_line"]):
            lines[doc, n] = line
    citations = {}
    indices = {}
    invalid = []

    def subst(match):
        locator = match[0]
        if locator in indices:
            return indices[locator]
        if match["doc"]:
            first, last = int(match["start"]), int(match["end"] or match["start"])
            doc = match["doc"]
            evidence = None
            if (
                1 <= first <= last
                and last - first < len(lines)
                and all((doc, n) in lines for n in range(first, last + 1))
            ):
                evidence = {
                    "document": doc,
                    "coordinates": [list(cell) for n in range(first, last + 1) for cell in anchors(lines[doc, n])],
                }
        elif locator in proofs:
            proof = proofs[locator]
            evidence = {
                "document": proof["document"],
                "coordinates": [
                    *proof.get("title", []),
                    *proof.get("release", []),
                    *proof.get("rowHeaders", []),
                    proof["row"],
                    *proof["headers"],
                    proof["cell"],
                ],
            }
        else:
            evidence = None
        if evidence is None:
            invalid.append(locator)
        else:

            def cell_order(pair):
                column, row, _, _ = range_boundaries(pair[0])
                return row, column

            evidence["coordinates"] = sorted(evidence["coordinates"], key=cell_order)
        label = f"E{len(citations) + 1}"
        citations[label] = {"locator": locator, "evidence": evidence}
        indices[locator] = label
        return label

    anonymous = LOCATOR.sub(subst, expand_same_file(raw))
    anonymous = re.sub(r"\[(E[1-9]\d*)\]", r"\1", anonymous)
    return anonymous, citations, invalid


def gather(work, frozen, job, gold, stage):
    model, method, key = job
    path = session(work, job)
    prompt = answer_prompt(frozen, job)
    result, receipt = response(work, path / "answer", prompt, ANSWER_SCHEMA, model, stage == "answer")
    assert set(result) == {"answer"} and result["answer"].strip()
    packet = frozen["packets"][method][key]
    proofs = frozen["resolutions"][key] if method == "combined" else {}
    masked, citations, invalid = cited_sources(result["answer"], packet, proofs)
    trial = {
        "model": model,
        "method": method,
        "id": key,
        "answer": result["answer"],
        "receipt": receipt,
        "packetSHA256": sha(packet),
        "packetBytes": len(encode(packet).encode()),
        "citations": citations,
        "invalidCitations": invalid,
        "maskedAnswer": masked,
        "usage": receipt["usage"],
        "seconds": receipt["seconds"],
    }
    if stage in ("answer", "answers"):
        return trial
    facts = [{"id": c["id"], "fact": c["fact"]} for c in gold[key]["claims"]]
    case = {
        "question": gold[key]["question"],
        "requiredFacts": facts,
        "answer": masked,
        "citedSources": {label: item["evidence"] for label, item in citations.items()},
    }
    grades, judges = [], []
    for i, role in enumerate(JUDGES):
        if i == 2 and adjudication_flags(grades[0]) == adjudication_flags(grades[1]):
            break
        judge_prompt = role + "\n" + REVIEW + "\n" + encode(case)
        raw, jr = response(work, path / ("judge-" + str(i + 1)), judge_prompt, GRADE_SCHEMA, JUDGE, stage == "grade")
        grade = copy.deepcopy(raw)
        assert sorted(c["id"] for c in grade["claims"]) == sorted(c["id"] for c in facts)
        for c in grade["claims"]:
            labels = [x.strip().strip("[]") for x in c["citations"]]
            c["citations"] = labels
            if c["supported"] and (
                not labels or any(k not in citations or not citations[k]["evidence"] for k in labels)
            ):
                c["supported"] = False
                c["reason"] += " [No valid attached source label returned by reviewer.]"
        grades.append(grade)
        judges.append({"grade": grade, "receipt": jr})
    final = grades[-1] if len(grades) == 3 else grades[0]
    return {
        **trial,
        "grade": final,
        "judges": judges,
        "pass": whole_pass(final) and not invalid,
        "factuallyCorrect": all(c["correct"] for c in final["claims"]) and not final["materialExtra"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "answer", "answers", "grade", "publish", "replay"])
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--model", choices=MODELS)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--expect-freeze", help="Expected digest printed by freeze; required for live model stages")
    a = p.parse_args()
    work = a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if a.stage == "freeze":
        freeze(work)
        return
    frozen = load(work / "freeze.json")
    assert frozen["files"] == signatures()
    if a.stage in ("answer", "grade"):
        assert a.expect_freeze == sha(frozen)
        assert a.stage == "grade" or a.model in MODELS
        install_gate(work)
        qc.MODEL = a.model if a.stage == "answer" else JUDGE
    gold = {g["id"]: g for g in load(STUDY / "evaluation/gold.json")}
    jobs = [j for j in frozen["schedule"] if not a.model or j[0] == a.model]

    def run(job):
        row = gather(work, frozen, job, gold, a.stage)
        if a.stage in ("answer", "grade"):
            print(a.stage, *job, flush=True)
        return row

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        trials = list(pool.map(run, jobs))
    if a.stage in ("answer", "grade"):
        return
    all_receipts = [r for t in trials for r in [t["receipt"], *[v["receipt"] for v in t.get("judges", [])]]]
    assert len({r["thread"] for r in all_receipts}) == len(all_receipts)
    if a.stage == "answers":
        save(work / "answers.json", trials)
        return
    assert not a.model and len(trials) == 72
    report = {
        "freezeSHA256": sha(frozen),
        **frozen,
        "localSearchMs": load(work / "search-ms.json"),
        "trials": trials,
        "physicalLaunches": sum(r["attempt"] for r in all_receipts),
        "successfulSessions": len(all_receipts),
        "answerUsage": dict(sum((Counter(t["usage"]) for t in trials), Counter())),
    }
    if a.stage == "publish":
        save(OUTPUT, report)
    else:
        assert load(OUTPUT) == report
    print(a.stage, len(trials), "verified", sha(report), flush=True)


if __name__ == "__main__":
    main()
