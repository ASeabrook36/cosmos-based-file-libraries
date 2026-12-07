"""Measure the incremental local cost of presenting fixed real MCP answers as unrelated Markdown files are added."""

import argparse
import hashlib
import json
import math
import random
import statistics
import tempfile
import time
from pathlib import Path

from fli_demo import verified_answer

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "records/default-citation-trial-20261206/scale-check.json"
ORIGINAL_RECEIPTS = ROOT / "records/local-context-native-guided-depth-20261203.json"
CASES = {"narrative": ("H10", "confirm"), "table": ("Z06", "reserve")}
SIZES = (10, 100, 500)
REPEATS = 60
SEED = 20261206


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def packed(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def captured_traces(raw, output):
    examples = {} if raw else json.loads(output.read_bytes())["inputs"]
    scores = json.loads(ORIGINAL_RECEIPTS.read_bytes())["trials"]
    for kind, (qid, cohort) in CASES.items():
        score = next(r for r in scores if (r["id"], r["model"], r["config"]) == (qid, "gpt-6-luna", "adaptive"))
        if raw:
            archived = json.loads((raw / "gpt-6-luna" / "adaptive" / qid / "trace.json").read_bytes())
            assert all(archived[k] == score[k] for k in ("model", "config", "promptSHA256", "eventsSHA256"))
            trace = {k: archived[k] for k in ("question", "answer", "attemptStatus", "calls")}
            examples[kind] = dict(id=qid, corpus=cohort, eventsSHA256=score["eventsSHA256"], trace=trace)
        trace = examples[kind]["trace"]
        assert all(trace[k] == score[k] for k in ("answer", "question", "attemptStatus"))
        assert examples[kind]["eventsSHA256"] == score["eventsSHA256"]
        for call, receipt in zip(trace["calls"], score["calls"], strict=True):
            assert sha(packed(call["result"]["structured_content"])) == receipt["responseSHA256"]
            assert call["status"] == receipt["nativeStatus"]
    return examples


def unrelated(n):
    # All files contain ordinary prose and a table; only their identity and measurement values differ.
    body = "\n".join(
        f"Recorder {i} counted the incoming cartons and checked each assignment against the shift roster."
        for i in range(12)
    )
    rows = "\n".join(f"| {i} | {n + i} | {n + 2 * i} |" for i in range(1, 13))
    return f"# Unrelated loading dock {n}\n\n{body}\n\n| Batch | Count | Capacity |\n| --- | --- | --- |\n{rows}\n"


def source_files(example):
    corpus = ROOT / "demo/source_context/libraries" / example["corpus"] / "corpus"
    files = {}
    for row in verified_answer.visible_sources(example["trace"]["calls"]):
        name = row["document"]
        body = (corpus / name).read_bytes()
        assert sha(body) == row["source_sha256"]
        files[name] = body
    assert files
    return files


def distribution(ns):
    ordered = sorted(ns)
    return {
        "samples": len(ns),
        "medianMs": round(statistics.median(ns) / 1e6, 6),
        "p95Ms": round(ordered[math.ceil(0.95 * len(ns)) - 1] / 1e6, 6),
        "maxMs": round(max(ns) / 1e6, 6),
    }


def measure(root, examples, repeats):
    rows = []
    known = {}
    rng = random.Random(SEED)
    tasks = [(kind, n) for kind in examples for n in SIZES]
    rng.shuffle(tasks)
    for kind, n in tasks:
        ex = examples[kind]
        trace = ex["trace"]
        target = root / f"{kind}-{n}"
        target.mkdir()
        sources = source_files(ex)
        for doc, body in sources.items():
            (target / doc).write_bytes(body)
        for i in range(n - len(sources)):
            (target / f"warehouse-{i:04}.md").write_text(unrelated(i))
        volume = sum(p.stat().st_size for p in target.iterdir())
        assert len(list(target.glob("*.md"))) == n
        stable_id = f"timing-{kind}"
        expected = {
            v: verified_answer.present_answer(target, trace, library_id=stable_id, verified=v) for v in (False, True)
        }
        assert not expected[False]["openings"] and "unavailable" not in expected[True]
        assert bool(expected[True]["openings"]) == (kind == "table")
        fingerprints = [sha(packed(expected[v])) for v in (False, True)]
        assert known.setdefault(kind, fingerprints) == fingerprints
        samples = {False: [], True: []}
        # Same answer, same exact returned bytes, same process. Alternate within each pair; balance and seed pair order.
        pairs = [i % 2 == 0 for i in range(repeats)]
        rng.shuffle(pairs)
        for mode in pairs:
            for verified in (mode, not mode):
                start = time.perf_counter_ns()
                result = verified_answer.present_answer(target, trace, library_id=stable_id, verified=verified)
                end = time.perf_counter_ns()
                assert result == expected[verified]
                samples[verified].append(end - start)
        rows.append(
            {
                "case": kind,
                "documents": n,
                "unrelatedDocuments": n - len(sources),
                "sourceBytes": volume,
                "deliveredDocuments": sorted(sources),
                "traceSHA256": sha(packed(trace)),
                "modelVisibleContentSHA256": sha(packed([c["result"]["content"] for c in trace["calls"]])),
                "answerBytes": len(trace["answer"].encode()),
                "openings": len(expected[True]["openings"]),
                "openedSourcesSHA256": sha(packed(expected[True]["openings"])),
                "literal": distribution(samples[False]),
                "verified": distribution(samples[True]),
                "pairedExtraMs": distribution([b - a for a, b in zip(samples[False], samples[True], strict=True)]),
            }
        )
    return sorted(rows, key=lambda r: (r["case"], r["documents"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw-sessions", type=Path, help="Seed inputs from the retained guided-depth MCP session folders")
    cli.add_argument(
        "--verify", action="store_true", help="Recompute all output-identity checks without matching wall time"
    )
    cli.add_argument("--out", type=Path, default=OUT)
    args = cli.parse_args()
    examples = captured_traces(args.raw_sessions, args.out)
    source = Path(verified_answer.__file__)
    implementation = sha(source.read_bytes())
    with tempfile.TemporaryDirectory() as temp:
        results = measure(Path(temp), examples, 2 if args.verify else REPEATS)
    assert sha(source.read_bytes()) == implementation
    if args.verify:
        original = json.loads(args.out.read_bytes())
        assert original["presentAnswerSourceSHA256"] == implementation
        for now, then in zip(results, original["rows"], strict=True):
            assert {k: v for k, v in now.items() if k not in ("literal", "verified", "pairedExtraMs")} == {
                k: v for k, v in then.items() if k not in ("literal", "verified", "pairedExtraMs")
            }
    else:
        result = dict(
            inputs=examples,
            receiptsFile=str(ORIGINAL_RECEIPTS.relative_to(ROOT)),
            receiptsSHA256=sha(ORIGINAL_RECEIPTS.read_bytes()),
            presentAnswerSourceSHA256=implementation,
            bytesDefinition="Complete checked-in source bytes and generated unrelated documents on disk.",
            timing="One post-answer present_answer call, warm local files, fresh binding state per call; "
            "excludes ingestion, retrieval, model, process startup, HTML serialization and disk persistence.",
            sizes=list(SIZES),
            repeatsPerArm=REPEATS,
            seed=SEED,
            rows=results,
        )
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for row in results:
        print(row["case"], row["documents"], row["openings"], row["literal"]["medianMs"], row["verified"]["medianMs"])


if __name__ == "__main__":
    main()
