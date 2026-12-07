"""Run the whole-library answer comparison, binding every reused generation to the same model and exact prompt."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import review_completeness, study
from demo.library_transfer.linked_tables import outcomes, prepare, reader
from demo.library_transfer.reader.engine import tokens

from . import search

ARMS = ["flat", "nearby", "guarded"]


def stage(panel):
    return f"mixed-relationships-library-{panel.lower()}"


def seal(panel):
    base = search.ROOT / panel
    source = base / "whole-library"
    out = study.root_for(stage(panel))
    all_done = [search.ROOT / side / "whole-library/complete.json" for side in "AB"]
    assert all(p.is_file() for p in all_done), "Lock all retrieval openings in both panels before using keys"
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return out
    fixture = out / "fixture"
    fixture.mkdir(parents=True, exist_ok=True)
    gold_path = base / "eval/gold.json"
    key_manifest = study.read(search.ROOT / "selection-lock.json")
    assert study.filehash(gold_path) == key_manifest["panels"][panel]["goldSHA256"]
    keys = {r["id"]: r for r in study.read(gold_path)}
    complete = study.read(source / "complete.json")
    assert set(complete["questions"]) == set(keys)
    paths = [
        *all_done,
        gold_path,
        base / "scope.json",
        base / "questions.json",
        base / "library.json",
        search.ROOT / "selection-lock.json",
        search.ROOT / "reader-lock.json",
        Path(__file__),
        Path(review_completeness.__file__),
        source / "sources.json.gz",
        source / "inputs.json",
    ]
    assert complete["source"] == study.filehash(source / "sources.json.gz")
    snapshots = outcomes.load(source / "sources.json.gz")
    lib = reader.Library([])
    for doc, text in snapshots["texts"].items():
        lib.register(doc, snapshots["titles"][doc], text.split("\n"), snapshots["origins"][doc])
    rubric, items = [], []
    for public in study.read(base / "questions.json"):
        qid = public["id"]
        key = keys[qid]
        assert public["question"] == key["question"]
        rubric.append({k: key[k] for k in ("id", "question", "genre", "kind", "answer", "facts")})
        packet = {**public, "genre": key["genre"], "kind": key["kind"]}
        path = source / (prepare.sha(qid)[:20] + ".json.gz")
        assert study.filehash(path) == complete["questions"][qid]
        views = outcomes.load(path)["views"]
        for arm in ARMS:
            v = views[f"{arm}/900"]
            text = "\n\n".join(lib.card(reader.Span(*s)) for s in v["ranges"])
            assert prepare.sha(text) == v["sha256"] and tokens(text) == v["tokens"] <= 900
            packet[arm] = dict(text=text, tokens=v["tokens"], ranges=v["ranges"], route=v["route"])
        items.append(packet)
        paths.append(path)
    study.write_once(fixture / "gold.json", rubric)
    args = SimpleNamespace(stage=stage(panel), cap=900, arms=ARMS, reuse_baselines=None, seal_file=paths)
    study.design(args, out, fixture)
    study.write_once(out / "packets.json", items)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    return out


def answers(out, live, workers):
    design, items = study.verify_seal(out)
    if live:
        study.native.preflight()

    def group(job):
        tier, qid = job["tier"], job["id"]
        data = items[qid]
        by_prompt = {}
        result = []
        for i, arm in enumerate(job["arms"], 1):
            prompt = study.native.prompt(data["question"], data[arm]["text"])
            owner = by_prompt.get(prompt)
            if owner is None:
                receipt = f"answer/{tier}/{qid}-{arm}"
                r = study.native.session(receipt, prompt, study.native.live.FINAL, study.native.MODELS[tier], live)
                owner = dict(
                    sourceArm=arm,
                    receipt=receipt,
                    thread=r["thread"],
                    promptSHA256=study.qc.digest(prompt.encode()),
                    usage=r["usage"],
                    answer=r["decision"]["answer"],
                    elapsedMs=sum(a["elapsedMs"] for a in r["attempts"]),
                )
                by_prompt[prompt] = owner
            result.append(dict(**owner, id=qid, tier=tier, arm=arm, orderInGroup=i))
        return result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = [a for g in pool.map(group, design["schedule"]) for a in g]
    owners = {(a["tier"], a["id"], a["promptSHA256"]): a["thread"] for a in rows}
    assert len(set(owners.values())) == len(owners)
    assert all(owners[a["tier"], a["id"], a["promptSHA256"]] == a["thread"] for a in rows)
    assert len(rows) == len(items) * len(design["models"]) * len(ARMS)
    if live:
        study.write_once(out / "answers.json", rows)
    else:
        assert rows == study.read(out / "answers.json")
    print(out.name, len(owners), "distinct native sessions for", len(rows), "conditions", flush=True)


def run(panel, workers):
    out = seal(panel)
    with study.context(out, stage(panel)), review_completeness.validate_batches(out):
        assert study.native.live.USAGE_CEILING == 90
        if not (out / "answers.json").exists():
            answers(out, True, workers)
        answers(out, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("seal", "run"))
    cli.add_argument("panel", choices="AB")
    cli.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    args = cli.parse_args()
    if args.action == "seal":
        seal(args.panel)
    else:
        run(args.panel, args.workers)
