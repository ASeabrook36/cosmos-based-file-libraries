"""Replay all answer/grade event hashes, schema decisions and original table coordinates without a model call."""

import json
from collections import defaultdict

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import answers, planning, prepare

from . import finish, grade, run


def verify():
    out = run.OUT
    mod = finish.verified()
    qs = planning.inventory()
    previews = study.read(prepare.OUT / "previews.json")
    seal = study.read(out / "answers.json")
    seen = set()
    physical = set()
    headings = {}
    with study.context(out, out.name):
        for f, h in seal["cases"].items():
            assert study.filehash(out / f) == h
            v = study.read(out / f)
            uid = v["id"]
            tier = v["tier"]
            assert (uid, tier) not in seen
            seen.add((uid, tier))
            q = qs[uid]
            src = search.load(out / "openings" / (uid + ".json.gz"))
            run.verify_view(planning.table(q), q, src, previews[uid])
            prompt = answers.prompt(q, src, None)
            rec = study.native.session(v["receipt"], prompt, answers.ANSWER, study.native.MODELS[tier], False)
            assert (
                rec["decision"] == v["decision"]
                and rec["usage"] == v["usage"]
                and rec["inputSHA256"] == v["promptSHA256"]
            )
            physical.add(v["receipt"])
            headings[uid] = src["whole"]
        assert len(seen) == 64
        rows, cards = grade.assemble()
        votes = defaultdict(list)
        reviewed = []
        for role, rule in enumerate(mod.ROLES):
            ids = sorted(cards, key=lambda k: prepare.order("blind-order/" + str(role), k))
            if role == 2:
                ids = [k for k in ids if votes[k][0]["supported"] != votes[k][1]["supported"]]
            for i in range(0, len(ids), 4):
                selected = ids[i : i + 4]
                label = f"review/r{role + 1}-" + prepare.order("batch", "/".join(selected))[:16]
                pack = json.dumps([{"id": k, **cards[k]} for k in selected], ensure_ascii=False, separators=(",", ":"))
                reviewed.append(label)
                result = study.native.session(
                    label, mod.RULE + "\n" + rule + "\n" + pack, mod.BATCH, study.JUDGE, False
                )
                dec = result["decision"]["cases"]
                if sorted(row["id"] for row in dec) == sorted(selected):
                    for v in dec:
                        votes[v["id"]].append(v)
                else:
                    for k in selected:
                        label += f"-{k}"
                        reviewed.append(label)
                        r = study.native.session(
                            label,
                            mod.RULE + "\n" + rule + "\n" + json.dumps(cards[k], ensure_ascii=False),
                            mod.ONE,
                            study.JUDGE,
                            False,
                        )
                        votes[k].append(dict(id=k, **r["decision"]))
        recorded = study.read(out / "grades.json")
        assert reviewed == recorded["sessions"]
        for f, old in rows.items():
            v = recorded["cases"][f]
            assert v["exact"] == old["exact"] and v["reviewVotes"] == (votes[old["case"]] if old["case"] else [])
            assert v["supported"] == bool(v["reviewVotes"] and v["reviewVotes"][-1]["supported"])
        quota = study.read(out / "quota-guard.json")
        assert quota["grades"] == study.filehash(out / "grades.json") and quota["answers"] == study.filehash(
            out / "answers.json"
        )
        for obs in quota["observations"]:
            p = study.native.WORK / "meter" / (str(obs["timeNs"]) + ".json")
            assert study.filehash(p) == obs["sha256"] and all(obs[k] == v for k, v in study.read(p).items())
    study.write_once(
        out / "offline-verification.json",
        dict(
            answers=len(seen),
            answerReceipts=len(physical),
            completeWholeTables=sum(headings.values()),
            blindedReviewReceipts=len(reviewed),
            independentSourceCards=len(cards),
            providerMeter=study.filehash(out / "quota-guard.json"),
            sealedData=study.filehash(out / "freeze.json"),
        ),
    )
    print("Verified original receipts", len(seen), len(reviewed))


if __name__ == "__main__":
    verify()
