"""Seal independent unscoped eligibility and source-validity decisions before running retrieval."""

from collections import Counter, defaultdict

from .prepare import DEST, FAMILIES, HERE, PANELS, norm, read, save, sha


def finalize():
    corrections = read(HERE / "scope-corrections.json")
    observed_corrections = set()
    combined = []
    all_questions = set()
    all_stems = set()
    document_sets = []
    content_sets = []
    title_sets = []
    for panel in PANELS:
        root = DEST / panel
        candidate = read(root / "candidates.json")
        sources = read(root / "provenance.json")["files"]
        a = read(root / "scope-audit.json")
        b = read(root / "support-audit.json")
        scope = {d["id"]: d for d in a["decisions"]}
        quality = {d["id"]: d for d in b["decisions"]}
        assert len(scope) == len(candidate) and set(quality) == {qid for qid, v in scope.items() if v["eligible"]}
        assert not {z["thread"] for z in a["receipts"]} & {z["thread"] for z in b["receipts"]}
        two_gate = []
        selected = []
        excluded = []
        by_family = defaultdict(Counter)
        roles = defaultdict(Counter)
        for doc, r in sources.items():
            body = (root / "corpus" / doc).read_bytes()
            assert sha(body) == r["sha256"]
            roles[r["genre"]][r["samplingRole"]] += 1
        for q in candidate:
            qid = q["id"]
            doc = q["sourceDocument"]
            assert qid not in all_questions and src_ok(q, doc, sources)
            stem = norm(q["question"])
            assert stem not in all_stems and not stem.startswith("source: ")
            all_stems.add(stem)
            all_questions.add(qid)
            counts = by_family[q["genre"]]
            counts["candidates"] += 1
            status = scope[qid]
            if status["eligible"]:
                counts["scopePassed"] += 1
                validity = quality[qid]
                if qid in corrections:
                    observed_corrections.add(qid)
                if validity["eligible"]:
                    neutral_item = {k: v for k, v in q.items() if k != "sourceDocument"}
                    two_gate.append(neutral_item)
                    counts["twoGatePassed"] += 1
                    if qid not in corrections:
                        counts["accepted"] += 1
                        selected.append(neutral_item)
                        continue
                    decision = "scope/audited_unstated_referent"
                    reason = corrections[qid]
                else:
                    decision = "source/" + validity["status"]
                    reason = validity["reason"]
            else:
                reason = status["reason"]
                decision = "scope/" + ("wrong_source" if status["status"] == "identified" else status["status"])
            excluded.append(dict(id=qid, genre=q["genre"], reason=decision, explanation=reason, sourceDocument=doc))
        save(root / "gold.json", selected)
        save(root / "two-gate.json", two_gate)
        save(root / "exclusions.json", excluded)
        by_doc = Counter(q["sourceDocument"] for q in candidate if q["id"] in {v["id"] for v in selected})
        for genre in FAMILIES:
            for key in ("target", "distractor"):
                roles[genre].setdefault(key, 0)
            for key in ("candidates", "scopePassed", "twoGatePassed", "accepted"):
                by_family[genre].setdefault(key, 0)
        summary = dict(
            panel=panel,
            included=len(selected),
            candidates=len(candidate),
            documents=len(sources),
            words=sum(x["words"] for x in sources.values()),
            uniqueSourcesAnswering=len(by_doc),
            twoQuestionsSameSource=sum(n == 2 for n in by_doc.values()),
            family=by_family,
            samplingRoles=roles,
            exclusionReasons=Counter(d["reason"] for d in excluded),
        )
        save(root / "selection-summary.json", summary)
        inputs = [
            root / p
            for p in [
                "gold.json",
                "provenance.json",
                "candidates.json",
                "scope-audit.json",
                "support-audit.json",
                "exclusions.json",
                "selection-summary.json",
                "two-gate.json",
            ]
        ]
        inputs.extend(sorted((root / "corpus").glob("*.md")))
        content = {str(file.relative_to(root)): sha(file.read_bytes()) for file in inputs}
        for name in [
            "prepare.py",
            "review.py",
            "finalize.py",
            "protocol.md",
            "review-protocol.md",
            "scope-corrections.json",
        ]:
            content["generator/" + name] = sha((HERE / name).read_bytes())
        import json

        agg = sha(json.dumps(content, sort_keys=True, separators=(",", ":")).encode())
        save(root / "lock.json", dict(sha256=agg, files=content))
        combined.append(dict(**summary, sha256=agg))
        document_sets.append({(v["genre"], v["upstreamId"]) for v in sources.values()})
        content_sets.append({v["bodyHash"] for v in sources.values()})
        title_sets.append({" ".join(v["title"].casefold().split()) for v in sources.values()})
    assert observed_corrections == set(corrections)
    assert all(a.isdisjoint(b) for a, b in [document_sets, content_sets, title_sets])
    save(
        DEST / "locks.json",
        dict(
            panels=combined,
            disjointSources=True,
            disjointBodyHashes=True,
            disjointNormalizedTitles=True,
            disjointQuestionStems=True,
            disjointnessAuditSHA256=sha((DEST / "disjointness-audit.json").read_bytes()),
        ),
    )
    print([(p["panel"], p["included"], p["candidates"], p["sha256"]) for p in combined])


def src_ok(q, doc, src):
    assert doc in src and q["genre"] == src[doc]["genre"]
    return all(e["document"] == doc for f in q["facts"] for e in f["evidence"])


if __name__ == "__main__":
    finalize()
