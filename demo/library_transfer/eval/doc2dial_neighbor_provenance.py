"""Verify the original-source spans, first-turn questions and cross-panel subject separation for four agencies."""

from collections import Counter

from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import doc2dial_transfer as projection
from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships.selection_common import blob


def run():
    official_docs = projection.CACHE / "d2-doc.json"
    revision = {r["name"]: r["sha"] for r in study.read(projection.CACHE / "doc2dial-v.json")}
    assert blob(official_docs.read_bytes()) == revision["doc2dial_doc.json"]
    docs = study.read(official_docs)["doc_data"]
    globals_seen = {key: set() for key in ("file", "rootTitle", "bodySHA256", "dialogue", "normalizedQuestion")}
    stats = []
    inputs = {"docsSHA256": study.filehash(official_docs), "docsGitBlob": blob(official_docs.read_bytes())}
    observed = []
    article_details = {}
    for label, source in trial.SOURCES.items():
        split = "validation" if label == "original" else "train"
        dialogs_file = projection.CACHE / f"d2-{split}.json"
        git_name = f"doc2dial_dial_{split}.json"
        assert blob(dialogs_file.read_bytes()) == revision[git_name]
        dialogs = study.read(dialogs_file)["dial_data"]
        lock = study.read(source / "selection-lock.json")
        assert all(study.filehash(source / f) == h for f, h in lock["files"].items())
        inputs[label] = dict(
            split=split,
            dialogueSHA256=study.filehash(dialogs_file),
            dialogueGitBlob=revision[git_name],
            sourceLock=study.filehash(source / "selection-lock.json"),
        )
        for panel in "AB":
            d = source / panel
            files = study.read(d / "files.json")
            qs = {q["sourceDocument"]: q for q in study.read(d / "gold.json")}
            proof = {r["id"]: r for r in study.read(d / "proof.json")}
            counts = Counter()
            for key, rec in files.items():
                domain = key.split("-", 1)[0]
                raw = docs[domain][rec["upstreamId"]]
                txt, marks, num = projection.project(raw)
                assert study.qc.digest(raw["doc_text"].encode()) == rec["bodySHA256"]
                assert txt == (d / "corpus" / key).read_text() and num == rec["authoredHeadings"]
                row = {"file": key, "rootTitle": rec["rootTitle"], "bodySHA256": rec["bodySHA256"]}
                counts["files"] += 1
                counts["headings"] += num
                counts["filesUnderTwoHeadings"] += num < 2
                words = projection.words(raw["doc_text"])
                anchors = []
                for pos in (0.15, 0.4, 0.7):
                    i = max(0, int(pos * (len(words) - 20)))
                    if len(words) >= 20:
                        anchors.append(" ".join(words[i : i + 20]))
                observed.append((label + panel, " ".join(words), set(anchors)))
                article_details[label + panel, " ".join(words)] = dict(
                    file=key, title=rec["upstreamId"], role=rec["role"], question=qs.get(key, {}).get("id")
                )
                if key in qs:
                    q = qs[key]
                    expected = proof[q["id"]]
                    lookup = projection.question_candidates(dialogs[domain][rec["upstreamId"]], marks, set())
                    original = next(r for r in lookup if r["id"] == q["upstreamQuestion"])
                    assert (q["question"], q["answer"]) == (original["question"], original["answer"])
                    row.update(
                        dialogue=q["upstreamQuestion"], normalizedQuestion=" ".join(projection.words(q["question"]))
                    )
                    for field in ("solution", "condition"):
                        spans = [s for aid in original[field] for s in marks[aid]]
                        assert expected[field] == spans
                        counts[field + "Ranges"] += len(spans)
                        for i, j, x, y in spans:
                            assert txt[i:j] == raw["doc_text"][x:y]
                    counts["questions"] += 1
                for col, value in row.items():
                    assert value not in globals_seen[col], (col, key, value)
                    globals_seen[col].add(value)
            stats.append(dict(study=label, panel=panel, **counts))
    matches = Counter()
    near = []
    related = []
    for label, source_body, anchors in observed:
        for second, body, _ in observed:
            if second != label:
                n = sum(a in body for a in anchors)
                matches[n] += 1
                if n >= 2:
                    near.append(dict(source=label, destination=second, matchingOriginalBodyAnchors=n))
                    related.append(
                        dict(
                            source=article_details[label, source_body],
                            destination=article_details[second, body],
                            sharedAnchors=sorted(a for a in anchors if a in body),
                        )
                    )
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "provenance-replay.json",
        dict(
            inputs=inputs,
            panels=stats,
            distinctFields={k: len(v) for k, v in globals_seen.items()},
            crossPanelOrderedPairsSharing20WordSourceAnchors={str(k): v for k, v in sorted(matches.items())},
            pairsSharingTwoOrMore=near,
        ),
    )
    study.write_once(
        study.root_for("doc2dial-neighbor-transfer") / "cross-file-boilerplate.json",
        dict(
            criterion="At least two of three sampled 20-word anchors from one original appear in the other article.",
            orderedPairs=related,
        ),
    )
    print(stats, matches, flush=True)


if __name__ == "__main__":
    run()
