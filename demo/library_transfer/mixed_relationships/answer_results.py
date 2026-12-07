"""Compare supported answers and model usage across source families and deployment mix assumptions."""

import sys
from collections import defaultdict
from statistics import mean, median

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study

from . import native, search

sys.path.insert(0, str(study.HERE))
from paired_resource_costs import estimate  # noqa: E402


def method_totals(vs):
    return dict(
        n=len(vs),
        correct=sum(x["correct"] for x in vs),
        fullySupported=sum(x["supported"] for x in vs),
        meanEvidenceTokens=mean(x["sourceTokens"] for x in vs),
        meanGrossTokens=mean(x["usage"]["input_tokens"] + x["usage"]["output_tokens"] for x in vs),
        medianAnswerSeconds=median(x["elapsedMs"] for x in vs) / 1000,
    )


def nearby_fallback(groups, meta, origins, files):
    protocol = search.ROOT / "nearby-fallback-protocol.json"
    assert study.read(protocol)["sourceSeals"] == {native.stage(p): files[p]["freeze.json"] for p in files}
    stats = {}
    for g, sub in groups.items():
        selected = {}
        count = 0
        for (tier, qid), v in sub.items():
            activated = meta[qid]["route"] != "flat"
            chosen = "guarded" if activated else "nearby"
            selected[tier, qid] = {**v, "selected": v[chosen]}
            count += int(activated)
        stats[g] = dict(
            activated=count,
            methods={arm: method_totals([v[arm] for v in selected.values()]) for arm in (*native.ARMS, "selected")},
            selectedVs={arm: paired(selected, arm, "selected", origins) for arm in native.ARMS},
        )
    study.write_once(
        search.ROOT / "nearby-fallback-answers.json",
        dict(protocolSHA256=study.filehash(protocol), stages=files, groups=stats),
    )


def run():
    rows, meta, origins, files = {}, {}, {}, {}
    for panel in "AB":
        out = study.root_for(native.stage(panel))
        design, packets = study.verify_seal(out)
        answers = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "answers.json")}
        reviewed = study.read(out / "reviews.json")
        assert reviewed["answersSHA256"] == study.filehash(out / "answers.json")
        files[panel] = {name: study.filehash(out / name) for name in ("freeze.json", "answers.json", "reviews.json")}
        keys = study.read(search.ROOT / panel / "eval/gold.json")
        for q in keys:
            qid = q["id"]
            assert qid not in origins
            origins[qid] = q["sourceDocument"]
            meta[qid] = dict(panel=panel, genre=q["genre"], cohort=q["cohort"], route=packets[qid]["guarded"]["route"])
        for r in reviewed["rows"]:
            t, qid, arm = r["tier"], r["id"], r["arm"]
            rec = answers[t, qid, arm]
            view = packets[qid][arm]
            assert rec["promptSHA256"] == study.qc.digest(
                study.native.prompt(packets[qid]["question"], view["text"]).encode()
            )
            row = rows.setdefault((t, qid), {})
            assert arm not in row
            row[arm] = dict(
                **{k: rec[k] for k in ("tier", "id", "arm", "usage", "elapsedMs", "sourceArm", "thread")},
                genre=meta[qid]["genre"],
                correct=r["correct"],
                supported=r["supported"],
                sourceTokens=view["tokens"],
                followupCalls=0,
            )
        assert len(reviewed["rows"]) == len(keys) * len(design["models"]) * len(native.ARMS)
    assert len(rows) == 192 and all(len(v) == len(native.ARMS) for v in rows.values())
    assert len(set(origins.values())) == len(origins)
    scope_audit = study.read(search.ROOT / "question-scope-audit.json")
    strata = {r["id"]: r["stratum"] for r in scope_audit["rows"]}
    assert set(strata) == set(origins)
    groups = defaultdict(dict)
    for (tier, qid), v in rows.items():
        m = meta[qid]
        names = [
            "all",
            "scope-" + strata[qid],
            m["panel"],
            tier,
            m["genre"],
            m["cohort"],
            m["panel"] + "/" + tier,
            m["panel"] + "/" + m["cohort"],
            "activated" if m["route"] != "flat" else "fallback",
        ]
        if m["cohort"] != "linked":
            names.append("without-link-enrichment")
        for g in set(names):
            groups[g][tier, qid] = v
    by_family = {q: m["genre"] for q, m in meta.items()}
    stats = {}
    for g, sub in groups.items():
        methods = {}
        for arm in native.ARMS:
            vs = [v[arm] for v in sub.values()]
            methods[arm] = method_totals(vs)
        stats[g] = dict(
            methods=methods,
            guardedVs={a: paired(sub, a, "guarded", origins) for a in ("flat", "nearby")},
            resourceVs={a: estimate(sub, origins, by_family, "guarded", a) for a in ("flat", "nearby")},
        )
    projected = {}

    def gain(group, baseline):
        methods = stats[group]["methods"]
        return (
            100 * (methods["guarded"]["fullySupported"] - methods[baseline]["fullySupported"]) / methods[baseline]["n"]
        )

    for a in ("flat", "nearby"):
        positive, ordinary = gain("linked", a), gain("without-link-enrichment", a)
        projected[a] = [
            dict(fractionOfQuestionsLikeEnrichedLinks=f, estimatedGainPP=round(f * positive + (1 - f) * ordinary, 3))
            for f in (0, 0.05, 0.1, 0.25, 0.5, 1)
        ]
    study.write_once(
        search.ROOT / "whole-library-answers.json",
        dict(
            stages=files,
            groups=stats,
            prevalenceSensitivity=projected,
            note="Linear mixture of observed subgroup effects, holding all within-group source composition fixed. "
            "Frequencies are scenarios. Per-model estimates use actual recorded model tokens and time for its "
            "prompt; byte-identical prompts on the same question and model share a physical receipt.",
        ),
    )
    nearby_fallback(groups, meta, origins, files)
    print(stats["all"]["methods"], flush=True)


if __name__ == "__main__":
    run()
