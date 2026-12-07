"""Write neutral active-file questions and a source-only reconstruction of previously unseen originals."""

from collections import defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.meeting.run import question_id
from demo.library_transfer.menu_replication import select as previous
from demo.library_transfer.mixed_relationships import selection_common, selection_prose
from demo.library_transfer.paper_overviews.freeze import project
from demo.library_transfer.paper_overviews.select import ARCHIVE, read
from demo.library_transfer.paper_replication import selection as paper

from .fetch import CACHE, DATA, HERE, OUT, h

SQUAD = DATA / "squad-train-v1.1.json"
SQUAD_HASH = "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955"
UNSAFE = paper.UNSUITABLE


def sample_sources():
    assert study.filehash(SQUAD) == SQUAD_HASH
    old_titles, _, snapshots, _ = previous.history()
    for tag in ("capability-library-files", "menu-public-files"):
        for doc, v in study.read(study.root_for(tag) / "selection.json")["sources"].items():
            old_titles.add(selection_common.title(v["title"]))
            p = study.root_for(tag) / "corpus" / doc
            snapshots[study.filehash(p)] = str(p.resolve().relative_to(study.ROOT))
    hist = paper.exclusions()["ids"]
    old_papers = set(hist["paper"])
    old_fingerprints = set(hist["title"])
    for tag in "AB":
        for q in study.read(paper.OUT / "inputs" / tag / "selection.json"):
            old_papers.add(q["paper"])
        for p in (paper.OUT / "inputs" / tag / "corpus").glob("*.md"):
            snapshots[study.filehash(p)] = str(p.resolve().relative_to(study.ROOT))
    for p in (study.RECORDS / "natural-questions").glob("*/corpus/*.md"):
        body = p.read_text()
        first = body.splitlines()[0].lstrip("# ")
        old_titles.add(selection_common.title(first))
        snapshots[study.filehash(p)] = str(p.resolve().relative_to(study.ROOT))
    candidates = []
    for d in study.read(SQUAD)["data"]:
        title = d["title"].replace("_", " ")
        uid = "squad/" + d["title"]
        if selection_common.title(title) in old_titles or UNSAFE.search(title):
            continue
        parts = [x["context"] for x in d["paragraphs"]]
        qs = []
        for i, x in enumerate(d["paragraphs"]):
            options = [(q["id"], q["question"]) for q in x["qas"] if not UNSAFE.search(q["question"])]
            if options:
                k, q = min(options, key=lambda v: h(uid + "/" + v[0]))
                qs.append((k, q, i))
        if qs:
            candidates.append(dict(family="squad", upstream=uid, title=title, parts=parts, questions=qs))
    for i, d in read("train").items():
        title = d["title"]
        uid = "qasper/" + i
        if (
            i in old_papers
            or paper.sig(title) in old_fingerprints
            or selection_common.title(title) in old_titles
            or UNSAFE.search(title)
        ):
            continue
        qs = [
            (q["question_id"], q["question"], None)
            for q in d["qas"]
            if q["question"].strip() and not UNSAFE.search(q["question"])
        ]
        if qs:
            candidates.append(dict(family="qasper", upstream=uid, title=title, parts=project(d), questions=qs))
    duplicates = selection_prose.historical_bodies(candidates, {"sourceSnapshots": snapshots})
    eligible = [d for d in candidates if d["upstream"] not in duplicates]
    selected = []
    seen = set()
    titles = set()
    for fam in ("squad", "qasper"):
        count = 0
        for d in sorted((t for t in eligible if t["family"] == fam), key=lambda t: h(t["upstream"])):
            k = selection_common.title(d["title"])
            a = selection_prose.anchors(d)
            if k in titles or len(a & seen) >= 2:
                continue
            titles.add(k)
            seen.update(a)
            selected.append({**d, "panel": "AB"[count % 2]})
            count += 1
            if count == 32:
                break
        assert count == 32
    for meta in study.read(OUT / "transcript-provenance.json")["files"]:
        original = study.read(CACHE / meta["path"])
        raw = [d for d in original["specific_query_list"] if d["query"].strip() and not UNSAFE.search(d["query"])]
        count = defaultdict(int)
        qs = []
        for ix, d in enumerate(original["specific_query_list"]):
            text = d["query"]
            count[text] += 1
            if d in raw:
                qs.append((question_id(meta["path"], text, count[text]), text, ix))
        d = dict(
            panel=meta["panel"],
            family="qmsum",
            upstream=meta["path"],
            title=meta["path"].split("/")[-1],
            domain=meta["domain"],
            questions=qs,
            parts=[s["speaker"] + ": " + s["content"] for s in original["meeting_transcripts"]],
        )
        assert qs
        selected.append(d)
    return selected, len(snapshots), len(duplicates)


def main():
    if (OUT / "neutral-lock.json").exists():
        d = study.read(OUT / "neutral-lock.json")
        assert all(study.filehash(study.ROOT / k) == v for k, v in d["files"].items())
        return
    selected, prior, duplicates = sample_sources()
    corpus = OUT / "corpus"
    corpus.mkdir(exist_ok=True)
    rows = []
    files = [HERE / "protocol.md", HERE / "select.py", OUT / "transcript-provenance.json"]
    for v in selected:
        file = v["family"] + "-" + h(v["upstream"])[:14] + ".txt"
        p = corpus / file
        pieces = v["parts"]
        text = "\n".join(pieces)
        assert all(isinstance(x, str) for x in pieces)
        if p.exists():
            assert p.read_bytes().decode() == text
        else:
            p.write_bytes(text.encode())
        offsets = []
        off = 0
        for part in pieces:
            offsets.append([off, off + len(part)])
            off += len(part) + 1
        ordered = sorted(v["questions"], key=lambda t: h(v["upstream"] + "/" + t[0]))[:4]
        rows.append(
            dict(
                panel=v["panel"],
                family=v["family"],
                upstream=v["upstream"],
                title=v["title"],
                domain=v.get("domain"),
                document=file,
                sha256=study.filehash(p),
                units=offsets,
                questions=[dict(id=x[0], question=x[1], sourceIndex=x[2]) for x in ordered],
            )
        )
        files.append(p)
    study.write_once(OUT / "neutral.json", rows)
    files.append(OUT / "neutral.json")
    study.write_once(
        OUT / "neutral-lock.json",
        dict(
            squadOfficial="https://rajpurkar.github.io/SQuAD-explorer/dataset/train-v1.1.json",
            squadSHA256=study.filehash(SQUAD),
            qasperSHA256=study.filehash(ARCHIVE),
            qmsumSource=study.filehash(OUT / "transcript-provenance.json"),
            priorSources=prior,
            excludedByHistoricalBody=duplicates,
            files={str(p.resolve().relative_to(study.ROOT)): study.filehash(p) for p in files},
        ),
    )
    print(
        "Fresh sources",
        dict((k, sum(r["family"] == k for r in rows)) for k in ("squad", "qasper", "qmsum")),
        "questions",
        sum(len(r["questions"]) for r in rows),
        flush=True,
    )


if __name__ == "__main__":
    main()
