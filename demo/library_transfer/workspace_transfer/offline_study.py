"""Prospective sampling, source normalization and paired local inference for frozen workspace libraries."""

import argparse
import fcntl
import gzip
import json
from collections import defaultdict
from pathlib import Path
from time import sleep

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.workspace_build import index as pilot_index

from . import offline

PILOT = ("product_manager", "backend_developer")
FRESH = ("logistics_manager", "operations_manager", "researcher")
ARMS = ("flat190", "near190", "agent")
SEED = "offline-workspace-source-v1"
CAP = 1900
PILOT_DIGESTS = {
    "backend_developer":"2eb3ea3d98e997af814796f672b585d2e886282a985e5bd548ab0e9a5ccefe9c",
    "product_manager":"507058e018c8c8d6948023656beedb39e7de411b3edb370e2f81bc228dae2a50",
}


def sha(*parts):
    return offline.digest(json.dumps(parts, ensure_ascii=False, separators=(",", ":")))


def read_lines(path):
    with gzip.open(path, "rt") as f:
        for line in f:
            yield json.loads(line)


def choose(rows, panel, count):
    groups = defaultdict(list)
    for r in rows:
        if r["safe"] and r["strict"]:
            groups[str(r["scenario"])].append(r["id"])
    order = sorted(groups, key=lambda g: sha(SEED, panel, g))
    lists = {g: sorted(groups[g], key=lambda i: sha(SEED, panel, g, i)) for g in order}
    out = []
    for pos in range(max(map(len, lists.values()), default=0)):
        for g in order:
            if pos < len(lists[g]):
                out.append(dict(id=lists[g][pos], scenario=g))
            if len(out) == count:
                return out
    return out


def reserve(stage):
    pilot = stage in ("pilot","activated")
    root = study.RECORDS / ("workspace-build" if pilot else "workspace-transfer")
    panels = PILOT if pilot else FRESH
    cap = 6 if stage == "pilot" else 30
    for p in panels:
        assert (root / p / "packets.jsonl.gz").is_file(), f"{p}: awaiting all primary whole-library packets"
    result = {}
    inputs = {}
    for p in panels:
        if pilot:
            d = root / p / "scoped/directories.json"
            dirs = study.read(d)
            qs = study.read(root / p / "queries.json")
            rows = [dict(id=q["id"], scenario=dirs[q["id"]], safe=True, strict=True) for q in qs]
        else:
            d = root / p / "evaluator/eligibility.json"
            rows = study.read(d)
        if stage == "activated":
            trial = study.RECORDS / "workspace-transfer/development" / p / "offline-evidence.jsonl.gz"
            assert study.filehash(trial) == PILOT_DIGESTS[p]
            issued = {r["id"] for r in read_lines(trial) if r["arms"]["agent"]["text"].startswith("[V1]")}
            result[p] = [dict(id=r["id"],scenario=r["scenario"]) for r in rows if r["id"] in issued]
            assert len(result[p]) == len(issued)
        else:
            result[p] = choose(rows, p, cap)
            assert len(result[p]) == min(cap, sum(r["strict"] and r["safe"] for r in rows))
        inputs[p] = dict(
            eligibilitySHA=study.filehash(d),
            population=len(rows),
            strictSafe=sum(r["strict"] and r["safe"] for r in rows),
            packetSHA=study.filehash(root / p / "packets.jsonl.gz"),
        )
    lock = dict(
        stage=stage,
        seed=SEED,
        panels=result,
        inputs=inputs,
        sourceOnlyEligible=True,
        protocol=study.filehash(Path(__file__).with_name("offline_protocol.md")),
    )
    study.write_once(offline.OUT / stage / "sample.json", lock)
    return root, lock


def pilot_docset(panel):
    return json.loads(
        gzip.decompress((pilot_index.CACHE / "local-index-v1" / panel / "documents.json.gz").read_bytes())
    )


def pilot_view(receipt, docs):
    parts = []
    sources = []
    for idx, block in enumerate(receipt["blocks"], 1):
        d = docs[block[0][0]]
        assert all(r[0] == block[0][0] for r in block)
        text = "\n".join(d["text"][a:b] for _, a, b in block)
        label = f"S{idx}"
        parts.append(f"[{label}] {d['title']}\n{text}")
        sources.append(
            dict(
                citation=label,
                document=d["title"],
                revision=d["revision"],
                sourceId=d["id"],
                spans=[[a, b] for _, a, b in block],
            )
        )
    text = "\n\n".join(parts)
    assert offline.digest(text) == receipt["visibleSHA256"] and tokens(text) == receipt["tokens"]
    return dict(text=text, sources=sources, tokens=receipt["tokens"])


