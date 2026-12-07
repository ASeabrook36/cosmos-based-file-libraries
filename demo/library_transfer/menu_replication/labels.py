"""Bind the original human/source reference after the retrieval openings and menus have been locked."""

import csv
import json
import os
import zipfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.capability_panel import prepare, service
from demo.library_transfer.eval import study

from . import bank, select


def make():
    g = study.read(bank.MAIN / "source-gate.json")
    s = study.read(bank.MAIN / "serving-freeze.json")
    assert all(study.filehash(study.ROOT / k) == v for k, v in {**s, **g}.items())
    neutral = study.read(select.OUT / "neutral.json")
    queries = {r["upstreamQuestion"] for r in neutral if r["genre"] == "privacy"}
    privacy_docs = {d["upstream"]: d["parts"] for d in select.privacy()}
    relevant = defaultdict(dict)
    seen = defaultdict(set)
    with (select.DATA / "privacy-train.tsv").open(encoding="utf-8-sig", newline="") as f:
        for z in csv.DictReader(f, delimiter="\t"):
            uid = z["QueryID"]
            if uid in queries:
                i = int(z["SentID"].rsplit("_", 1)[-1])
                seen[uid].add(z["Label"])
                if z["Label"].strip().casefold() == "relevant":
                    relevant[uid][i] = z["Segment"]
    assert set(seen) == queries
    gov = study.read(select.DATA / "d2-train.json")["dial_data"]
    docs = study.read(select.DATA / "d2-doc.json")["doc_data"]
    with zipfile.ZipFile(select.DATA / "contract-nli-original.zip") as z:
        dataset = json.loads(z.read("contract-nli/train.json"))
    ndas = {str(d["id"]): d for d in dataset["documents"]}
    rows = []
    gold = []
    for q in neutral:
        uid = q["upstreamQuestion"]
        family = q["genre"]
        if family == "privacy":
            refs = [dict(line=i + 1, text=t) for i, t in sorted(relevant[uid].items())]
            lines = (select.OUT / "corpus" / q["document"]).read_text().splitlines()
            # Release segments can contain embedded newlines; compare complete original segments at their exact offsets.
            full = privacy_docs[q["upstream"]]
            assert all(full[r["line"] - 1] == r["text"] for r in refs)
            for r in refs:
                r["segmentIndex"] = r.pop("line") - 1
                r["line"] = 1 + sum(t.count("\n") + 1 for t in full[: r["segmentIndex"]])
                if r["text"].strip():
                    assert r["text"].splitlines()[0] == lines[r["line"] - 1]
            if refs:
                target = "\n".join(r["text"] for r in refs)
                rubric = (
                    "Answer the human privacy question completely using the operative policy. The following are "
                    "human-marked relevant source sentences, not a list of independent required claims. Accept "
                    "an equivalent complete answer using any genuinely supporting lines. Do not credit guessing "
                    "the policy’s practices or conflating a provider with its third parties.\n" + target
                )
                kind = "released privacy-relevant sentences"
            else:
                target = "The released privacy annotations identify no relevant policy sentence."
                rubric = (
                    "This intentionally unresolved reference has no positive marked policy sentence. Accept a "
                    "clear disclosure that the source evidence is insufficient when it is. If the cited original "
                    "does support a materially complete answer, accept that alternative. An uncited guess fails."
                )
                kind = "privacy without positive reference"
        elif family == "government":
            _, agency, doc = q["upstream"].split("/", 2)
            dia = next(d for d in gov[agency][doc] if str(d["dial_id"]) == uid)
            u, a = dia["turns"][:2]
            assert u["utterance"] == q["question"] and a["role"] == "agent"
            target = a["utterance"]
            refs = [
                dict(span=str(w["sp_id"]), text=docs[agency][doc]["spans"][str(w["sp_id"])]["text_sp"])
                for w in a["references"]
            ]
            rubric = (
                "Answer the original user question completely within the historical source. The original human "
                "agent reply was "
                + target
                + " . Relevant original agency passages include "
                + " | ".join(r["text"] for r in refs)
                + " . Accept a substantively correct cited alternative. Do not demand details beyond the question "
                "or penalize a grounded correction of an inaccurate conversation reply."
            )
            kind = "human agency reply and its cited source spans"
        else:
            d = ndas[q["upstream"].split("/", 1)[1]]
            item = d["annotation_sets"][0]["annotations"][uid]
            target = item["choice"]
            assert q["question"] == select.CLASSIFY + dataset["labels"][uid]["hypothesis"]
            refs = [
                dict(start=d["spans"][i][0], end=d["spans"][i][1], text=d["text"][slice(*d["spans"][i])])
                for i in item["spans"]
            ]
            rubric = (
                "Classify the expert-written hypothesis using the agreement. Published expert classification is "
                + target
                + ". Accept substantively equivalent labels. A cited clause must support a positive or "
                "contradictory finding. A clear statement that the provided text does not establish the hypothesis "
                "can satisfy an original NotMentioned key. Do not accept guessing or a claim that absence itself "
                "establishes contradiction. Published evidence, where marked, follows. "
                + " | ".join(r["text"] for r in refs)
            )
            kind = "legal expert entailment class"
        rows.append(
            dict(
                id=q["id"],
                upstream=q["upstream"],
                upstreamQuestion=uid,
                document=q["document"],
                question=q["question"],
                family=family,
                referenceKind=kind,
                target=target,
                originalEvidence=refs,
            )
        )
        gold.append(
            {**{k: q[k] for k in ("id", "question", "kind", "genre")}, "answer": target, "facts": [dict(text=rubric)]}
        )
    study.write_once(select.OUT / "original-reference.json", rows)
    study.write_once(select.OUT / "gold.json", gold)
    return gold


