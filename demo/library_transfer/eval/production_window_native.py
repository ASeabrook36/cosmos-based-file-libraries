"""Replay real the library physical chunks and run native paired answers at a common 5,500-token evidence limit."""

import argparse
import gzip
import json
import sys
from collections import defaultdict
from functools import partial
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.analysis import paired
from demo.library_transfer.current_baseline import engine
from demo.library_transfer.current_baseline.format_coverage import adjusted
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from demo.library_transfer.hierarchy import production, trial
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from fli.chunking import Chunker

sys.path.insert(0, str(study.HERE))
from demo.library_transfer.eval import meters  # noqa: E402

PANELS = ("U1", "U2")
ARMS = ["production500", "production5000"]
CAP = 5500
WINDOW = 1797209647
POOLED = study.root_for("production-window-5500")


def stage(panel):
    return study.root_for("production-window-5500-" + panel.lower())


def prepare(panel):
    out = stage(panel)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return out
    fixture = trial.PANELS[panel]
    corpus = fixture / "corpus"
    upstream = trial.OUT / panel / "production"
    upstream_protocol = study.read(upstream / "protocol.json")
    assert upstream_protocol["code"] == study.filehash(Path(production.__file__))
    assert upstream_protocol["engine"] == study.filehash(Path(engine.__file__))
    root_protocol = trial.OUT / panel / "protocol.json"
    assert upstream_protocol["sourceProtocol"] == study.filehash(root_protocol)
    original = study.read(root_protocol)
    archive = upstream / "packets.json.gz"
    expected = study.read(upstream / "source-scores.json")
    assert study.filehash(archive) == expected["packets"]
    previous = {
        (q["id"], q["setting"]): q
        for q in json.loads(gzip.decompress(archive.read_bytes()))
        if q["cap"] == CAP and q["neighbor"] and q["setting"] in {"500/50", "5000/50"}
    }
    proof = {(r["id"], r["arm"]): r["proof"] for r in expected["rows"]}
    manifest = {
        "prespecified": "Compare actual repository chunking targets of 500 versus 5,000 tokens, each with 50 "
        "overlap. Both rank the emitted chunks with the same frozen local hybrid engine and allow its same adjacent "
        "chunk and 5,500-token formatter. Model tiers, user wording, prompt and grading rubric are identical.",
        "data": "Both whole-library public standalone question panels U1 and U2. Report separately and pooled after "
        "complete grading, with both tiers for every question. Resample originating source with both tiers together.",
        "sourceGolden": study.filehash(archive),
        "scoreGolden": study.filehash(upstream / "source-scores.json"),
        "freshIncludedWindowResetAt": WINDOW,
        "workloadConcurrency": "At most four answering or grading workers across these two panels.",
    }
    study.write_once(out / "study-plan.json", manifest)
    args = SimpleNamespace(
        stage=out.name,
        arms=ARMS,
        cap=CAP,
        reuse_baselines=None,
        seal_file=[
            Path(__file__),
            Path(engine.__file__),
            Path(production.__file__),
            study.ROOT / "src/fli/chunking.py",
            study.ROOT / "src/fli/extraction.py",
            archive,
            upstream / "protocol.json",
            upstream / "source-scores.json",
            root_protocol,
            out / "study-plan.json",
        ],
    )
    qs, _ = study.design(args, out, fixture)
    assert qs == original["questions"]
    rows = {q["id"]: dict(q) for q in qs}
    originals = {}
    for name, digest in original["source"].items():
        file = corpus / name
        assert study.filehash(file) == digest
        originals[name] = (digest, file.read_text().splitlines())
    ev = adjusted(ProofCoverage(panel))
    checks = []
    with DenseEncoder(Path("/private/tmp/library-public-bench/current-v1-vectors.sqlite")) as enc:
        for arm, width in zip(ARMS, (500, 5000), strict=True):
            chunks = []
            titles = {}
            for name in original["source"]:
                with patch.object(engine, "Chunker", partial(Chunker, target=width, overlap=50)):
                    title, units, _, _ = engine.locate_chunks(corpus / name, corpus)
                titles[name] = title
                chunks.extend(units)
            rank = engine.NativeIndex(chunks, titles, enc)
            try:
                for qid, q in rows.items():
                    v = rank.packet(q["question"], enc.encode([q["question"]])[0], neighbor=True, budget=CAP)
                    prior = previous[qid, f"{width}/50"]
                    coords = [[s["document"], s["start_line"], s["start_char"], s["end_char"]] for s in v["sources"]]
                    assert prior["ranges"] == coords and tokens(v["text"]) == v["tokens"] == prior["tokens"] <= CAP
                    study.check_sources(v, originals, CAP)
                    comparison = ev.score(
                        qid, dict(text="\n".join(s["text"] for s in v["sources"]), sources=v["sources"])
                    )
                    assert comparison == proof[qid, f"{width}/50/5500/nearby"]
                    delivered = ev.score(qid, v)
                    checks.append(
                        dict(
                            id=qid,
                            arm=arm,
                            sourceCount=len(coords),
                            tokens=v["tokens"],
                            goldenProof=comparison,
                            deliveredProof=delivered,
                            textSHA256=study.qc.digest(v["text"].encode()),
                        )
                    )
                    q[arm] = dict(text=v["text"], tokens=v["tokens"], ranges=coords)
            finally:
                rank.hybrid.db.close()
    study.write_once(out / "source-replay.json", dict(input=study.filehash(archive), rows=checks))
    study.write_once(out / "packets.json", list(rows.values()))
    study.write_once(
        out / "freeze.json",
        dict(
            designSHA256=study.filehash(out / "design.json"),
            packetsSHA256=study.filehash(out / "packets.json"),
            sourceReplaySHA256=study.filehash(out / "source-replay.json"),
        ),
    )
    study.verify_seal(out)
    print(
        panel,
        len(qs),
        sum(r["sourceCount"] for r in checks),
        "original coordinates checked",
        study.filehash(out / "freeze.json"),
        flush=True,
    )
    return out


