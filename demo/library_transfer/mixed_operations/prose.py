"""Select unmodified released article and paper questions independently of search, answer and source rank."""

import hashlib
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication import select as historic
from demo.library_transfer.mixed_relationships import selection_common
from demo.library_transfer.paper_overviews import freeze
from demo.library_transfer.paper_overviews import select as papers
from demo.library_transfer.paper_replication.selection import UNSUITABLE
from demo.library_transfer.prose_references import prepare as articles

HERE = Path(__file__).resolve().parent
OUT = study.root_for("mixed-operations")
N_TARGET = 8
N_DISTRACT = 8


def order(text):
    return hashlib.sha256(("mixed-original-prose-A-B-1207/" + text).encode()).hexdigest()


def prior():
    titles, questions, _, _ = historic.history()
    for pattern in ("*/*/corpus/*.md", "*/inputs/*/corpus/*.md", "*/corpus/*.md"):
        for p in study.RECORDS.glob(pattern):
            with p.open(errors="replace") as f:
                title = f.readline().strip().lstrip("# ")
            if title:
                titles.add(selection_common.title(title))
    for panel in "AB":
        src = study.RECORDS / "prose-references" / panel
        for name in ("documents.json", "library.json"):
            if (src / name).exists():
                doc = study.read(src / name)
                for d in doc.values() if isinstance(doc, dict) else doc:
                    if isinstance(d, dict):
                        titles.add(selection_common.title(d.get("title", "")))
        for d in study.read(src / "questions.json"):
            questions.add(selection_common.norm(d["question"]))
    # Neutral prior question manifests contain no retrieved content or reference answers.
    for pattern in ("*/questions.json", "*/*/questions.json", "*/*/neutral.json"):
        for p in study.RECORDS.glob(pattern):
            if OUT in p.parents:
                continue
            rows = study.read(p)
            if isinstance(rows, list):
                questions.update(
                    selection_common.norm(r["question"])
                    for r in rows
                    if isinstance(r, dict) and isinstance(r.get("question"), str)
                )
    return titles, questions


def choices(panel):
    if panel == "A":
        assert study.filehash(articles.SQUAD) == articles.SQUAD_HASH
        return {x["title"]: x for x in study.read(articles.SQUAD)["data"]}
    assert study.filehash(papers.ARCHIVE) == "a28fdf966db827bcee3d873107d6b6669864fb7ca8fbf73a192f5e39191bdb5a"
    return papers.read("train")


def body(panel, p):
    if panel == "A":
        return "\n\n".join(r["context"] for r in p["paragraphs"])
    return "\n".join(freeze.project(p))


def answers(panel, q):
    if panel == "A":
        return list(dict.fromkeys(a["text"] for a in q["answers"]))
    options = []
    for r in q["answers"]:
        a = r["answer"]
        if a["unanswerable"]:
            continue
        value = a["free_form_answer"] or " / ".join(a["extractive_spans"])
        if not value and a["yes_no"] is not None:
            value = "Yes" if a["yes_no"] else "No"
        if value and value not in options:
            options.append(value)
    return options


def run():
    if (OUT / "prose-selection.json").exists():
        return
    titles, questions = prior()
    locked = {}
    for panel in "AB":
        src = choices(panel)
        base = OUT / panel / "prose"
        (base / "originals").mkdir(parents=True, exist_ok=True)
        ds, qs, keys = [], [], []
        retained = []
        for name in sorted(src, key=lambda k: order(panel + k)):
            p = src[name]
            title = p["title"].replace("_", " ") if panel == "A" else p["title"]
            text = body(panel, p)
            norm = selection_common.title(title)
            if norm in titles or UNSUITABLE.search(text) or articles.EXCLUDE.search(text):
                continue
            items = [q for para in p["paragraphs"] for q in para["qas"]] if panel == "A" else p["qas"]
            good = [
                q
                for q in items
                if selection_common.norm(q["question"]) not in questions
                and not (UNSUITABLE.search(q["question"]) or articles.EXCLUDE.search(q["question"]))
            ]
            if not good:
                continue
            doc = "p" + order(panel + name)[:18]
            fp = base / "originals" / (doc + ".txt")
            fp.write_bytes(text.encode())
            ds.append(
                dict(id=doc, title=title, textPath="originals/" + fp.name, originalId=name, sha256=study.filehash(fp))
            )
            titles.add(norm)
            if len(qs) < N_TARGET:
                q = min(good, key=lambda x: order(panel + x["question"]))
                qid = "q" + order(q["question"])[:18]
                qs.append(dict(id=qid, question=q["question"]))
                retained.append((qid, q, doc, p))
                questions.add(selection_common.norm(q["question"]))
            if len(ds) == N_TARGET + N_DISTRACT:
                break
        assert len(qs) == N_TARGET and len(ds) == N_TARGET + N_DISTRACT
        study.write_once(base / "documents.json", ds)
        study.write_once(base / "questions.json", qs)
        # Selection and sources are committed before inspecting the selected answers.
        for qid, q, doc, p in retained:
            options = answers(panel, q)
            if panel == "A":
                evidence = [s["context"] for s in p["paragraphs"] if any(v["id"] == q["id"] for v in s["qas"])]
            else:
                evidence = list(dict.fromkeys(e for a in q["answers"] for e in a["answer"]["evidence"]))
            keys.append(
                dict(
                    id=qid,
                    targetIds=[doc],
                    alternatives=options,
                    answer=" OR ".join(options) or "The publisher supplied no affirmative answer.",
                    evidence=evidence,
                )
            )
        study.write_once(base / "eval.json", keys)
        locked[panel] = {
            name: study.filehash(base / name) for name in ("documents.json", "questions.json", "eval.json")
        }
    study.write_once(
        OUT / "prose-selection.json",
        dict(
            panels=locked,
            protocol=study.filehash(HERE / "protocol.md"),
            program=study.filehash(Path(__file__)),
            archive=[articles.SQUAD_HASH, study.filehash(papers.ARCHIVE)],
        ),
    )


if __name__ == "__main__":
    run()
