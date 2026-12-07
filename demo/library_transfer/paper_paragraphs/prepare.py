"""Reserve untouched paper identities and original human questions before reading their annotations."""

import re
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication import select as prior
from demo.library_transfer.mixed_relationships import selection_common, selection_prose
from demo.library_transfer.paper_overviews.freeze import project
from demo.library_transfer.paper_overviews.select import ARCHIVE, read
from demo.library_transfer.paper_replication import selection as papers

HERE = Path(__file__).resolve().parent
OUT = study.root_for("paper-paragraph-confirmation")
PANELS = {"A": "train", "B": "dev"}


def key(s):
    return study.qc.digest(("independent-paragraph-confirmation-december/" + s).encode())


def file_write(path, value):
    if path.exists():
        assert path.read_bytes() == value
    else:
        path.write_bytes(value)


def history():
    titles, qs, snapshots, _ = prior.history()
    old = papers.exclusions()["ids"]
    titles.update(selection_common.title(x["title"]) for x in study.read(papers.OUT / "inputs/A/selection.json"))
    ids = set(old["paper"])
    roots = [root for pattern in ("*/corpus", "*/*/corpus", "*/*/*/corpus") for root in study.RECORDS.glob(pattern)]
    for root in roots:
        if OUT == root or OUT in root.parents:
            continue
        for f in root.rglob("*"):
            if f.suffix.lower() not in (".md", ".txt") or not f.is_file():
                continue
            digest = study.filehash(f)
            if digest not in snapshots:
                snapshots[digest] = str(f.relative_to(study.ROOT))
            ids.add(f.stem)
            with f.open(errors="replace") as source:
                head = source.readline().strip().lstrip("# ")
            if head:
                titles.add(selection_common.title(head))
    old_qids = set()
    for panel in "AB":
        for row in study.read(papers.OUT / "inputs" / panel / "selection.json"):
            ids.add(row["paper"])
            old_qids.add(row["id"])
            qs.add(selection_common.norm(row["question"]))
            titles.add(selection_common.title(row["title"]))
    for f in study.read(study.root_for("paragraph-transfer") / "neutral.json"):
        titles.add(selection_common.title(f["title"]))
        ids.add(f["upstream"].split("/", 1)[-1])
        qs.update(selection_common.norm(q["question"]) for q in f["questions"])
        old_qids.update(q["id"] for q in f["questions"])
    return titles, qs, snapshots, ids, old_qids


def choose():
    lock = OUT / "selection-lock.json"
    if lock.exists():
        manifest = study.read(lock)
        assert all(study.filehash(study.ROOT / k) == v for k, v in manifest["files"].items())
        return
    OUT.mkdir(exist_ok=True)
    titles, old_q, snaps, ids, old_qids = history()
    ids = set(ids)
    used_anchors = set()
    rows = []
    files = [HERE / "protocol.md", Path(__file__)]
    stats = {}
    for panel, split in PANELS.items():
        docs = read(split)
        counts = Counter(totalPapers=len(docs))
        options = []
        questions = {}
        for pid, p in docs.items():
            name = selection_common.title(p["title"])
            if name in titles or pid in ids or papers.UNSUITABLE.search(p["title"] + " " + p["abstract"]):
                counts["excludedPriorOrOutsideSelectedTopics"] += 1
                continue
            qs = [
                q
                for q in p["qas"]
                if q["question"].strip()
                and q["question_id"] not in old_qids
                and selection_common.norm(q["question"]) not in old_q
                and not papers.UNSUITABLE.search(q["question"])
            ]
            if not qs:
                counts["noFreshQuestion"] += 1
                continue
            options.append(dict(upstream=pid, parts=project(p), title=p["title"]))
            questions[pid] = sorted(qs, key=lambda q: key("question/" + q["question_id"]))
        ordering = sorted(options, key=lambda d: key("file/" + split + "/" + d["upstream"]))
        # The same deterministic order continues in blocks if a candidate repeats an old body.
        kept = []
        for start in range(0, len(ordering), 44):
            batch = ordering[start : start + 44]
            duplicates = selection_prose.historical_bodies(batch, {"sourceSnapshots": snaps})
            for d in batch:
                pid = d["upstream"]
                name = selection_common.title(d["title"])
                anchors = selection_prose.anchors(d)
                if pid in duplicates or name in titles or len(anchors & used_anchors) >= 2:
                    counts["previousBodyOrTitle"] += 1
                    continue
                q = next((q for q in questions[pid] if selection_common.norm(q["question"]) not in old_q), None)
                if q is None:
                    continue
                doc = "paper-" + key(pid)[:14] + ".md"
                corpus = OUT / panel / "corpus"
                corpus.mkdir(parents=True, exist_ok=True)
                raw = "\n".join(d["parts"]).encode()
                f = corpus / doc
                file_write(f, raw)
                pos = 0
                units = []
                for line in d["parts"]:
                    units.append([pos, pos + len(line)])
                    pos += len(line) + 1
                topic = next(
                    (k for k, exp in papers.TOPICS.items() if re.search(exp, d["title"], re.I)), "other original topic"
                )
                kept.append(
                    dict(
                        id=q["question_id"],
                        question=q["question"],
                        document=doc,
                        panel=panel,
                        paper=pid,
                        sourceSplit=split,
                        title=d["title"],
                        sha256=study.filehash(f),
                        units=units,
                        topic=topic,
                        kind=papers.bucket(q["question"]) or "other original question",
                    )
                )
                files.append(f)
                ids.add(pid)
                used_anchors.update(anchors)
                titles.add(name)
                old_q.add(selection_common.norm(q["question"]))
                old_qids.add(q["question_id"])
                if len(kept) == 32:
                    break
            if len(kept) == 32:
                break
        assert len(kept) == 32
        rows.extend(kept)
        counts["reserved"] = len(kept)
        stats[panel] = dict(counts)
        study.write_once(OUT / panel / "neutral.json", kept)
        files.append(OUT / panel / "neutral.json")
    assert len(set(r["paper"] for r in rows)) == len(set(r["id"] for r in rows)) == 64
    study.write_once(
        lock,
        dict(
            archive=study.filehash(ARCHIVE),
            previousRevisions=len(snaps),
            panels=stats,
            files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files},
        ),
    )
    print("Reserved 64 previously unseen paper/question identities", flush=True)


if __name__ == "__main__":
    choose()