def collect(stage, mode):
    base, lock = reserve(stage)
    keys = defaultdict(dict)
    out = offline.OUT / stage
    for p, selected in lock["panels"].items():
        ids = {r["id"] for r in selected}
        target = base / p / "offline-evidence.jsonl.gz"
        if mode == "all":
            if stage in ("pilot","activated"):
                target = study.RECORDS / "workspace-transfer/development" / p / target.name
                assert study.filehash(target) == PILOT_DIGESTS[p]
            assert target.is_file(), f"{p}: normalized source packets are not available yet"
            for r in read_lines(target):
                if r["id"] not in ids:
                    continue
                arms = r["arms"]
                if arms.get("proposal") and arms.get("agent"):
                    assert arms["proposal"]["text"] == arms["agent"]["text"]
                for arm in ARMS:
                    v = arms.get(arm, arms.get("proposal") if arm == "agent" else None)
                    assert v and v["tokens"] <= CAP and v["tokens"] == tokens(v["text"]), (r["id"], arm)
                    keys[p, r["id"]][arm] = dict(question=r["question"], arm=arm, view=v)
        else:
            assert stage == "pilot"
            docs = pilot_docset(p)
            qs = {r["id"]: r["question"] for r in study.read(base / p / "queries.json")}
            for r in read_lines(base / p / "packets.jsonl.gz"):
                i = r["id"]
                if i not in ids:
                    continue
                for arm in ARMS[:2]:
                    keys[p, i][arm] = dict(question=qs[i], arm=arm, view=pilot_view(r["arms"][f"{CAP}/{arm}"], docs))
        assert sum(k[0] == p for k in keys) == len(ids)
    records = []
    for (p, i), arms in keys.items():
        for arm, r in arms.items():
            v = r["view"]
            uid = sha("workspace-physical-v1", r["question"], v["text"])
            # Source provenance may use an alternate JSON schema on a later pilot export.
            # The complete visible text, question and printed citation markers bind answer identity.
            records.append(
                dict(
                    panel=p,
                    id=i,
                    arm=arm,
                    key=uid,
                    question=r["question"],
                    text=v["text"],
                    sourceTokens=v["tokens"],
                    sources=v["sources"],
                )
            )
    target = out / (mode + "-inputs.json.gz")
    payload = gzip.compress(
        json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(), mtime=0
    )
    if target.is_file():
        assert gzip.decompress(target.read_bytes()) == gzip.decompress(payload)
    else:
        tmp = target.with_suffix(".part")
        tmp.write_bytes(payload)
        tmp.replace(target)
    return records


def physical(stage, mode, size, wait=False):
    while True:
        try:
            rows = collect(stage, mode)
            break
        except (FileNotFoundError, AssertionError) as e:
            if not wait:
                raise
            if isinstance(e, AssertionError) and not ("awaiting" in str(e) or "not available" in str(e)):
                raise
            sleep(20)
    root = offline.OUT / stage
    by = {r["key"]: r for r in rows}
    saved = {}
    with (root / ("writer-" + size + ".lock")).open("a+") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX)
        order = sorted(by, key=lambda k: sha("physical-answer-order", size, k))
        pending = [k for k in order if not (root / "answers" / size / (k + ".json")).is_file()]
        if pending:
            with offline.LocalModel(size) as model:
                for n, k in enumerate(pending, 1):
                    r = by[k]
                    prompt = "Question:\n" + r["question"] + "\n\nWorkspace evidence:\n" + r["text"]
                    got = model.run(offline.INSTRUCTIONS, prompt)
                    got.update(
                        key=k,
                        questionSHA=offline.digest(r["question"]),
                        evidenceSHA=offline.digest(r["text"]),
                        assets=model.assets,
                        answeringPrompt=offline.digest(offline.INSTRUCTIONS),
                        deviceRequested="auto",
                    )
                    study.write_once(root / "answers" / size / (k + ".json"), got)
                    if n % 10 == 0:
                        print(stage, size, n, "/", len(pending), "physical answers", flush=True)
        for k in order:
            f = root / "answers" / size / (k + ".json")
            r = study.read(f)
            assert r["key"] == k and r["evidenceSHA"] == offline.digest(by[k]["text"])
            saved[k] = study.filehash(f)
    study.write_once(
        root / (mode + "-" + size + "-answers.json"),
        dict(
            physical=saved,
            sample=study.filehash(root / "sample.json"),
            inputs=study.filehash(root / (mode + "-inputs.json.gz")),
            logical=[dict(id=r["id"], panel=r["panel"], arm=r["arm"], key=r["key"]) for r in rows],
        ),
    )
    print(stage, mode, size, len(rows), "logical /", len(saved), "physical complete", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["pilot", "strict","activated"])
    p.add_argument("mode", choices=["ordinary", "all"])
    p.add_argument("size", choices=["small", "large", "prepare"])
    p.add_argument("--wait", action="store_true")
    a = p.parse_args()
    if a.size == "prepare":
        collect(a.stage, a.mode)
    else:
        physical(a.stage, a.mode, a.size, a.wait)
