"""Blind, paired scoring sensitivity for a reader's explicit same-document shorthand line references."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from contiguous_review import prepare_union_evidence, review_union
from quota_cli import check_login, digest, encode, load, save
from replay_citation_review import replay_review
from review_packet_citations import original
from run_source_context import JUDGE, configure_model

from fli_demo.citation_shorthand import expand_same_file
from fli_demo.section_discovery import load_sections


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("study", "run", "input", "output", "quota-state"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    if not a.offline:
        check_login()
        configure_model(JUDGE)
        from quota_cli import rate_limits

        meter = rate_limits()
        assert meter["primary"]["usedPercent"] < 70
    corpus = a.study / "corpus"
    sections = {s.reference: s for s in load_sections(corpus)}
    source = load(a.input)
    goldfile = a.study / "evaluation/gold.json"
    assert digest(goldfile.read_bytes()) == source["freeze"]["manifest"]["goldSHA256"]
    gold = {q["id"]: q for q in load(goldfile)}
    jobs = {}
    trials = []
    for trial in source["trials"]:
        expanded = expand_same_file(trial["answer"])
        entry = {
            "id": trial["id"],
            "model": trial["model"],
            "method": trial["method"],
            "repeat": trial["repeat"],
            "primary": trial["pass"],
            "rawRescored": trial["pass"],
            "expanded": trial["pass"],
        }
        trials.append(entry)
        if expanded == trial["answer"]:
            continue
        _, rows = original(a.run, source, trial)
        for label, answer in (("rawKey", trial["answer"]), ("expandedKey", expanded)):
            case = gold[trial["id"]]
            packet, _, _ = prepare_union_evidence(case, answer, rows, corpus, sections)
            key = digest(encode(packet).encode())
            entry[label] = key
            jobs[key] = (case, answer, rows)
        entry["explicitAnswer"] = expanded

    def run(item):
        key, content = item
        case, answer, rows = content
        work = a.run / "shorthand-reviews"
        if a.offline:
            return key, replay_review(case, answer, rows, corpus, work, sections)
        state = load(a.quota_state / "state.json")
        if state["paused"] or state["meter"]["primary"]["usedPercent"] >= 70:
            raise RuntimeError("Reached the reserved quota ceiling for this sensitivity")
        return key, review_union(case, answer, rows, corpus, work, a.quota_state, a.until, sections)

    with ThreadPoolExecutor(a.workers) as pool:
        checked = dict(pool.map(run, jobs.items()))
    sums = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for trial in trials:
        if "rawKey" in trial:
            trial["rawRescored"] = checked[trial["rawKey"]]["pass"]
            trial["expanded"] = checked[trial["expandedKey"]]["pass"]
        count = sums[trial["model"]][trial["method"]]
        for field in ("primary", "rawRescored", "expanded"):
            count[field] += trial[field]
        count["rewrittenAndReviewed"] += "rawKey" in trial
        count["attempts"] += 1
    result = {
        "primarySHA256": digest(a.input.read_bytes()),
        "rule": "Insert only the immediately preceding filename before a comma- or semicolon-separated explicit "
        "L-number or line range. All changed answers, including previous passes, receive blind reviews in both forms. "
        "All other entries retain their primary score. The reader, substantive words, original citations and source "
        "packet are fixed. The paired recheck also shows the variation from repeating judge decisions.",
        "byModel": sums,
        "trials": trials,
        "blindReviews": checked,
    }
    save(a.output, result)
    print(encode(sums))


if __name__ == "__main__":
    main()