def run(panel, workers):
    out = stage(panel)
    design, _ = study.verify_seal(out)
    assert study.filehash(out / "source-replay.json") == study.read(out / "freeze.json")["sourceReplaySHA256"]
    original_meter = study.native.live.meter

    def meter(work):
        r = original_meter(work)
        if r["primary"]["resetsAt"] != WINDOW:
            raise RuntimeError("Included period changed; reassess the source-only study before further dispatch.")
        return r

    with study.context(out, out.name), patch.object(study.native.live, "meter", meter):
        if not (out / "answers.json").is_file():
            study.answers(out, out.name, True, workers)
        study.answers(out, out.name, False, workers)
        if not (out / "reviews.json").is_file():
            study.grades(out, True, workers)
        study.grades(out, False, workers)
        meters.capture(out.name)
    print(panel, "native complete", design["models"], flush=True)


def report():
    from paired_resource_costs import estimate

    groups = defaultdict(dict)
    origins = {}
    genres = {}
    panel_for = {}
    input_receipts = {}
    exposure = {}
    for panel in PANELS:
        out = stage(panel)
        design, qs = study.verify_seal(out)
        fixture = study.ROOT / design["fixture"]
        owners = {
            a["id"]: study.filehash(fixture / "corpus" / a["sourceDocument"])
            for a in study.read(fixture / "candidates.json")
            if a.get("sourceDocument")
        }
        assert qs.keys() <= owners.keys()
        for qid, q in qs.items():
            key = panel + "-" + qid
            origins[key] = owners[qid]
            genres[key] = q["genre"]
            panel_for[key] = panel
        answers = {(v["tier"], v["id"], v["arm"]): v for v in study.read(out / "answers.json")}
        reviews = study.read(out / "reviews.json")
        assert reviews["answersSHA256"] == study.filehash(out / "answers.json")
        for g in reviews["rows"]:
            t, i, arm = (g[k] for k in ("tier", "id", "arm"))
            q = qs[i]
            groups[t, panel + "-" + i][arm] = dict(
                **{**answers[t, i, arm], **g}, genre=q["genre"], followupCalls=0, sourceTokens=q[arm]["tokens"]
            )
        for z in study.read(out / "source-replay.json")["rows"]:
            exposure[panel + "-" + z["id"], z["arm"]] = z["deliveredProof"]
        input_receipts[panel] = {
            s: study.filehash(out / (s + ".json"))
            for s in ["freeze", "answers", "reviews", "source-replay", "quota-guard"]
        }
    sets = [("all", groups)]
    sets.extend((p, {k: z for k, z in groups.items() if panel_for[k[1]] == p}) for p in PANELS)
    sets.extend((t, {k: z for k, z in groups.items() if k[0] == t}) for t in study.native.MODELS)
    sets.extend((g, {k: z for k, z in groups.items() if genres[k[1]] == g}) for g in sorted(set(genres.values())))
    results = {}
    for label, cohort in sets:
        stats = {}
        for arm in ARMS:
            rs = [v[arm] for v in cohort.values()]
            question_ids = {k[1] for k in cohort}
            covered = [exposure[i, arm] for i in question_ids if exposure[i, arm] is not None]
            stats[arm] = dict(
                n=len(rs),
                questions=len(question_ids),
                supported=sum(z["supported"] for z in rs),
                correct=sum(z["correct"] for z in rs),
                sourceProof=sum(covered),
                sourceProofN=len(covered),
                meanSourceTokens=mean(z["sourceTokens"] for z in rs),
                meanFullTokens=mean(z["usage"]["input_tokens"] + z["usage"]["output_tokens"] for z in rs),
                medianSeconds=median(z["elapsedMs"] for z in rs) / 1000,
            )
        results[label] = dict(
            arms=stats,
            contrast=paired(cohort, ARMS[0], ARMS[1], origins),
            resource=estimate(cohort, origins, genres, ARMS[1], ARMS[0]),
        )
    useful = sum(len(z) for z in groups.values())
    assert useful == 256
    study.write_once(
        POOLED / "results.json",
        dict(
            inputs=input_receipts,
            sourceClusters=len(set(origins.values())),
            cohorts=results,
            method="Paired within source hash, question and model. Original source files can occur in both panels.",
        ),
    )
    print(results["all"]["arms"], results["all"]["contrast"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["prepare", "run", "report"])
    cli.add_argument("panel", nargs="?", choices=PANELS)
    cli.add_argument("--workers", type=int, default=2, choices=[1, 2, 3, 4])
    a = cli.parse_args()
    if a.action == "report":
        report()
    elif not a.panel:
        cli.error("A panel is required")
    elif a.action == "prepare":
        prepare(a.panel)
    else:
        run(a.panel, a.workers)
