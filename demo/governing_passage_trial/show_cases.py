"""Build an offline, source-linked comparison of every answer on both held-out libraries."""

import json

from audit import ARMS, FIXTURE, HERE, OUT, read

TEMPLATE = HERE / "case_view.html"
DEST = HERE.parents[1] / "docs/assets/governing-passage-comparison.html"


def examples(out, fixture, label):
    p = {r["id"]: r for r in read(out / "packets.json")}
    a = {(r["id"], r["tier"], r["arm"]): r for r in read(out / "answers.json")}
    g = {(r["id"], r["tier"], r["arm"]): r for r in read(out / "reviews.json")["rows"]}
    inventory = read(fixture / "provenance.json")
    sources = {s["document"]: s["url"] for s in (inventory["sources"] if isinstance(inventory, dict) else inventory)}
    selections = {s["id"]: s for s in read(out / "selections.json")} if (out / "selections.json").exists() else {}
    cases = []
    for q in read(fixture / "gold.json"):
        i = q["id"]
        case = dict(
            panel=label,
            id=i,
            genre=q["genre"],
            question=q["question"],
            key=q["answer"],
            relations=p[i]["relations"],
            arms={},
        )
        for arm in ARMS:
            view = p[i][arm]
            cards = []
            for n, s in enumerate(view["sources"]):
                cards.append(
                    {
                        "citation": s["citation"],
                        "text": s["text"],
                        "partial": s["partial"],
                        "base": n < len(p[i]["base"]),
                        "url": sources.get(s["document"]),
                    }
                )
            by_model = {}
            extra = selections.get(i, {}) if arm == "governing" else {}
            extra_usage = extra.get("usage", {})
            for tier in ("luna", "sol"):
                r = a[i, tier, arm]
                grade = g[i, tier, arm]
                by_model[tier] = dict(
                    answer=r["answer"],
                    supported=grade["supported"],
                    correct=grade["correct"],
                    reason=grade["reason"],
                    seconds=(r["elapsedMs"] + extra.get("timeMs", 0)) / 1000,
                    tokens=r["usage"]["input_tokens"]
                    + r["usage"]["output_tokens"]
                    + extra_usage.get("input_tokens", 0)
                    + extra_usage.get("output_tokens", 0),
                )
            case["arms"][arm] = {"models": by_model, "sources": cards, "evidenceTokens": view["tokens"]}
        cases.append(case)
    return cases


def priority(case):
    arms = case["arms"]
    change = sum(
        int(arms["governing"]["models"][m]["supported"]) - int(arms["nearby"]["models"][m]["supported"])
        for m in ("luna", "sol")
    )
    return (change, bool(case["relations"]), case["genre"] == "wiki", case["panel"] == "Revised reader")


def main():
    cases = examples(OUT, FIXTURE, "First reader")
    cases += examples(OUT / "transfer-v2", HERE / "holdout_v2", "Revised reader")
    cases += examples(OUT / "small-selector", HERE / "holdout_v2", "Small-model selector")
    opening = max(range(len(cases)), key=lambda i: priority(cases[i]))
    payload = json.dumps({"cases": cases, "opening": opening}, ensure_ascii=False).replace("<", "\\u003c")
    result = TEMPLATE.read_text().replace("/*EVIDENCE_DATA*/", payload)
    DEST.write_text(result)
    print(len(cases), "question comparisons in", DEST)


if __name__ == "__main__":
    main()
