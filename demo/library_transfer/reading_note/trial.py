"""Evaluate model-visible indexing notes using only their independently visible original text for grading."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import study

HERE = Path(__file__).resolve().parent
ARMS = ["flat", "sameOriginal", "withNote"]
PANELS = {"unscoped": "unscoped", "u1": "u1-base", "u2": "u2-base"}


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("action", choices=("freeze", "active", "collect", "verify-answers", "grade", "verify-grades"))
    c.add_argument("--panel", choices=PANELS, required=True)
    c.add_argument("--workers", type=int, default=2, choices=range(1, 5))
    a = c.parse_args()
    stage = "reading-note-" + a.panel
    out = study.root_for(stage)
    base = PANELS[a.panel]
    par = study.root_for(base)
    pd, old = study.verify_seal(par)
    fixture = study.ROOT / pd["fixture"]
    matches = {r["id"]: r["match"] for r in study.read(out / "matches.json")}
    if a.action == "freeze":
        views = study.read(out / "views.json")
        for row in views:
            i = row["id"]
            flat = row["arms"]["flat"]
            assert flat["text"] == old[i]["flat"]["text"] and flat["sources"] == old[i]["flat"]["sources"]
            assert row["arms"]["sameOriginal"]["sources"] == row["arms"]["withNote"]["sources"]
            if matches[i] is None:
                assert all(row["arms"][arm]["text"] == flat["text"] for arm in ARMS)
        files = [
            HERE / "trial.py",
            HERE / "prepare.py",
            HERE / "protocol.md",
            out / "policy.json",
            out / "matches.json",
        ]
        study.freeze(
            SimpleNamespace(
                stage=stage, arms=ARMS, cap=900, seal_file=files, reuse_baselines=base, packets_file=out / "views.json"
            ),
            out,
            fixture,
        )
        return
    d, packets = study.verify_seal(out)
    with study.context(out, stage):
        if a.action in ("grade", "verify-grades"):
            # All required evidence and citation addresses must occur in the identical original-only packet.
            def originals(answer, row):
                arm = answer["arm"]
                assert answer["promptSHA256"] == study.qc.digest(
                    study.native.prompt(row["question"], row[arm]["text"]).encode()
                )
                return row["flat" if arm == "flat" else "sameOriginal"]["text"]

            study.grades(out, a.action == "grade", a.workers, visible_evidence=originals)
            return
        collect = a.action in ("collect", "verify-answers")
        prior = {}
        if collect:
            prior = {(v["tier"], v["id"]): v for v in study.read(par / "answers.json") if v["arm"] == "flat"}
        if a.action == "active":
            study.native.preflight()

        def group(g):
            tier, i = g["tier"], g["id"]
            row = packets[i]
            results = []
            for order, arm in enumerate(g["arms"], 1):
                p = study.native.prompt(row["question"], row[arm]["text"])
                h = study.qc.digest(p.encode())
                if arm == "flat" or row[arm]["text"] == row["flat"]["text"]:
                    if collect:
                        v = prior[tier, i]
                        assert h == v["promptSHA256"]
                        results.append({**v, "arm": arm, "orderInGroup": order, "reusedFrom": base})
                    continue
                path = f"answer/{tier}/{i}-{arm}"
                rec = study.native.session(path, p, study.native.live.FINAL, d["models"][tier], a.action == "active")
                results.append(
                    dict(
                        id=i,
                        tier=tier,
                        arm=arm,
                        orderInGroup=order,
                        answer=rec["decision"]["answer"],
                        elapsedMs=sum(k["elapsedMs"] for k in rec["attempts"]),
                        usage=rec["usage"],
                        promptSHA256=h,
                        thread=rec["thread"],
                        receipt=path,
                        reusedFrom=None,
                    )
                )
            return results

        with ThreadPoolExecutor(a.workers) as ex:
            rows = [v for vs in ex.map(group, d["schedule"]) for v in vs]
        if collect:
            assert len(rows) == len(packets) * len(d["models"]) * len(ARMS)
            if a.action == "collect":
                study.write_once(out / "answers.json", rows)
            else:
                assert rows == study.read(out / "answers.json")


if __name__ == "__main__":
    main()
