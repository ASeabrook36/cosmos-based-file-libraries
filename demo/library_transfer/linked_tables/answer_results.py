"""Report blinded answer judgments for linked table retrieval with scope, timing and usage kept separate."""

import argparse
import sys
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import native, prepare

sys.path.insert(0, str(study.HERE))
from paired_resource_costs import estimate  # noqa: E402


def run(scope):
    data, docs, panels, hashes = defaultdict(dict), {}, {}, {}
    original = study.read(prepare.OUT / "selection.json")
    for panel in "AB":
        src = study.root_for(native.stage(panel, scope))
        design, views = study.verify_seal(src)
        hashes[panel] = {f: study.filehash(src / f) for f in ("answers.json", "reviews.json", "freeze.json")}
        files = {r["id"]: r["table"] for r in original["groups"][panel]}
        assert set(views) == set(original["reserve"][panel]) and design["cap"] == 900
        reviews = study.read(src / "reviews.json")["rows"]
        answers = {(r["id"], r["tier"], r["arm"]): r for r in study.read(src / "answers.json")}
        assert len(answers) == len(reviews) == 160
        for r in reviews:
            q, t, a = r["id"], r["tier"], r["arm"]
            v = views[q][a]
            rec = answers[q, t, a]
            assert rec["promptSHA256"] == study.qc.digest(study.native.prompt(views[q]["question"], v["text"]).encode())
            docs[q] = files[q]
            panels[q] = panel
            data[t, q][a] = {**rec, **r, "genre": panel, "sourceTokens": v["tokens"], "followupCalls": 0}
    assert len(docs) == len(set(docs.values())) == 32
    groups = {"all": data}
    for panel in "AB":
        groups[panel] = {key: vs for key, vs in data.items() if panels[key[1]] == panel}
    for tier in study.native.MODELS:
        groups[tier] = {key: vs for key, vs in data.items() if key[0] == tier}
    output = {}
    for name, sub in groups.items():
        stats = {}
        for arm in native.ARMS:
            observations = [v[arm] for v in sub.values()]
            stats[arm] = dict(
                n=len(observations),
                correct=sum(r["correct"] for r in observations),
                fullySupported=sum(r["supported"] for r in observations),
                meanSourceTokens=mean(r["sourceTokens"] for r in observations),
                meanGrossTokens=mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in observations),
                medianSeconds=median(r["elapsedMs"] for r in observations) / 1000,
            )
        output[name] = dict(
            methods=stats,
            linkedVs={a: paired(sub, a, "linked", docs) for a in native.ARMS if a != "linked"},
            resourceVs={a: estimate(sub, docs, panels, "linked", a) for a in native.ARMS if a != "linked"},
        )
    study.write_once(
        prepare.OUT / (scope + "-supported.json"),
        dict(
            scope=scope,
            stages=hashes,
            groups=output,
            metric="Fully supported on an independent human question with citations for the requested "
            "relationship and material facts. Both models read the same retrieval treatment.",
        ),
    )
    print(scope, output["all"]["methods"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scope", choices=("library", "supplied"))
    run(cli.parse_args().scope)
