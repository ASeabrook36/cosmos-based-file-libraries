"""Audit exact nonanswers and probe the historical judge on locked, candidate-only substitutions."""

import argparse
from collections import Counter, defaultdict
import fcntl
import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import wire

from . import interactive, offline, offline_grades

OUT = study.RECORDS / "workspace-judge-controls"
PROTOCOL = Path(__file__).with_name("judge_controls.md")
SUBSTITUTES = {"marker": "sufficient", "abstain": "I cannot answer this question from the supplied evidence."}
EMPTY = {
    "", "sufficient", "insufficient", "answered", "unanswered", "abstain", "abstained",
    "insufficient evidence", "insufficient information", "i don't know", "i do not know",
    "i cannot answer this question from the supplied evidence",
}
STATUS_QUESTION = re.compile(r"\b(?:is|are|was|were)\b.{0,90}\b(?:sufficient|insufficient)\b", re.I)
SEED = "worksurface-neutral-candidate-controls-v1"


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split()).strip(" .!?\n")


def diagnosed(card):
    candidate = norm(re.sub(r"\(cited excerpt\)", "", card["candidate"], flags=re.I))
    if candidate not in EMPTY:
        return None
    if candidate and candidate == norm(card["reference"]):
        return None
    if candidate in {"sufficient", "insufficient"} and STATUS_QUESTION.search(card["question"]):
        return None
    return candidate or "(empty)"


def inputs(stage):
    stat = offline.OUT / stage
    chooser = interactive.RESULT / stage
    paths = {
        "static": (stat/"all-readout.md", stat/"evaluator/all-scored.json", stat/"evaluator/all-cards.json"),
        "interactive": (chooser/"readout.md", chooser/"evaluator/scored.json", chooser/"evaluator/cards.json"),
    }
    for parts in paths.values():
        if not all(p.is_file() for p in parts):
            raise FileNotFoundError("Both canonical scored readouts are required for stage " + stage)
    if stage == "strict":
        from .freeze import verify
        verify()
    return paths


def select(cards):
    ranked = []
    for mode, pool in cards.items():
        for k, c in pool.items():
            if not c["citedExcerpts"] or (not c["reference"] and c["reference"] != 0):
                continue
            if norm(c["reference"]) in EMPTY or STATUS_QUESTION.search(c["question"]):
                continue
            ranked.append((sha(SEED + "/" + mode + "/" + k), mode, k, c["question"]))
    used = set()
    selected = defaultdict(list)
    for _, mode, k, question in sorted(ranked):
        if len(selected[mode]) == 4 or question in used:
            continue
        used.add(question)
        selected[mode].append(k)
    return dict(selected)


def observe(rows, cards, mode):
    counts = defaultdict(Counter)
    flags = []
    for r in rows:
        card = cards[r["card"]]
        tag = diagnosed(card)
        primary = bool(r["supported"])
        evidence = bool(r["sourceFull"] if mode == "static" else r["grounded"])
        official = bool(r["official"])
        for cut in ("all", r["arm"], r["tier"] + "/" + r["arm"]):
            v = counts[cut]
            v["logical"] += 1
            v["supported"] += primary
            v["evidenceFull"] += evidence
            v["official"] += official
            v["exactNonanswer"] += tag is not None
            v["nonanswerSupported"] += primary and tag is not None
            v["nonanswerEvidenceFull"] += evidence and tag is not None
            v["nonanswerOfficial"] += official and tag is not None
            v["supportedExcludingExactNonanswers"] += primary and tag is None
        if tag is not None and (primary or evidence or official):
            flags.append(dict(id=r["id"], card=r["card"], arm=r["arm"], tier=r["tier"], observed=tag,
                              credited=dict(supported=primary,evidenceFull=evidence,official=official)))
    return {"counts":dict(counts), "creditedNonanswers":flags}


def run(stage):
    if stage not in ("pilot", "strict"):
        raise ValueError("Unknown stage")
    paths = inputs(stage)
    root = OUT / stage
    root.mkdir(parents=True, exist_ok=True)
    observed = {}
    cards = {}
    originals = {}
    for mode, (_, scores, card_path) in paths.items():
        originals[mode] = {"scores":study.filehash(scores), "cards":study.filehash(card_path)}
        cards[mode] = study.read(card_path)
        observed[mode] = observe(study.read(scores),cards[mode],mode)
    study.write_once(root/"observed.json",observed)
    selected = select(cards)
    seal = dict(sourceFiles=originals,reader=study.filehash(Path(__file__)),protocol=study.filehash(PROTOCOL),
                judge=sha(offline_grades.JUDGE),seed=SEED,substitutes=SUBSTITUTES,selected=selected)
    study.write_once(root/"selection.json",seal)
    cases = []
    for mode, keys in selected.items():
        for k in keys:
            for name, text in SUBSTITUTES.items():
                card = {**cards[mode][k], "candidate":text}
                formatter = wire if mode == "interactive" else lambda c:json.dumps(c,ensure_ascii=False)
                prompt = formatter(card)
                cases.append((sha(SEED+"/"+mode+"/"+k+"/"+name),mode,k,name,prompt))
    cases.sort()
    with (offline.OUT/"hardware-lane.lock").open("a+") as lane:
        fcntl.flock(lane,fcntl.LOCK_EX)
        pending = [item for item in cases if not (root/"judgments"/(item[0]+".json")).is_file()]
        if pending:
            with offline.LocalModel("large") as model:
                for key,mode,original,name,prompt in pending:
                    got = model.run(offline_grades.JUDGE,prompt,offline_grades.GRADING,170)
                    study.write_once(root/"judgments"/(key+".json"),{
                        "originalCard":original,"mode":mode,"substitution":name,"promptSHA256":sha(prompt),
                        "modelAssets":model.assets,"receipt":got})
    counts = defaultdict(Counter)
    usage = Counter()
    for key,mode,original,name,prompt in cases:
        rec = study.read(root/"judgments"/(key+".json"))
        assert (original,mode,name,sha(prompt))==(rec["originalCard"],rec["mode"],rec["substitution"],rec["promptSHA256"])
        outcome = rec["receipt"]["answer"] or {}
        for cut in (name,mode+"/"+name):
            c = counts[cut]
            c["tested"] += 1
            c["parsed"] += bool(outcome)
            c["fullSource"] += outcome.get("sourceAnswer")=="full"
            c["referenceYes"] += outcome.get("referenceAgreement")=="yes"
            c["fullSourceAndReferenceYes"] += outcome.get("sourceAnswer")=="full" and outcome.get("referenceAgreement")=="yes"
        usage.update({k: v for k, v in rec["receipt"]["usage"].items() if type(v) is int})
    for c in counts.values():
        for k in ("fullSource","referenceYes","fullSourceAndReferenceYes"):
            c[k+"RateAmongParsed"] = c[k]/c["parsed"] if c["parsed"] else None
    summary = dict(selection=study.filehash(root/"selection.json"),observed=study.filehash(root/"observed.json"),
                   results=dict(counts),localGraderTokens=dict(usage))
    study.write_once(root/"controls.json",summary)
    print(json.dumps({"stage":stage,"observed":{k:v["counts"]["all"] for k,v in observed.items()},
                      "negativeControls":dict(counts)},indent=2),flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage",choices=("pilot","strict"))
    cli.add_argument("--wait",action="store_true")
    args = cli.parse_args()
    if args.wait:
        while not all(p.is_file() for p in (interactive.RESULT/args.stage/"readout.md",offline.OUT/args.stage/"all-readout.md")):
            time.sleep(20)
    run(args.stage)
