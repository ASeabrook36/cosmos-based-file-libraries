"""Freeze disjoint authentic narrative and ordinary article libraries before building mention relationships."""

import hashlib
import json
import re
import zipfile
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication import select as prior
from demo.library_transfer.mixed_relationships import selection_common, selection_prose
from demo.library_transfer.paper_replication.selection import UNSUITABLE

HERE = Path(__file__).resolve().parent
DATA = Path("/private/tmp/library-public-bench")
OUT = study.RECORDS / "prose-references"
QUOREF = DATA / "quoref-train-dev-v0.1.zip"
SQUAD = DATA / "squad-train-v1.1.json"
QUOREF_HASH = "aacde0863c04ba6e9ab46995ea844a5b0c6cea58a77ab6fd86a128e33a3ad8fb"
SQUAD_HASH = "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955"
EXCLUDE = re.compile(
    r"\b(?:assassi\w*|weapons?|gunpowder|murder\w*|explosi\w*|kidnap\w*|pathogen\w*|intrusion|exploit\w*)\b", re.I
)


def order(s):
    return hashlib.sha256(("source-mentions/20261206/" + s).encode()).hexdigest()


def run():
    assert study.filehash(QUOREF) == QUOREF_HASH and study.filehash(SQUAD) == SQUAD_HASH
    history, questions, snapshots, _ = prior.history()
    for r in study.read(study.RECORDS / "paragraph-transfer/neutral.json"):
        history.add(selection_common.title(r["title"]))
        questions.update(selection_common.norm(q["question"]) for q in r["questions"])
    with zipfile.ZipFile(QUOREF) as archive:
        raw = {
            p: json.loads(archive.read(f"quoref-train-dev-v0.1/quoref-{split}-v0.1.json"))["data"]
            for p, split in (("A", "dev"), ("B", "train"))
        }
    squad = study.read(SQUAD)["data"]
    candidates = []
    for family, items in (("quoref", raw["A"] + raw["B"]), ("squad", squad)):
        for item in items:
            title = selection_common.title(item["title"].replace("_", " "))
            candidates.append(
                dict(upstream=order(family + title)[:18], parts=[p["context"] for p in item["paragraphs"]])
            )
    prior_bodies = selection_prose.historical_bodies(candidates, {"sourceSnapshots": snapshots})
    used_bodies = set()
    for panel in "AB":
        base = OUT / panel
        docs, labels, queries = {}, [], []
        for fam, items in (("quoref", raw[panel]), ("squad", squad)):
            count = 0
            for item in sorted(items, key=lambda v: order(panel + fam + v["title"])):
                title = item["title"].replace("_", " ")
                unit = selection_common.title(title)
                if unit in history:
                    continue
                paras = [p["context"] for p in item["paragraphs"]]
                body = "\n\n".join(paras)
                if not body or UNSUITABLE.search(title + "\n" + body) or EXCLUDE.search(title + "\n" + body):
                    continue
                doc = order(fam + unit)[:18]
                sha = study.qc.digest(body.encode())
                if sha in snapshots or sha in used_bodies:
                    continue
                if doc in prior_bodies:
                    continue
                pending = []
                for n, para in enumerate(item["paragraphs"]):
                    for q in para["qas"]:
                        qnorm = selection_common.norm(q["question"])
                        if qnorm not in questions and not (UNSUITABLE.search(qnorm) or EXCLUDE.search(qnorm)):
                            pending.append((order(panel + q["id"]), n, q))
                if not pending:
                    continue
                pending.sort()
                first = pending[0]
                others = [r for r in pending[1:] if r[1] != first[1] and r[2]["question"] != first[2]["question"]]
                second = others or [r for r in pending[1:] if r[2]["question"] != first[2]["question"]]
                chosen = [first, *second[:1]] if fam == "quoref" or others else [first]
                docs[doc] = dict(title=title, text=body, sha256=sha, source=item.get("url"))
                for _, n, q in chosen:
                    qid = order(fam + q["id"])[:20]
                    queries.append(dict(id=qid, question=q["question"]))
                    offset = sum(len(t) + 2 for t in paras[:n])
                    witnesses = []
                    for a in q["answers"]:
                        lo = offset + a["answer_start"]
                        hi = lo + len(a["text"])
                        provided = a["answer_start"]
                        status = "publisher"
                        if body[lo:hi] != a["text"]:
                            matches = list(re.finditer(re.escape(a["text"]), paras[n])) if a["text"] else []
                            if len(matches) == 1:
                                lo, hi = offset + matches[0].start(), offset + matches[0].end()
                                status = "unique-exact-text"
                            else:
                                lo = hi = None
                                status = "unresolved"
                        witnesses.append(dict(start=lo, end=hi, text=a["text"], status=status, suppliedStart=provided))
                    labels.append(dict(id=qid, family=fam, document=doc, sourceQuestion=q["id"], spans=witnesses))
                    questions.add(selection_common.norm(q["question"]))
                history.add(unit)
                used_bodies.add(sha)
                count += 1
                if count == 24:
                    break
            assert count == 24
        study.write_once(base / "documents.json", docs)
        study.write_once(base / "questions.json", queries)
        study.write_once(base / "labels.json", labels)
        reserve = []
        for family in ("quoref", "squad"):
            selected = set()
            for r in sorted(labels, key=lambda v: order("native" + v["id"])):
                if r["family"] == family and r["document"] not in selected:
                    selected.add(r["document"])
                    reserve.append(r["id"])
                if len(selected) == 8:
                    break
        study.write_once(
            base / "selection.json",
            dict(
                protocol=study.filehash(HERE / "protocol.md"),
                implementation=study.filehash(Path(__file__)),
                originalArchives=[QUOREF_HASH, SQUAD_HASH],
                files=len(docs),
                questions=len(queries),
                inputs={k: study.filehash(base / k) for k in ("documents.json", "questions.json", "labels.json")},
                reserved=reserve,
            ),
        )
        print(panel, len(docs), len(queries), flush=True)


if __name__ == "__main__":
    run()
