"""Seal and run the single-return and model-selected source conditions, sharing only identical native inputs."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.eval.append_study import verify_lineage

from .selector import HERE, seal
from .service import dispatch

ARMS = ["flat", "menu_rank", "menu_preview", "menu_notes"]


def intent():
    p = study.RECORDS / "menu-answer-intent.json"
    files = [HERE / "trial.py", HERE / "protocol.md", study.HERE / "study.py", study.HERE / "append_study.py"]
    study.write_once(
        p,
        {
            "arms": ARMS,
            "models": study.native.MODELS,
            "codeSHA256": {str(f.relative_to(study.ROOT)): study.filehash(f) for f in files},
        },
    )
    return p


def prepare(panel):
    out, design, menus = seal(panel)
    fixture = study.ROOT / design["fixture"]
    corpus = fixture / "corpus"
    parent = study.root_for(panel)
    _, refs = study.verify_seal(parent)
    selections = {(r["id"], r["mode"]): r for r in study.read(out / "selections.json")}
    assert len(selections) == 2 * len(menus)
    clocks = {r["id"]: r["searchMs"] for r in study.read(out / "menu-timing.json")["perQuery"]}
    path = out / "reader-packets.json"
    sources = [HERE / n for n in ("reader.py", "service.py", "selector.py", "trial.py", "protocol.md")]
    sources.extend([out / "selector-design.json", out / "selections.json", out / "menu-provenance.json"])
    sources.append(intent())
    args = argparse.Namespace(
        stage="menu-" + panel, cap=900, arms=ARMS, seal_file=sources, reuse_baselines=panel, packets_file=path
    )
    study.design(args, out, fixture)
    if not path.exists():
        rows = []
        for q, m in menus.items():
            before = perf_counter()
            direct = dispatch(m, [o["id"] for o in m["options"]], corpus)
            ranked_open = (perf_counter() - before) * 1000
            views = {
                "flat": refs[q]["flat"],
                "menu_rank": {**direct, "retrievalMs": clocks[q] + ranked_open, "batchOpenMs": ranked_open},
            }
            for name, mode in (("menu_notes", "description"), ("menu_preview", "preview")):
                previous = selections[q, mode]
                v = dispatch(m, previous["choices"], corpus)
                assert v == previous["view"]
                views[name] = {
                    **v,
                    "retrievalMs": clocks[q] + previous["localBatchOpenMs"],
                    "batchOpenMs": previous["localBatchOpenMs"],
                }
            rows.append({"id": q, "question": m["question"], "arms": views})
        study.write_once(path, rows)
    study.freeze(args, out, fixture)


def answer(panel, live, workers):
    stage = "menu-" + panel
    out = study.root_for(stage)
    d, qs = study.verify_seal(out)
    parent = d["reusedStage"]
    inherited = {
        (r["tier"], r["id"], r["promptSHA256"]): r
        for r in study.read(study.root_for(parent) / "answers.json")
        if r["arm"] == "flat"
    }
    if live:
        study.native.preflight()

    def group(job):
        t, q = job["tier"], job["id"]
        row = qs[q]
        prompts = {a: study.native.prompt(row["question"], row[a]["text"]) for a in d["arms"]}
        digests = {a: study.qc.digest(s.encode()) for a, s in prompts.items()}
        local = {}
        trials = []
        for order, a in enumerate(job["arms"], 1):
            sha = digests[a]
            base = inherited.get((t, q, sha))
            if base:
                item = {**base, "reusedFrom": parent, "sameInputAs": "flat"}
            else:
                rep = next(v for v in ARMS if digests[v] == sha)
                if rep not in local:
                    tag = f"answer/{t}/{q}-{rep}"
                    observed_path = out / "wall" / (tag + ".json")
                    already_run = (out / "sessions" / tag / "receipt.json").exists()
                    start = perf_counter()
                    r = study.native.session(tag, prompts[a], study.native.live.FINAL, study.native.MODELS[t], live)
                    end = perf_counter()
                    if live and not observed_path.exists():
                        study.write_once(
                            observed_path,
                            {"thread": r["thread"], "observedWallMs": None if already_run else (end - start) * 1000},
                        )
                    wall = study.read(observed_path)
                    assert wall["thread"] == r["thread"]
                    local[rep] = dict(
                        id=q,
                        tier=t,
                        receipt=tag,
                        thread=r["thread"],
                        answer=r["decision"]["answer"],
                        usage=r["usage"],
                        elapsedMs=sum(v["elapsedMs"] for v in r["attempts"]),
                        observedAnswerWallMs=wall["observedWallMs"],
                        promptSHA256=sha,
                        reusedFrom=None,
                    )
                item = {**local[rep], "sameInputAs": rep if rep != a else None}
            trials.append({**item, "arm": a, "orderInGroup": order})
        if live:
            print(panel, t, q, "answered", flush=True)
        return trials

    with ThreadPoolExecutor(max_workers=workers) as executor:
        data = [a for group_data in executor.map(group, d["schedule"]) for a in group_data]
    thread_owners = defaultdict(set)
    for a in data:
        thread_owners[a["thread"]].add((a["tier"], a["id"], a["promptSHA256"]))
    assert len(data) == 2 * len(qs) * len(ARMS) and all(len(v) == 1 for v in thread_owners.values())
    if live:
        study.write_once(out / "answers.json", data)
    else:
        assert data == study.read(out / "answers.json")
        roots = set()
        for a in data:
            if a["reusedFrom"] and a["thread"] not in roots:
                r = qs[a["id"]]
                verify_lineage(stage, a, study.native.prompt(r["question"], r[a["arm"]]["text"]))
                roots.add(a["thread"])
    print("Verified", panel, len(data), "answers", len(thread_owners), "distinct native sessions", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel")
    parser.add_argument("action", choices=("intent", "freeze", "answer", "verify-answers", "grade", "verify-grades"))
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    stage = "menu-" + args.panel
    out = study.root_for(stage)
    if args.action == "intent":
        print(intent())
    elif args.action == "freeze":
        prepare(args.panel)
    else:
        with study.context(out, stage):
            if args.action in ("answer", "verify-answers"):
                answer(args.panel, args.action == "answer", args.workers)
            else:
                study.grades(out, args.action == "grade", args.workers)
