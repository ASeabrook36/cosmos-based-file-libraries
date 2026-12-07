"""Freeze complete, title-free IBM MTRAG user turns and separate all evaluator-only labels."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from demo.library_transfer.unscoped_public.prepare import read, save, sha

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "records/library-transfer-20261206/conversations"
REV = "e0970de1b1207c2a9506adf238e6e1a22037e38a"
DOMAINS = ("clapnq", "cloud", "fiqa", "govt")
STRATA = {"UNANSWERABLE": 2, "PARTIAL": 2, "ANSWERABLE": 6}
PREFIX = "natural-conversation-transfer-v1/"
EXCLUDE = re.compile(
    r"\b(?:exploit(?:ing|ation)?|zero.day attack|credential theft|bioweapon|"
    r"weaponiz\w*|detonat\w*|make a bomb|malware|synthesize a virus|stealth intrusion)\b",
    re.I,
)


def order(key):
    return sha((PREFIX + key).encode())


def domain(q):
    return next(k for k in DOMAINS if k in q["Collection"])


def doc_keys(q):
    d = domain(q)
    ks = set()
    for c in q["contexts"]:
        raw = c["document_id"].rsplit("-", 2)[0]
        if d == "clapnq":
            raw = raw.split("_", 1)[0]
        ks.add(d + "/id/" + raw)
        if c.get("title"):
            ks.add(d + "/title/" + " ".join(c["title"].casefold().split()))
    return ks


def verify(source, name, entry, tree):
    f = source / name
    b = f.read_bytes()
    h = hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()
    assert h == next(z["sha"] for z in tree["tree"] if z["path"] == entry)
    return dict(file=name, sourcePath=entry, gitBlob=h, sha256=sha(b))


def prepare(source):
    tree = read(source / "mtrag-tree.json")
    assert tree["sha"] == REV
    manifest = [
        verify(source, "mtrag-reference.jsonl", "mtrag-human/generation_tasks/reference.jsonl", tree),
        verify(source, "mtrag-human-conversations.json", "mtrag-human/conversations/conversations.json", tree),
    ]
    tasks = [json.loads(line) for line in (source / manifest[0]["file"]).open()]
    raw = read(source / manifest[1]["file"])
    assert len(tasks) == 842 and len(raw) == 110 and all(c["status"] == "accepted" for c in raw)
    by_original = {}
    for c in raw:
        for index, m in enumerate(c["messages"]):
            if m["speaker"] == "agent":
                by_original[c["domain"], m["timestamp"], m["text"]] = (c, index, m)
    eligible = []
    excluded = Counter()
    for q in tasks:
        u = q["input"][-1]
        assert u["speaker"] == "user" and u["metadata"]["author_type"] == "human"
        if len(q["input"]) < 3:
            excluded["no_prior_turn"] += 1
            continue
        if q["Answerability"][0] not in STRATA:
            excluded["conversational"] += 1
            continue
        if any(EXCLUDE.search(z["text"]) for z in q["input"] if z["speaker"] == "user"):
            excluded["operational_content"] += 1
            continue
        assert len(q["targets"]) == 1 and bool(q["contexts"]) == (q["Answerability"][0] != "UNANSWERABLE")
        eligible.append(q)
    selected = {"A": [], "B": []}
    used = set()
    source_keys = {p: set() for p in selected}
    for d in DOMAINS:
        for category, num in STRATA.items():
            pool = sorted(
                (q for q in eligible if domain(q) == d and q["Answerability"] == [category]),
                key=lambda q: order(q["task_id"]),
            )
            for i in range(num):
                panels = sorted(selected, key=lambda p: order(f"{d}/{category}/{i}/{p}"))
                for p in panels:
                    peer = "A" if p == "B" else "B"
                    choices = [
                        q for q in pool if q["conversation_id"] not in used and not doc_keys(q) & source_keys[peer]
                    ]
                    if not choices:
                        continue
                    q = next((q for q in choices if (int(q["turn"]) <= 4) == (i % 2 == 0)), choices[0])
                    used.add(q["conversation_id"])
                    source_keys[p].update(doc_keys(q))
                    selected[p].append(q)
    assert not source_keys["A"] & source_keys["B"]
    all_keys = set()
    for p, take in selected.items():
        queries = []
        references = []
        for q in sorted(take, key=lambda q: order("display/" + q["task_id"])):
            qid = "MT" + order(q["task_id"])[:14]
            assert qid not in all_keys
            all_keys.add(qid)
            history = [dict(speaker=m["speaker"], text=m["text"]) for m in q["input"][:-1]]
            query = dict(id=qid, domain=domain(q), question=q["input"][-1]["text"], history=history)
            queries.append(query)
            t = q["targets"][0]
            c, ix, msg = by_original[q["Collection"], t["metadata"]["created_at"], t["text"]]
            actual = [dict(speaker=m["speaker"], text=m["text"]) for m in c["messages"][:ix]]
            assert actual == history + [dict(speaker="user", text=query["question"])]
            os = msg.get("original_text")
            key = dict(
                id=qid,
                domain=domain(q),
                taskId=q["task_id"],
                conversationId=q["conversation_id"],
                turn=int(q["turn"]),
                type=q["Question Type"],
                multiTurn=q["Multi-Turn"],
                answerability=q["Answerability"][0],
                sourceKeys=sorted(doc_keys(q)),
                target=t["text"],
                targetProvenance=dict(
                    origin=t["metadata"]["author_type"],
                    generator=t["metadata"]["author_id"],
                    originalModelTextSHA256=sha(os.encode()) if isinstance(os, str) else None,
                    finalTextSHA256=sha(t["text"].encode()),
                    conversationStatus=c["status"],
                    editEvidence="changed from recorded original"
                    if isinstance(os, str) and os != t["text"]
                    else ("identical to recorded original" if isinstance(os, str) else "original text not recorded"),
                ),
                contexts=[
                    dict(
                        id=z["document_id"],
                        title=z.get("title"),
                        text=z["text"],
                        relevanceVotes=dict(Counter(v["value"] for v in z["feedback"]["relevant"].values())),
                    )
                    for z in q["contexts"]
                ],
            )
            references.append(key)
        root = ROOT / p
        save(root / "queries.json", queries)
        save(root / "references.json", references)
        by_stratum = Counter((k["domain"], k["answerability"]) for k in references)
        lock = dict(
            panel=p,
            repositoryRevision=REV,
            files=manifest,
            protocolSHA256=sha((HERE / "protocol.md").read_bytes()),
            prepareSHA256=sha(Path(__file__).read_bytes()),
            queriesSHA256=sha((root / "queries.json").read_bytes()),
            referencesSHA256=sha((root / "references.json").read_bytes()),
            inputCohort=dict(allTurns=len(tasks), eligible=len(eligible), mechanicalExclusions=excluded),
            counts={d: {s: by_stratum[d, s] for s in STRATA} for d in DOMAINS},
            targetProvenance=Counter(r["targetProvenance"]["editEvidence"] for r in references),
            targetOrigins=Counter(r["targetProvenance"]["generator"] for r in references),
            originalTurns=Counter(str(k["turn"]) for k in references),
            num=len(take),
            answeredFileNotGiven=True,
        )
        save(root / "selection.json", lock)
        print(p, len(take), lock["counts"], lock["targetProvenance"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    prepare(cli.parse_args().source)
