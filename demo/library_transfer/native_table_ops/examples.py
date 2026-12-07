"""List paired gains and losses with their actual original source, actions and final judgments."""
import json
from collections import defaultdict
from pathlib import Path
from time import sleep

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from . import planning, prepare, report


def run():
    root = prepare.OUT
    decisions = study.read(root / "final-grades.json")["rows"]
    qs = planning.inventory()
    by = defaultdict(dict)
    for row in report.load():
        by[row["id"], row["cap"], row["tier"]][row["arm"]] = row
    assert len(by) == 32 * 2 * 2
    entries = []
    for (uid, cap, tier), arms in by.items():
        full, visible, ordinary = [arms[a]["supported"] for a in ("full", "visible", "ordinary")]
        if full == ordinary and full == visible:
            continue
        q = qs[uid]
        path = root / "native-openings" / f"{uid}-{tier}.json.gz"
        opening = search.load(path)[str(cap)]
        item = dict(id=uid, cap=cap, tier=tier, panel=q["panel"], source=q["document"], title=q["title"],
                    question=q["question"], arms={})
        for arm in ("full", "visible", "ordinary"):
            response = Path("responses") / tier / uid / f"{arm}-{cap}.json"
            case = study.read(root / response)
            result = opening[arm].get("result") or {}
            receipt = result.get("receipt") or {}
            item["arms"][arm] = dict(
                supported=arms[arm]["supported"], exact=arms[arm]["exact"], response=str(response),
                decision=case["decision"], toolText=opening[arm].get("toolText"),
                scopeComplete=receipt.get("coverageComplete"),expression=receipt.get("expression"),
                scannedRows=len(receipt.get("inspectedRows", [])), matchingRows=receipt.get("matchingRows", []),
                cellCount=len(receipt.get("inputCells", [])), originalReceiptSHA=result.get("receiptSHA256"),
                sourceTokens=case["sourceTokens"], finalReview=decisions[str(response)]["reviewVotes"])
        entries.append(item)
    entries.sort(key=lambda r: (r["cap"], prepare.order("support-example", r["id"]+"/"+r["tier"])))
    output = root / "reports"
    study.write_once(output/"all-support-differences.json", entries)
    lines = ["# When a complete-table operation changed support",
             "The index lists every paired difference in supported status across the three readers. For each budget below, examples come first in a fixed hash order among the relevant original source/tier pairs. These examples illustrate individual outcomes. The main results retain all tables."]
    for cap in (160, 900):
        def present(n, r):
            return r["arms"][n]["supported"]
        for label, predicate in [
                ("Both ordinary reading and visible-only calculation missed", lambda r: present("full", r) and not present("ordinary", r) and not present("visible", r)),
                ("The ordinary answer succeeded and the complete-table path missed", lambda r: present("ordinary", r) and not present("full", r))]:
            subset = [r for r in entries if r["cap"] == cap and predicate(r)]
            lines.append(f"## {cap} source tokens · {label}")
            if not subset:
                lines.append("There were no cases in this group.")
                continue
            r = subset[0]
            lines.append(f"**{r['title']}**. The original question was “{r['question']}” "
                         f"The {r['tier']} model produced the example below. {len(subset)} paired cases met this condition.")
            for arm, v in r["arms"].items():
                decision = v["decision"]
                answer = ", ".join(decision["values"]) if decision["status"] == "answer" else "insufficient evidence"
                text = f"{arm.capitalize()} returned **{answer}**."
                if v["expression"]:
                    text += " Its executed expression was `" + json.dumps(v["expression"], ensure_ascii=False) + "`."
                    text += f" The receipt covers {v['scannedRows']} inspected rows and {v['cellCount']} cell values."
                text += " [Original final answer](../" + v["response"] + ")"
                lines.append(text)
            lines.append(f"[Complete original table](../{r['panel']}/tables/{r['source']}.tsv) · [All visible source and exact calculations](../native-openings/{r['id']}-{r['tier']}.json.gz)")
    lines.append("[Every difference and source receipt](all-support-differences.json) · [All 32 tables and paired controls](32-supported.md)")
    (output/"examples.md").write_text("\n\n".join(lines)+"\n")
    audit = root / "reference-audit"
    source_map = study.read(audit / "map.json")
    excluded = {source_map[r["id"]] for r in study.read(audit/"review.json") if r["decision"] != "usable"}
    assert len(excluded) == 1
    groups = {}
    text = ["# Sensitivity to the independently flagged reference",
            "An independent reviewer evaluated eight complete original tables and question/reference pairs without seeing model responses or retrieval methods. Seven reference values were usable. One television episode count could reasonably mean 16 titled stories or 15 numbered broadcasts. The primary results retain all 32 sources. The following sensitivity removes only that identified ambiguity. The other 24 references were outside this source audit."]
    for cap in (160, 900):
        subset = [r for (uid, c, _), v in by.items() for r in v.values() if c == cap and uid not in excluded]
        groups[str(cap)] = {arm: report.metrics([r for r in subset if r["arm"]==arm]) for arm in report.ARMS}
        text.append(f"At {cap} source tokens, " + ", ".join(
            f"{arm} gave {m['exact']} exact and {m['supported']} fully supported answers out of {m['n']}"
            for arm,m in groups[str(cap)].items()) + ".")
    study.write_once(output/"independent-key-sensitivity.json", dict(excluded=sorted(excluded), groups=groups))
    text.append("[Eight independent original reference checks](../reference-audit/review.json) · [Primary paired outcomes](32-supported.md)")
    (output/"independent-key-sensitivity.md").write_text("\n\n".join(text)+"\n")


if __name__ == "__main__":
    while not (prepare.OUT / "final-grades.json").exists():
        sleep(30)
    run()