def seal():
    gold = make()
    options = study.read(bank.MAIN / "granularity-gate.json")
    jobs = [
        (bank.MAIN, ("static", "verified"), prepare.RULES),
        (bank.ORDINARY, ("flat", "nearby"), study.native.INSTRUCTION),
    ]
    if options["qualified"]:
        jobs.append((bank.DIAG, service.SUPPLEMENT, prepare.RULES))
    fixed = study.read(bank.MAIN / "serving-freeze.json")
    extras = study.read(bank.MAIN / "source-gate.json")
    files = [study.ROOT / k for k in {**fixed, **extras}] + [
        bank.MAIN / "source-gate.json",
        select.OUT / "original-reference.json",
        Path(__file__),
        select.HERE / "run.py",
        select.HERE / "protocol.md",
        *sorted((select.OUT / "corpus").glob("*.md")),
    ]
    for out, arms, instruction in jobs:
        dest = out / "fixture"
        dest.mkdir(exist_ok=True)
        link = dest / "corpus"
        if not link.exists():
            link.symlink_to(os.path.relpath(select.OUT / "corpus", dest), target_is_directory=True)
        assert link.resolve() == (select.OUT / "corpus").resolve()
        ids = {r["id"] for r in study.read(out / "packets.json")}
        study.write_once(dest / "gold.json", [q for q in gold if q["id"] in ids])
        with patch.object(study.native, "INSTRUCTION", instruction):
            study.design(
                SimpleNamespace(stage=out.name, arms=list(arms), cap=1200, seal_file=files, reuse_baselines=None),
                out,
                dest,
            )
        study.write_once(
            out / "freeze.json",
            dict(
                designSHA256=study.filehash(out / "design.json"),
                packetsSHA256=study.filehash(out / "packets.json"),
                sourceFreezeSHA256=study.filehash(bank.MAIN / "source-gate.json"),
            ),
        )
    print("Sealed", [(o.name, len(study.read(o / "packets.json"))) for o, _, _ in jobs], flush=True)


if __name__ == "__main__":
    seal()
