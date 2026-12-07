"""Blind native support audit with the primary study's unchanged judges, rubric and correctness test."""

import fcntl
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import grading, planning, prepare
from demo.library_transfer.published_pdf.strict_completion import source_only
from demo.library_transfer.verified_table_ops.score import equivalent

from .run import OUT


def assemble():
    answers = study.read(OUT / "answers.json")
    assert answers["seal"] == study.filehash(OUT / "freeze.json")
    qs = planning.inventory()
    refs = {v["id"]: v["answer"] for p in "AB" for v in study.read(prepare.OUT / p / "eval/answers.json")}
    cards = {}
    rows = {}
    for filename, h in answers["cases"].items():
        f = OUT / filename
        assert study.filehash(f) == h
        r = study.read(f)
        uid = r["id"]
        q = qs[uid]
        d = r["decision"]
        exact = d["status"] == "answer" and equivalent(d["values"], refs[uid])
        key = None
        if exact:
            box = search.load(OUT / "openings" / (uid + ".json.gz"))
            assert box["sha256"] == r["sourceSHA"]
            card = dict(
                question=q["question"],
                table=q["title"],
                published=refs[uid],
                modelAnswer=d,
                source=dict(
                    text=box["text"],
                    originalTotalDataRowsForScopeAudit=box["totalRows"],
                    ordinaryOriginalRowsCompletelyVisibleInFinalPacket=box["completeRows"],
                ),
            )
            key = prepare.order("blind-case", json.dumps(card, ensure_ascii=False, sort_keys=True))[:18]
            if key in cards:
                assert cards[key] == card
            cards[key] = card
        rows[filename] = dict(exact=exact, case=key)
    return rows, cards


def run():
    rows, cards = assemble()
    votes = defaultdict(list)
    sessions = []
    study.write_once(
        OUT / "support-plan.json",
        dict(
            answers=study.filehash(OUT / "answers.json"),
            rubric=study.filehash(prepare.OUT / "support-rubric-lock.json"),
            grading=study.filehash(Path(grading.__file__)),
            schema=grading.BATCH,
            roles=list(grading.ROLES),
            cards=len(cards),
        ),
    )
    with (OUT / "worker.lock").open("a") as lock, study.context(OUT, OUT.name), source_only(OUT):
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert study.native.live.USAGE_CEILING == 90
        study.native.preflight()
        for role, rule in enumerate(grading.ROLES):
            ids = sorted(cards, key=lambda k: prepare.order("blind-order/" + str(role), k))
            if role == 2:
                ids = [k for k in ids if votes[k][0]["supported"] != votes[k][1]["supported"]]
            for i in range(0, len(ids), 4):
                selected = ids[i : i + 4]
                label = f"review/r{role + 1}-" + prepare.order("batch", "/".join(selected))[:16]
                pack = json.dumps([{"id": k, **cards[k]} for k in selected], ensure_ascii=False, separators=(",", ":"))
                rec = study.native.session(
                    label, grading.RULE + "\n" + rule + "\n" + pack, grading.BATCH, study.JUDGE, True
                )
                sessions.append(label)
                dec = rec["decision"]["cases"]
                if sorted(r["id"] for r in dec) == sorted(selected):
                    for row in dec:
                        votes[row["id"]].append(row)
                else:
                    for k in selected:
                        label += f"-{k}"
                        body = grading.RULE + "\n" + rule + "\n" + json.dumps(cards[k], ensure_ascii=False)
                        rec = study.native.session(label, body, grading.ONE, study.JUDGE, True)
                        sessions.append(label)
                        votes[k].append(dict(id=k, **rec["decision"]))
                print("Independent source review", role + 1, i // 4 + 1, "/", (len(ids) + 3) // 4, flush=True)
        output = {
            f: dict(
                **r,
                supported=bool(r["case"] and votes[r["case"]][-1]["supported"]),
                reviewVotes=votes[r["case"]] if r["case"] else [],
            )
            for f, r in rows.items()
        }
        study.write_once(
            OUT / "grades.json",
            dict(
                cases=output,
                sessions=sessions,
                resolvingThird=sum(len(v) == 3 for v in votes.values()),
                support=study.filehash(OUT / "support-plan.json"),
            ),
        )
        subprocess.run([sys.executable, str(study.HERE / "meters.py"), "--stage", OUT.name], cwd=study.ROOT, check=True)


if __name__ == "__main__":
    run()
