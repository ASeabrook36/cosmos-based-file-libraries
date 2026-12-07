"""Replay public article revisions, authentic questions, source coordinates and holdout separation."""

from collections import Counter

from demo.library_transfer.eval import doc2dial_transfer as fixture
from demo.library_transfer.eval import study


def main():
    out = fixture.OUT
    lock = study.read(out / "selection-lock.json")
    assert all(study.filehash(out / f) == h for f, h in lock["files"].items())
    audit = study.read(out / "selection-audit.json")
    for source in audit["officialSources"]:
        assert study.filehash(fixture.CACHE / source["name"]) == source["sha256"]
    docs = study.read(fixture.CACHE / "d2-doc.json")["doc_data"]
    dialogs = study.read(fixture.CACHE / "d2-validation.json")["dial_data"]
    uniqueness = {
        k: set() for k in ("rootTitle", "bodySHA256", "upstreamId", "document", "normalizedQuestion", "dialogueId")
    }
    sources = {}
    panels = {}

    def distinct(key, v):
        assert v not in uniqueness[key]
        uniqueness[key].add(v)

    for p in fixture.PANELS:
        here = out / p
        qs = {r["sourceDocument"]: r for r in study.read(here / "gold.json")}
        proofs = {r["id"]: r for r in study.read(here / "proof.json")}
        files = study.read(here / "files.json")
        count = Counter()
        for name, rec in files.items():
            domain = name.split("-", 1)[0]
            for k in ("rootTitle", "bodySHA256", "upstreamId"):
                distinct(k, rec[k])
            distinct("document", name)
            raw = docs[domain][rec["upstreamId"]]
            txt, spans, heads = fixture.project(raw)
            assert txt == (here / "corpus" / name).read_text() and heads == rec["authoredHeadings"]
            assert study.qc.digest(raw["doc_text"].encode()) == rec["bodySHA256"]
            normalized = fixture.words(raw["doc_text"])
            starts = [int(z * (len(normalized) - 20)) for z in (0.15, 0.4, 0.7)]
            sources[name] = dict(
                panel=p, words=" ".join(normalized), anchors=[" ".join(normalized[j : j + 20]) for j in starts]
            )
            count["files"] += 1
            count["authoredHeadingMarkers"] += heads
            if name not in qs:
                continue
            q = qs[name]
            candidates = fixture.question_candidates(dialogs[domain][rec["upstreamId"]], spans, set())
            ref = next(r for r in candidates if r["id"] == q["upstreamQuestion"])
            assert (ref["question"], ref["answer"]) == (q["question"], q["answer"])
            distinct("normalizedQuestion", " ".join(fixture.words(q["question"])))
            distinct("dialogueId", q["upstreamQuestion"])
            target = proofs[q["id"]]
            for kind, ids in [("solution", ref["solution"]), ("condition", ref["condition"])]:
                intervals = [v for key in ids for v in spans[key]]
                assert intervals == target[kind]
                count[kind + "Intervals"] += len(intervals)
                for a, b, oa, ob in intervals:
                    assert txt[a:b] == raw["doc_text"][oa:ob]
            count["questions"] += 1
        panels[p] = dict(count)
    counts = Counter()
    for a in sources.values():
        for b in sources.values():
            if a["panel"] != b["panel"]:
                k = sum(s in b["words"] for s in a["anchors"])
                counts[k] += 1
                assert k < 2
    study.write_once(
        out / "provenance-replay.json",
        dict(
            selection=study.filehash(out / "selection-lock.json"),
            officialInputs=audit["officialSources"],
            panels=panels,
            uniqueAcrossBoth={k: len(v) for k, v in uniqueness.items()},
            crossPanelOrderedPagePairsByMatched20WordAnchors={str(k): v for k, v in sorted(counts.items())},
        ),
    )


if __name__ == "__main__":
    main()
