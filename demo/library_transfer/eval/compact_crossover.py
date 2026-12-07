"""Seal, run, and independently replay the serial crossover for native answering time and token use."""

import argparse
import hashlib
import itertools
import os
import random
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, median, quantiles

import numpy as np

from demo.library_transfer.allocator import CompactReader
from demo.library_transfer.reader import DenseEncoder, Engine

from . import study

STAGE = "compact-timing"
PANELS = ("primary", "external-a")
ARMS = ("flat", "structure", "compact")
SEED = 720261206


def seal():
    root = study.root_for(STAGE)
    chosen = []
    packet_hashes = {}
    for panel in PANELS:
        p = study.root_for("compact-" + panel)
        _, packets = study.verify_seal(p)
        groups = defaultdict(list)
        for qid, r in packets.items():
            groups[r["genre"]].append(qid)
        for genre, ids in sorted(groups.items()):
            qid = min(ids, key=lambda x: hashlib.sha256(f"{SEED}|{panel}|{x}".encode()).digest())
            chosen.append(dict(panel=panel, genre=genre, id=qid))
            for arm in ARMS:
                packet_hashes[f"{panel}/{qid}/{arm}"] = study.qc.digest(packets[qid][arm]["text"].encode())
    assert len(chosen) == 12
    rng = random.Random(SEED)
    rng.shuffle(chosen)
    permutations = list(itertools.permutations(ARMS))
    jobs = []
    for wave in (1, 2):
        collection = []
        for i, item in enumerate(chosen):
            for t, tier in enumerate(study.native.MODELS):
                order = permutations[(i + 3 * t) % len(permutations)]
                collection.append(
                    {**item, "wave": wave, "tier": tier, "arms": list(order if wave == 1 else reversed(order))}
                )
        rng.shuffle(collection)
        jobs.extend(collection)
    for tier in study.native.MODELS:
        for wave in (1, 2):
            orders = Counter(tuple(j["arms"]) for j in jobs if j["tier"] == tier and j["wave"] == wave)
            assert len(orders) == 6 and set(orders.values()) == {2}
    files = [
        Path(__file__),
        Path(study.native.__file__),
        Path(study.native.live.__file__),
        Path(study.qc.__file__),
        study.HERE / "study.py",
    ]
    files.extend(p for folder in ("reader", "allocator") for p in (study.TRIAL / folder).glob("*.py"))
    d = dict(
        seed=SEED,
        models=study.native.MODELS,
        arms=ARMS,
        independentQuestions=len(chosen),
        waves=2,
        scope=(
            "Serial real search and fresh Codex completion with an identical answer prompt. One hash-selected "
            "question per family in each of two panels, with mirrored orders."
        ),
        selection=chosen,
        jobs=jobs,
        files={str(p.resolve().relative_to(study.ROOT)): study.filehash(p) for p in files},
        prompt=study.native.INSTRUCTION,
        packetHashes=packet_hashes,
        parentFreezes={p: study.filehash(study.root_for("compact-" + p) / "freeze.json") for p in PANELS},
    )
    # JSON converts tuples to arrays. Keep an identical plan across live and offline processes.
    d["arms"] = list(ARMS)
    study.write_once(root / "design.json", d)
    return root, d


def summary(rows):
    keys = (
        "evidenceTokens",
        "answerPromptTokens",
        "providerInput",
        "cachedInput",
        "providerOutput",
        "providerTotal",
        "lookupMs",
        "modelMs",
        "totalMs",
        "guardDispatchArchiveMs",
    )
    metrics = {}
    for k in keys:
        vs = [v[k] for v in rows if v[k] is not None]
        metrics[k] = (
            dict(
                n=len(vs),
                mean=round(mean(vs), 2),
                p50=round(median(vs), 2),
                p95=round(quantiles(vs, n=100, method="inclusive")[94], 2),
            )
            if len(vs) > 1
            else dict(n=len(vs))
        )
    return metrics


