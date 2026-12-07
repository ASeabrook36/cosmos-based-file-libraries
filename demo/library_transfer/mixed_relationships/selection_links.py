"""Sample new linked-table sources from pinned public repositories, before selecting answer keys."""

import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from urllib.request import urlopen

from . import selection_common as c

SOURCE = "dc066e1a6d5281511d8b73a6107d5ad2824cc2b2"
RELEASE = "db22fda8c5951438fade3c69d75b350335ba93b3"
ROOT = c.DATA / "hybridqa-corpus"
STOP = set("a of on the and for at in with to by list from results season club league".split())


def stems(table):
    return set(c.title(re.sub(r"_\d+$", "", table)).split()) - STOP


def load(key, assets):
    wanted = assets[key]
    p = ROOT / (wanted + ".json")
    if not p.exists():
        url = "https://raw.githubusercontent.com/wenhuchen/WikiTables-WithLinks/" + SOURCE + "/" + quote(key)
        with urlopen(url, timeout=40) as f:
            b = f.read()
        assert c.blob(b) == wanted
        tmp = p.with_suffix(".pending")
        tmp.write_bytes(b)
        tmp.replace(p)
    b = p.read_bytes()
    assert c.blob(b) == wanted
    return json.loads(b)


def select():
    lock = c.OUT / "table-selection.json"
    if lock.is_file():
        return
    hist = c.history()
    oldtitle = set(hist["titles"])
    prior_targets = hist["priorLinkedTargets"]
    oldq = set(hist["questions"])
    ids = set(hist["ids"])
    assets = c.read(c.DATA / "hybridqa-source-tree.json")
    release = c.read(c.DATA / "hybridqa-release-tree.json")
    assert (
        assets["sha"] == SOURCE and release["sha"] == RELEASE and not assets["truncated"] and not release["truncated"]
    )
    assets = {r["path"]: r["sha"] for r in assets["tree"]}
    rel = {r["path"]: r["sha"] for r in release["tree"]}
    assert c.blob((c.DATA / "hybridqa-dev.json").read_bytes()) == rel["released_data/dev.traced.json"]
    groups = defaultdict(list)
    for r in c.read(c.DATA / "hybridqa-dev.json"):
        tid, qid, q = r["table_id"], r["question_id"], r["question"]
        if tid in ids or qid in ids or c.norm(q) in oldq:
            continue
        nodes = [(n[1], n[2]) for n in r["answer-node"] if len(n) == 4 and n[3] == "passage" and n[2]]
        if nodes and q.strip() and all(f"{folder}/{tid}.json" in assets for folder in ["tables_tok", "request_tok"]):
            groups[tid].append((qid, q, nodes))
    chosen = {p: [] for p in "AB"}
    subjects = {p: set() for p in "AB"}
    taken_titles = set()
    taken_q = set(oldq)
    counts = Counter()
    for p in "AB":
        other = "B" if p == "A" else "A"
        prospective = [t for t in groups if "AB"[int(c.order("table-panel", re.sub(r"_\d+$", "", t))[:8], 16) % 2] == p]
        ranked = sorted(prospective, key=lambda t: c.order("linked-table", t))
        looked = set()
        for role, limit in [("question", 20), ("distractor", 5)]:
            if role == "distractor":
                target = [stems(v["table"]) for v in chosen[p]]
                ranked = sorted(
                    prospective, key=lambda t: (-max(len(stems(t) & s) for s in target), c.order("table-distractor", t))
                )
            n = 0
            for tid in ranked:
                stem = c.title(re.sub(r"_\d+$", "", tid))
                if tid in looked or stem in oldtitle or stem in prior_targets or stem in taken_titles:
                    continue
                looked.add(tid)
                keys = [f"{d}/{tid}.json" for d in ["tables_tok", "request_tok"]]
                with ThreadPoolExecutor(2) as pool:
                    fs = [pool.submit(load, k, assets) for k in keys]
                    tab, linked = [f.result() for f in fs]
                topic = c.title(tab["title"])
                own = {topic, *[c.title(k) for k in linked]}
                if topic in oldtitle or topic in prior_targets or topic in taken_titles or own & subjects[other]:
                    counts[p + "/historical-or-cross-panel-overlap"] += 1
                    continue
                candidates = []
                for qid, q, nodes in groups[tid]:
                    if c.norm(q) in taken_q:
                        continue
                    real = []
                    for (i, j), target in nodes:
                        if (
                            0 <= i < len(tab["data"])
                            and 0 <= j < len(tab["data"][i])
                            and target in tab["data"][i][j][1]
                            and linked.get(target, "").strip()
                        ):
                            real.append(target)
                    if real:
                        candidates.append((qid, q))
                if not candidates:
                    continue
                qid, q = min(candidates, key=lambda r: c.order("table-question", r[0]))
                r = dict(
                    table=tid,
                    title=tab["title"],
                    tableBlob=assets[keys[0]],
                    passageBlob=assets[keys[1]],
                    role=role,
                    overlapWithEarlierTableTargets=sorted({k for k in linked if c.title(k) in prior_targets}),
                    subjectTokens=sorted(stems(tid)),
                )
                if role == "question":
                    r.update(id=qid, question=q)
                    taken_q.add(c.norm(q))
                chosen[p].append(r)
                subjects[p].update(own)
                taken_titles.update((topic, stem))
                n += 1
                print(p, role, n, flush=True)
                if n == limit:
                    break
            assert n == limit, (p, role, n)
    assert not subjects["A"] & subjects["B"]
    c.write(
        lock,
        dict(
            source=SOURCE,
            release=RELEASE,
            protocol=c.digest((c.CODE / "protocol.md").read_bytes()),
            selector=c.digest((c.CODE / "selection_links.py").read_bytes()),
            counts=dict(counts),
            groups=chosen,
            subjectCounts={k: len(v) for k, v in subjects.items()},
        ),
    )


if __name__ == "__main__":
    select()
