"""Replay literal receipts against original alternate claim keys after all parity checks pass."""
from collections import Counter
from pathlib import Path
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import row_replay, score_packets, scoring, search, select

BASE = row_replay.OUT
ARMS = ("governing", "rowIdentity", "rowDisplaced", "physical", "flat190", "near190", "flat425", "near425")
METRICS = ("contentComplete", "withContextComplete", "bestContentFraction", "bestWithContextFraction")


def load():
    manifests = {p: study.read(BASE / p / "complete.json") for p in "AB"}
    assert sum(m["parity"] for m in manifests.values()) == 480
    rows = []
    groups = {}
    for panel, manifest in manifests.items():
        src, dest = select.OUT / panel, BASE / panel
        available = set(search.load(src / "search/available.json.gz"))
        projections = score_packets.build_receipt_index(src, available)
        for raw in study.read(src / "eval/claims.json"):
            uid = raw["id"]
            claim, _ = score_packets.normalized_claim(raw)
            titles = {select.parse_ref(k)[0] for alt in raw["evidence"] for k in alt["content"]}
            assert not any(k in groups and groups[k] != uid for k in titles)
            groups.update((k, uid) for k in titles)
            f = dest / (uid + ".json.gz")
            assert manifest["packets"][uid] == study.filehash(f)
            extra = search.load(f)
            orig = search.load(src / "search" / (uid + ".json.gz"))
            for cap in (160, 900):
                new, old = extra["cases"][str(cap)], orig["cases"][str(cap)]
                assert new["baseSHA256"] == old["governing"]["sha256"]
                trace = new["trace"]
                row = dict(id=uid, panel=panel, cohort=claim["cohort"], cap=cap,
                           triggered=any(s["reason"] == "matched" for s in trace["seeds"]),
                           addedTokens=trace["expandedSeedCost"] - trace["baseSeedCost"],
                           seeds=trace["seeds"], arms={}, pairedRenderMs=new["pairedRenderMs"])
                for a in ARMS:
                    pkt = (new["views"] if a in new["views"] else old)[a]
                    verified = score_packets.verify_packet(projections, pkt, cap)
                    score = scoring.assess(claim, verified["visible"], available, partial=verified["partial"])
                    row["arms"][a] = {**{k: score[k] for k in METRICS},
                                     **{k: verified[k] for k in ("sourceTokens", "retrievalMs")}}
                rows.append(row)
    return rows


def compare(parts, control):
    rng = np.random.default_rng(77471)
    out = {}
    for m in METRICS[:2]:
        panels = []
        for p in ("A", "B"):
            v = [int(d["arms"]["rowIdentity"][m]) - int(d["arms"][control][m]) for d in parts
                 if d["panel"] == p and d["arms"][control][m] is not None]
            if v:
                panels.append(np.array(v))
        if not panels:
            continue
        delta = np.concatenate(panels)
        draws = sum(v[rng.integers(len(v), size=(4000, len(v)))].sum(axis=1) for v in panels) / len(delta)
        out[m] = {"n": len(delta), "wins": int((delta > 0).sum()), "losses": int((delta < 0).sum()),
                  "changePP": float(delta.mean()*100), "paired95PP": (100*np.quantile(draws, [.025,.975])).tolist()}
    return out


def run():
    rows = load()
    metrics = {}
    for cap in (160, 900):
        for p in ("both", "A", "B"):
            for cohort in ("all", "natural", "list", "sentences", "natural and triggered"):
                ss = [r for r in rows if r["cap"] == cap and (p == "both" or r["panel"] == p)
                      and (cohort == "all" or r["cohort"] == cohort or
                           (cohort == "natural and triggered" and r["cohort"] == "natural" and r["triggered"]))]
                if not ss:
                    continue
                entry = dict(n=len(ss), triggered=sum(r["triggered"] for r in ss),
                             seedReasons=dict(Counter(s["reason"] for r in ss for s in r["seeds"])),
                             meanAddedTokens=mean(r["addedTokens"] for r in ss),
                             medianPairedRenderMs=median(r["pairedRenderMs"] for r in ss), arms={})
                for a in ARMS:
                    v = [r["arms"][a] for r in ss]
                    entry["arms"][a] = dict(n=len(v), scorable=sum(k["contentComplete"] is not None for k in v),
                                           **{k: sum(x[k] is True for x in v) for k in METRICS[:2]},
                                           **{k: mean(x[k] for x in v if x[k] is not None) for k in METRICS[2:]},
                                           meanTokens=mean(x["sourceTokens"] for x in v),
                                           medianMs=median(x["retrievalMs"] for x in v))
                entry["paired"] = {control: compare(ss, control) for control in ARMS if control != "rowIdentity"}
                metrics[f"{cap}/{p}/{cohort}"] = entry
    study.write_once(BASE / "scores.json", dict(metrics=metrics, rows=rows, receipts=sum(len(r["arms"]) for r in rows)))
    text = ["# Do other fields from the same table row improve evidence recovery?",
            "Both methods started with the original governing reader’s exact selected units and ranks. "
            "We reproduced all 480 original packet hashes and source ranges before evaluation. "
            "The test independently verified original character ranges and complete rendered text across 3,840 packets. "
            "The two new methods used the same additional seed tokens on every case. After those seeds, both filled "
            "the remaining allowance by the original ordinary passage rule."]
    for cap in (160, 900):
        text.append(f"## {cap} source tokens")
        text.append(table(["Panel / cohort", "Claims", "Triggered", *ARMS], [
            [f"{p} / {c}", m["n"], m["triggered"], *[
                f"{v['contentComplete']} / {v['withContextComplete']}" for v in m["arms"].values()]]
            for p in ("both","A","B") for c in ("natural","list","sentences","natural and triggered")
            if (m := metrics.get(f"{cap}/{p}/{c}"))]))
        text.append("Each entry shows complete original content, then content with every declared context element. "
                    "The natural cohort was selected independently of evidence type. The other cohorts were deliberately enriched.")
        m = metrics[f"{cap}/both/natural"]
        text.append(table(["Reader", "Mean visible tokens", "Median lookup ms", "Mean content fraction",
                           "Mean content and context fraction"],
                          [[a, round(v["meanTokens"],2), round(v["medianMs"],2),
                            round(v[METRICS[2]],4),round(v[METRICS[3]],4)] for a,v in m["arms"].items()]))
        text.append(table(["Original row versus", "Endpoint", "Gains", "Losses", "Difference, pp", "95% source interval, pp"],
                          [[a,k,v["wins"],v["losses"],round(v["changePP"],2),[round(x,2) for x in v["paired95PP"]]]
                           for a in ("governing","rowDisplaced","flat425","near425") for k,v in m["paired"][a].items()]))
        text.append(f"Across the natural cohort the extension added {m['meanAddedTokens']:.2f} source tokens per request "
                    f"before ordinary fill. Median computation for rendering and filling both matched packets was "
                    f"{m['medianPairedRenderMs']:.2f} ms. Identical paired rendering time is conservatively charged to both new arms. "
                    f"Original seed dispositions were {m['seedReasons']}.")
    text.append("Equivalent evidence outside a published alternative is unscored. Original keys do not systematically "
                "require companion values such as a candidate name or show title. The study has no answer-model outcomes.")
    (BASE/"readout.md").write_text("\n\n".join(text)+"\n")


if __name__ == "__main__":
    run()