def execute(live):
    root, d = seal()
    for panel in PANELS:
        p = study.root_for("compact-" + panel)
        assert (p / "compact-comparison.json").exists(), "Complete both source/answer audits before timing"
    if live:
        study.native.preflight()
    indexed = {}
    start = time.perf_counter()
    rows = []
    with DenseEncoder() as enc:
        try:
            for panel in PANELS:
                p = study.root_for("compact-" + panel)
                info, packets = study.verify_seal(p)
                e = Engine(study.ROOT / info["fixture"] / "corpus", enc)
                indexed[panel] = e, CompactReader(e), packets
                first = next(q["id"] for q in d["selection"] if q["panel"] == panel)
                for a in ARMS:
                    q = packets[first]["question"]
                    if a == "compact":
                        indexed[panel][1].packet(q)
                    else:
                        e.packet(q, a)
            if live and not (root / "setup.json").exists():
                study.write_once(
                    root / "setup.json",
                    dict(
                        coldLocalIntakeAndWarmupsMs=(time.perf_counter() - start) * 1000,
                        buildAndWarmupEmbeddings=enc.inferred,
                        loadBefore=os.getloadavg(),
                        startUTC=datetime.now(UTC).isoformat(),
                    ),
                )
            for job in d["jobs"]:
                panel, qid, tier = job["panel"], job["id"], job["tier"]
                e, c, packets = indexed[panel]
                q = packets[qid]["question"]
                for pos, a in enumerate(job["arms"], 1):
                    tag = f"timing/w{job['wave']}/{panel}/{tier}/{qid}-{a}"
                    archive = root / "observations" / (tag + ".json")
                    began = time.perf_counter()
                    v = c.packet(q) if a == "compact" else e.packet(q, a)
                    assert v["text"] == packets[qid][a]["text"] and v["sources"] == packets[qid][a]["sources"]
                    assert study.qc.digest(v["text"].encode()) == d["packetHashes"][f"{panel}/{qid}/{a}"]
                    prompt = study.native.prompt(q, v["text"])
                    had = (root / "sessions" / tag / "receipt.json").exists()
                    rec = study.native.session(tag, prompt, study.native.live.FINAL, d["models"][tier], live)
                    elapsed = (time.perf_counter() - began) * 1000
                    provider = rec["usage"]
                    stable = dict(
                        panel=panel,
                        id=qid,
                        tier=tier,
                        arm=a,
                        wave=job["wave"],
                        position=pos,
                        genre=job["genre"],
                        evidenceTokens=v["tokens"],
                        answerPromptTokens=study.native.tokens(prompt),
                        providerInput=provider["input_tokens"],
                        cachedInput=provider["cached_input_tokens"],
                        providerOutput=provider["output_tokens"],
                        providerTotal=provider["input_tokens"] + provider["output_tokens"],
                        thread=rec["thread"],
                        receipt=tag,
                        modelMs=sum(z["elapsedMs"] for z in rec["attempts"]),
                        promptSHA256=rec["inputSHA256"],
                    )
                    if not archive.exists():
                        if not live:
                            raise RuntimeError(f"No wall-clock observation for existing receipt {tag}")
                        study.write_once(
                            archive,
                            {
                                **stable,
                                "lookupMs": None if had else v["retrievalMs"],
                                "totalMs": None if had else elapsed,
                                "guardDispatchArchiveMs": None
                                if had
                                else elapsed - v["retrievalMs"] - stable["modelMs"],
                                "wallClockObserved": not had,
                                "utc": datetime.now(UTC).isoformat(),
                            },
                        )
                    row = study.read(archive)
                    assert all(row[k] == v for k, v in stable.items())
                    rows.append(row)
                if live:
                    print("Timing", job["wave"], panel, tier, qid, len(rows), flush=True)
        finally:
            for e, _, _ in indexed.values():
                e.close()
    assert len(rows) == 144 and len({v["thread"] for v in rows}) == 144
    by_group = {}
    pairs = {}
    for tier in d["models"]:
        for a in ARMS:
            cases = [r for r in rows if r["tier"] == tier and r["arm"] == a]
            by_group[tier + "/" + a] = summary(cases)
        for base in ("flat", "structure"):
            groups = defaultdict(dict)
            for r in rows:
                if r["tier"] == tier:
                    groups[r["panel"], r["id"], r["wave"]][r["arm"]] = r
            pairs[tier + "/compact-minus-" + base] = {}
            for k in ("lookupMs", "modelMs", "totalMs", "evidenceTokens", "providerTotal"):
                ds = defaultdict(list)
                for (panel, qid, _), v in groups.items():
                    if v["compact"][k] is not None and v[base][k] is not None:
                        ds[(panel, qid)].append(v["compact"][k] - v[base][k])
                differences = [v for group in ds.values() for v in group]
                if not differences:
                    continue
                rng = np.random.default_rng(SEED)
                draws = []
                for panel in PANELS:
                    qmeans = [mean(vs) for (p, _), vs in ds.items() if p == panel]
                    if qmeans:
                        draws.append(rng.choice(qmeans, size=(10000, len(qmeans)), replace=True))
                interval = np.quantile(np.hstack(draws).mean(axis=1), [0.025, 0.975])

                pairs[tier + "/compact-minus-" + base][k] = dict(
                    mean=round(mean(differences), 2),
                    questionClusterMean95=[round(float(v), 2) for v in interval],
                    pairs=len(differences),
                    median=round(median(differences), 2),
                    lower=sum(v < 0 for v in differences),
                    equal=sum(v == 0 for v in differences),
                    higher=sum(v > 0 for v in differences),
                )
    result = dict(
        rows=len(rows),
        repeatedQuestions=12,
        armsPerQuestionTierWave=3,
        designSHA256=study.filehash(root / "design.json"),
        metrics=by_group,
        paired=pairs,
    )
    study.write_once(root / "outcomes.json", result)
    print("Verified", len(rows), "fresh crossover receipts", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seal", "run", "verify"))
    args = parser.parse_args()
    if args.action == "seal":
        root, d = seal()
        print("Frozen", len(d["selection"]), len(d["jobs"]) * 3, study.filehash(root / "design.json"))
    else:
        with study.context(study.root_for(STAGE), STAGE):
            execute(args.action == "run")
