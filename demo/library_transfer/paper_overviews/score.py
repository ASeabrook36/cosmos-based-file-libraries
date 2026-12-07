"""Source-only independent QASPER evaluator. Never imported by the retriever."""

import json
from collections import defaultdict
from statistics import mean, median
from demo.library_transfer.reader.engine import tokens
from .select import OUT
from .freeze import save, sha


def ranges(view, lines):
    grouped = defaultdict(list)
    for s in view["sources"]:
        n = s["start_line"]
        assert n == s["end_line"] and lines[n - 1][s["start_char"] : s["end_char"]] == s["text"]
        grouped[n].append((s["start_char"], s["end_char"]))
    merged = defaultdict(list)
    for n, rs in grouped.items():
        for a, b in sorted(rs):
            prior = merged[n]
            if prior and (a <= prior[-1][1] or lines[n - 1][prior[-1][1] : a].isspace()):
                prior[-1] = (prior[-1][0], max(prior[-1][1], b))
            else:
                prior.append((a, b))
    return merged


def evaluate(anns, rs, lines):
    def covers(n, a, b):
        return any(lo <= a and hi >= b for lo, hi in rs[n])

    def proof(a, mode):
        if mode == "paragraphs":
            return all(any(covers(n, 0, len(lines[n - 1])) for n in choices) for choices in a["paragraphGroups"])
        if mode == "locations":
            return all(
                any(any(tokens(lines[n - 1][lo:hi]) >= min(tokens(lines[n - 1]), 30) for lo, hi in rs[n]) for n in c)
                for c in a["paragraphGroups"]
            )
        field = "highlights" if mode == "highlights" else "answerSpans"
        return all(any(covers(*c) for c in choices) for choices in a[field])

    out = {}
    for mode in ("highlights", "paragraphs", "locations", "exactAnswers"):
        eligible = [a for a in anns if a["eligible"]["paragraphs" if mode == "locations" else mode]]
        out[mode] = any(proof(a, mode) for a in eligible) if eligible else None
    return out


def main():
    lock = json.loads((OUT / "freeze.json").read_text())
    assert sha(OUT / "gold.json") == lock["gold"]
    gold = {r["id"]: r for r in json.loads((OUT / "gold.json").read_text())}
    rows = json.loads((OUT / "selection.json").read_text())["questions"]
    scored = []
    for q in rows:
        g = gold[q["id"]]
        lines = (OUT / "corpus" / g["document"]).read_text().splitlines()
        rec = json.loads((OUT / "receipts" / (q["id"] + ".json")).read_text())
        scored.append(
            dict(
                **q,
                arms={
                    name: dict(
                        **evaluate(g["annotations"], ranges(v, lines), lines),
                        tokens=v["tokens"],
                        ms=v["retrievalMs"],
                        rankPackMs=v["retrievalMs"] - v["queryEmbeddingMs"],
                    )
                    for name, v in rec["views"].items()
                },
            )
        )
    save(OUT / "source-scores.json", scored)
    arms = ["flat", "nearby", "raw425_neighbor", "structure", "diverseFlat", "indexedSections", "abstractThenFlat"]
    labels = ["paper contribution", "findings or method synthesis", "limitations or future work"]
    groups = {
        "All": scored,
        "Train": [r for r in scored if r["split"] == "train"],
        "Dev": [r for r in scored if r["split"] == "dev"],
        "Contribution only": [r for r in scored if r["category"] == "paper contribution"],
        "Findings, contribution and limitations": [r for r in scored if r["category"] in labels],
        "Bounded list": [r for r in scored if r["category"] not in labels],
    }
    md = [
        "# Original research-paper overview and list questions",
        "",
        "All figures measure retrieval of independently annotated original source. There were no generated answers. Every arm receives the same selected complete paper and a 900-token evidence allowance.",
        "",
    ]
    for label, group in groups.items():
        md.extend(
            [
                "## " + label,
                "",
                f"{len(group)} different papers and questions.",
                "",
                "| Reader | All human highlights | All whole paragraphs | Every paragraph located | Every extractive answer span | Mean packet tokens | Median query ms | Median rank + pack ms |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for arm in arms:
            arr = [r["arms"][arm] for r in group]
            cells = []
            for mode in ("highlights", "paragraphs", "locations", "exactAnswers"):
                valid = [r[mode] for r in arr if r[mode] is not None]
                cells.append(f"{sum(valid)}/{len(valid)}")
            md.append(
                "| "
                + " | ".join(
                    [
                        arm,
                        *cells,
                        f"{mean(r['tokens'] for r in arr):.1f}",
                        f"{median(r['ms'] for r in arr):.2f}",
                        f"{median(r['rankPackMs'] for r in arr):.2f}",
                    ]
                )
                + " |"
            )
        md.append("")
    for arm in ("structure", "diverseFlat", "indexedSections", "abstractThenFlat"):
        for base in ("flat", "nearby", "raw425_neighbor", "diverseFlat"):
            if arm == base:
                continue
            pairs = [
                (r["arms"][arm]["highlights"], r["arms"][base]["highlights"])
                for r in scored
                if r["arms"][arm]["highlights"] is not None
            ]
            plus = sum(a and not b for a, b in pairs)
            minus = sum(b and not a for a, b in pairs)
            md.append(
                f"- {arm} versus {base} gained {plus} and lost {minus} among {len(pairs)} questions with complete character highlights."
            )
    (OUT / "readout.md").write_text("\n".join(md) + "\n")
    print("\n".join(md[:16]))


if __name__ == "__main__":
    main()
