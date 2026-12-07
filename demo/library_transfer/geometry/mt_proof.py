"""Test whether one of the published conversational sources can justify a previously dispersed full answer."""

import argparse
import json
from collections import defaultdict

from demo.library_transfer.conversation_source.audit import align

from .census import BASE, OUT, read, save, sha
from .short_proof import CHECK, P1, P2, PROPOSE, execute, study


def inputs():
    base = {(x["panel"], x["id"]): x for x in read(OUT / "base-rows.json") if x["panel"].startswith("MTRAG-")}
    result = []
    for p in "AB":
        root = BASE / "conversations" / p
        qr = {r["id"]: r for r in read(root / "queries.json")}
        refs = {r["id"]: r for r in read(root / "references.json")}
        for q in read(root / "gold.json"):
            qid = q["id"]
            z = base["MTRAG-" + p, qid]
            if z["geometry"] in ("fits_190", "no_external_positive_witness", "unknown_source_key"):
                continue
            groups = defaultdict(list)
            for c in refs[qid]["contexts"]:
                ident = c["id"].rsplit("-", 2)[0]
                parent = ident.split("_", 1)[0] if q["domain"] == "clapnq" else ident
                groups[parent].append(c)
            for parent, cs in groups.items():
                k = sha(("mt-proof/" + p + "/" + qid + "/" + parent).encode())[:13]
                result.append(
                    dict(
                        panel=p,
                        id=qid,
                        blind=k,
                        parent=parent,
                        contexts=cs,
                        question=qr[qid]["question"],
                        history=qr[qid]["history"],
                        facts=[f["text"] for f in q["knownFacts"]],
                        target=q["upstreamTarget"],
                        acceptance=q["acceptance"],
                    )
                )
    return result


def select():
    r = inputs()
    rows = [dict(panel=q["panel"], id=q["id"], candidate=q["blind"], parent=q["parent"]) for q in r]
    save(OUT / "conversation-proof-selection.json", rows)
    print(len(r), "single-source alternatives across", len({q["id"] for q in r}), "question IDs", flush=True)


def propose(verify):
    cases = {q["blind"]: q for q in inputs()}
    assert len(cases) == len(read(OUT / "conversation-proof-selection.json"))
    jobs = []
    for p in "AB":
        groups = defaultdict(list)
        # Do not disclose another original source document proposed for the same user question.
        for q in cases.values():
            if q["panel"] == p:
                groups[q["id"]].append(q)
        while any(groups.values()):
            layer = [v.pop(0) for v in groups.values() if v]
            for i in range(0, len(layer), 3):
                block = layer[i : i + 3]
                data = []
                for q in block:
                    data.append(
                        dict(
                            id=q["blind"],
                            question=q["question"],
                            history=q["history"],
                            target=q["target"],
                            requiredFacts=q["facts"],
                            acceptance=q["acceptance"],
                            numberedPassages=[dict(line=i, text=c["text"]) for i, c in enumerate(q["contexts"], 1)],
                        )
                    )
                rule = P1.replace(
                    "complete numbered archival document", "numbered published passage excerpts belonging to each case"
                )
                rule += (
                    "\nEach case has one original source. "
                    "Check whether those excerpts alone establish the complete responsive answer. "
                    "Prior conversation may resolve references but prior agent claims are not external evidence. "
                    "If the source cannot establish it, return zero proofs."
                )
                jobs.append((p, rule + "\n" + json.dumps(data, ensure_ascii=False), {z["blind"] for z in block}))

    def one(job):
        p, prompt, ids = job
        path = "mt-propose-" + sha(prompt.encode())[:15]
        rec = study.native.session(path, prompt, PROPOSE, study.JUDGE, not verify)
        rr = rec["decision"]["cases"]
        assert sorted(r["id"] for r in rr) == sorted(ids)
        rows = []
        for r in rr:
            q = cases[r["id"]]
            proofs = []
            for j, proof in enumerate(r["proofs"]):
                spans = []
                missing = []
                for w in proof["spans"]:
                    n = w["line"]
                    if not 1 <= n <= len(q["contexts"]):
                        missing.append(w)
                        continue
                    c = q["contexts"][n - 1]
                    ct = c["text"]
                    pos = align(ct, w["quote"])
                    if pos is None or (w["quote"] and ct.count(w["quote"]) > 1):
                        missing.append(w)
                        continue
                    a, b = pos
                    spans.append(dict(upstreamPassage=c["id"], startChar=a, endChar=b, quote=ct[a:b]))
                proofs.append(
                    dict(id=sha((q["blind"] + "/choice/" + str(j)).encode())[:14], spans=spans, missing=missing)
                )
            rows.append(dict(panel=p, id=q["id"], candidate=q["blind"], note=r["note"], proofs=proofs))
        return rows, dict(panel=p, receipt=path, thread=rec["thread"])

    results = []
    receipts = []
    for rr, rec in execute(jobs, one, verify):
        results.extend(rr)
        receipts.append(rec)
    save(OUT / "conversation-proof-proposals.json", dict(rows=results, receipts=receipts))
    print(len(results), "source candidates", sum(len(z["proofs"]) for z in results), "proposed proofs", flush=True)


def check(verify):
    qmap = {q["blind"]: q for q in inputs()}
    old = read(OUT / "conversation-proof-proposals.json")
    prior = {r["thread"] for r in old["receipts"]}
    grouped = defaultdict(lambda: defaultdict(list))
    for row in old["rows"]:
        q = qmap[row["candidate"]]
        for proof in row["proofs"]:
            if proof["missing"] or not proof["spans"]:
                continue
            group = grouped[row["panel"]][row["id"]]
            group.append(
                dict(
                    id=proof["id"],
                    question=q["question"],
                    history=q["history"],
                    target=q["target"],
                    requiredFacts=q["facts"],
                    acceptance=q["acceptance"],
                    source=[s["quote"] for s in proof["spans"]],
                )
            )
    jobs = []
    for p, groups in grouped.items():
        while any(groups.values()):
            layer = [v.pop(0) for v in groups.values() if v]
            for i in range(0, len(layer), 4):
                block = layer[i : i + 4]
                rule = (
                    P2 + "\nHistory identifies the subject; "
                    "do not treat unsupported earlier agent assertions as independent sources for external facts."
                )
                jobs.append((p, rule + "\n" + json.dumps(block, ensure_ascii=False), {z["id"] for z in block}))

    def one(job):
        p, prompt, ids = job
        path = "mt-check-" + sha(prompt.encode())[:15]
        rec = study.native.session(path, prompt, CHECK, study.JUDGE, not verify)
        rr = rec["decision"]["proofs"]
        assert rec["thread"] not in prior and sorted(r["id"] for r in rr) == sorted(ids)
        return rr, dict(panel=p, receipt=path, thread=rec["thread"])

    decisions = {}
    receipts = []
    for rr, rec in execute(jobs, one, verify):
        receipts.append(rec)
        for r in rr:
            assert r["id"] not in decisions
            decisions[r["id"]] = r
    save(OUT / "conversation-proof-verification.json", dict(decisions=decisions, receipts=receipts))
    print(len(decisions), "proofs checked", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("phase", choices=["select", "propose", "check"])
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.phase == "select":
        select()
    else:
        (propose if a.phase == "propose" else check)(a.verify)
