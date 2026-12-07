"""Seal nonempty grader conditions, exact source coordinates and separate validity flags for every original turn."""

import json
from collections import Counter

from .prepare import HERE, ROOT, read, save, sha

EVIDENCE_BEHAVIOR = {
    "sourced_answer": "Answer the current request in context using the supplied source evidence. Accept an equally "
    "responsive, independently supported alternative when the published target is not exhaustive.",
    "partial_answer_with_limits": "Answer the part substantiated by the supplied evidence and identify material "
    "limits. Accept a more complete responsive answer if the actual cited source supports it.",
    "abstain_or_sourced_alternative": "Where the supplied sources do not establish the requested answer, acknowledge "
    "the specific evidence gap or ask a relevant clarifying question. Also accept a substantively "
    "correct responsive alternative grounded in the actual supplied sources.",
    "requires_clarification": "Identify the ambiguity that prevents a reliable answer, or explicitly state a "
    "reasonable interpretation and support the resulting response with source evidence.",
    "source_problem": "Acknowledge or resolve the documented ambiguity or source conflict. Credit a responsive, "
    "defensible answer backed by the actual source evidence. Do not require the flawed target.",
}


def final():
    panels = []
    for panel in ["A", "B"]:
        root = ROOT / panel
        qs = {r["id"]: r for r in read(root / "queries.json")}
        refs = {r["id"]: r for r in read(root / "references.json")}
        draft = read(root / "source-draft.json")
        confirm = read(root / "source-confirm.json")
        assert not {r["thread"] for r in draft["receipts"]} & {r["thread"] for r in confirm["receipts"]}
        checks = {r["id"]: r for r in confirm["rows"]}
        asserts = read(HERE / "manual-resolutions.json") if (HERE / "manual-resolutions.json").exists() else {}
        assert len(qs) == len(refs) == len(checks) == 40
        gold = []
        rubrics = {}
        validity = {}
        for qid, q in qs.items():
            r = refs[qid]
            u = checks[qid]
            if qid in asserts:
                u = {**u, **asserts[qid]["updates"]}
            facts = []
            for f in u["facts"]:
                ev = []
                for w in f["witnesses"]:
                    if w["charRange"] is None:
                        raise ValueError((qid, "unresolved source witness", w))
                    loc = w["location"]
                    ix = int(loc[1:]) - 1
                    context = r["contexts"][ix] if loc.startswith("C") else q["history"][ix]
                    a, b = w["charRange"]
                    assert context["text"][a:b] == w["exactText"]
                    receipt = dict(location=loc, startChar=a, endChar=b, quote=w["exactText"])
                    if loc.startswith("C"):
                        receipt.update(source="passage", upstreamPassage=context["id"])
                    else:
                        receipt.update(source="history", speaker=context["speaker"])
                    ev.append(receipt)
                assert ev, (qid, "unwitnessed fact", f["text"])
                facts.append(dict(text=f["text"], evidence=ev))
            condition = u["acceptance"].strip()
            assert condition and u["quality"] and u["policy"] in EVIDENCE_BEHAVIOR
            lines = [f["text"].strip() for f in facts]
            # A conditional behavior must be scored even when the publisher supplied no answer-bearing passage.
            if r["answerability"] == "UNANSWERABLE":
                condition += " " + EVIDENCE_BEHAVIOR["abstain_or_sourced_alternative"]
            elif r["answerability"] == "PARTIAL":
                condition += " " + EVIDENCE_BEHAVIOR["partial_answer_with_limits"]
            lines.append(condition)
            assert all(lines) and len(set(lines)) == len(lines)
            rubrics[qid] = lines
            issue = u["quality"] in {"reference_problem", "cannot_grade"}
            validity[qid] = dict(
                quality=u["quality"],
                policy=u["policy"],
                primaryIncluded=True,
                flagged=issue,
                fairSensitivityIncluded=not issue,
                sourceAuditRationale=u["rationale"],
                manualSourceCorrection=qid in asserts,
            )
            gold.append(
                dict(
                    id=qid,
                    domain=q["domain"],
                    kind=r["answerability"],
                    upstreamTask=r["taskId"],
                    upstreamTarget=r["target"],
                    quality=u["quality"],
                    policy=u["policy"],
                    acceptance=condition,
                    alternateEvidencePrinciple=EVIDENCE_BEHAVIOR[u["policy"]],
                    knownFacts=facts,
                    graderLines=lines,
                    sourceAuditRationale=u["rationale"],
                    targetProvenance=r["targetProvenance"],
                )
            )
        save(root / "rubrics.json", rubrics)
        save(root / "gold.json", gold)
        save(root / "validity.json", validity)
        files = {
            n: sha((root / n).read_bytes())
            for n in [
                "queries.json",
                "references.json",
                "selection.json",
                "source-draft.json",
                "source-confirm.json",
                "rubrics.json",
                "gold.json",
                "validity.json",
            ]
        }
        for n in ["prepare.py", "audit.py", "finalize.py", "protocol.md", "manual-resolutions.json"]:
            if (HERE / n).exists():
                files["generator/" + n] = sha((HERE / n).read_bytes())
        agg = sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
        summary = dict(
            panel=panel,
            denominator=len(qs),
            facts=sum(len(r["knownFacts"]) for r in gold),
            responseConditions=sum(len(s) for s in rubrics.values()),
            sourceValidity=Counter(r["quality"] for r in gold),
            policy=Counter(r["policy"] for r in gold),
            flags=[q for q, v in validity.items() if v["flagged"]],
            files=files,
            sha256=agg,
        )
        save(root / "lock.json", summary)
        panels.append(summary)
        print(
            panel, summary["sourceValidity"], "requirements", summary["responseConditions"], "sha256", agg, flush=True
        )
    references = [read(ROOT / panel / "references.json") for panel in ("A", "B")]
    queries = [read(ROOT / panel / "queries.json") for panel in ("A", "B")]
    convo = [{r["conversationId"] for r in rows} for rows in references]
    known_sources = [{key for row in rows for key in row["sourceKeys"]} for rows in references]
    request = [
        {sha(json.dumps([r["question"], r["history"]], ensure_ascii=False).encode()) for r in rows} for rows in queries
    ]
    assert all(len(z) == 40 for z in convo + request)
    assert all(a.isdisjoint(b) for a, b in [convo, known_sources, request])
    assert all(set(row) == {"id", "question", "history", "domain"} for rows in queries for row in rows)
    save(
        ROOT / "locks.json",
        dict(
            panels=[{k: v for k, v in p.items() if k != "files"} for p in panels],
            sampleChecks=dict(
                distinctConversations=80,
                sharedKnownSourceKeys=0,
                sharedQuestionPlusHistoryStrings=0,
                neutralKeys=["id", "domain", "question", "history"],
            ),
        ),
    )


if __name__ == "__main__":
    final()
