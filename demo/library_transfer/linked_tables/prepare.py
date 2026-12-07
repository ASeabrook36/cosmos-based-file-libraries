"""Select untouched public table libraries using only source identities, declared links and questions."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, unquote
from urllib.request import urlopen

from demo.library_transfer.eval import study
from demo.library_transfer.natural_questions.prepare import norm

DATA = Path("/private/tmp/library-public-bench")
CACHE = DATA / "hybridqa-corpus"
OUT = study.RECORDS / "linked-tables"
RELEASE = "db22fda8c5951438fade3c69d75b350335ba93b3"
SOURCE = "dc066e1a6d5281511d8b73a6107d5ad2824cc2b2"


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def article(value):
    return norm(unquote(value.removeprefix("/wiki/")).replace("_", " "))


def read_file(key, tree):
    assert key.split("/")[0] in ("tables_tok", "request_tok") and len(key.split("/")) == 2
    wanted = tree[key]
    path = CACHE / (wanted + ".json")
    if not path.is_file():
        address = "https://raw.githubusercontent.com/wenhuchen/WikiTables-WithLinks/" + SOURCE + "/" + quote(key)
        with urlopen(address, timeout=35) as f:
            data = f.read()
        assert git_blob(data) == wanted
        path.write_bytes(data)
    data = path.read_bytes()
    assert git_blob(data) == wanted
    return json.loads(data)


def select():
    CACHE.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    prior = set(study.read(study.RECORDS / "natural-questions/prior-titles.json"))
    for panel in "AB":
        current = study.read(study.RECORDS / "natural-questions" / panel / "documents.json")
        prior.update(norm(item["title"]) for item in current.values())
    for project, filename, wanted in (
        ("WikiTables-WithLinks", "hybridqa-source-tree.json", SOURCE),
        ("HybridQA", "hybridqa-release-tree.json", RELEASE),
    ):
        root = study.read(DATA / filename)
        assert root["sha"] == wanted and not root["truncated"]
        tree = {r["path"]: r["sha"] for r in root["tree"]}
        if project == "WikiTables-WithLinks":
            assets = tree
        else:
            assert git_blob((DATA / "hybridqa-dev.json").read_bytes()) == tree["released_data/dev.traced.json"]
    questions = defaultdict(list)
    for row in study.read(DATA / "hybridqa-dev.json"):
        questions[row["table_id"]].append((row["question_id"], row["question"]))
    groups = {p: [] for p in "AB"}
    seen = {p: set() for p in "AB"}
    titles = set()
    counts = Counter()
    for p in "AB":
        for t in sorted(questions, key=lambda name: sha("mixed-link-v1/" + name)):
            subject = re.sub(r"_\d+$", "", t)
            if (
                "AB"[int(sha("panel/" + subject)[:4], 16) % 2] != p
                or article(subject) in titles
                or article(subject) in prior
            ):
                continue
            keys = [f"{folder}/{t}.json" for folder in ("tables_tok", "request_tok")]
            if not all(k in assets for k in keys):
                counts[p + "/missing"] += 1
                continue
            with ThreadPoolExecutor(2) as pool:
                table, linked = [j.result() for j in [pool.submit(read_file, k, assets) for k in keys]]
            own = {article(table["title"]), *[article(k) for k in linked]}
            if p == "B" and own.intersection(seen["A"]):
                counts["B/overlap"] += 1
                continue
            if article(table["title"]) in prior or article(table["title"]) in titles:
                continue
            qid, q = min(questions[t], key=lambda pair: sha("first/" + pair[0]))
            groups[p].append(
                dict(
                    table=t,
                    title=table["title"],
                    id=qid,
                    question=q,
                    tableBlob=assets[keys[0]],
                    passageBlob=assets[keys[1]],
                )
            )
            seen[p].update(own)
            titles.add(article(table["title"]))
            if len(groups[p]) == 32:
                break
        assert len(groups[p]) == 32
    assert not seen["A"].intersection(seen["B"])
    selection = dict(
        release=RELEASE,
        source=SOURCE,
        protocol=study.filehash(Path(__file__).with_name("protocol.md")),
        program=study.filehash(Path(__file__)),
        counts=dict(counts),
        groups=groups,
        distinctSubjects={p: len(v) for p, v in seen.items()},
        reserve={
            p: [r["id"] for r in sorted(rows, key=lambda r: sha("native/" + r["id"]))[:16]]
            for p, rows in groups.items()
        },
    )
    study.write_once(OUT / "selection.json", selection)
    print(selection["counts"], selection["distinctSubjects"], flush=True)


if __name__ == "__main__":
    select()
