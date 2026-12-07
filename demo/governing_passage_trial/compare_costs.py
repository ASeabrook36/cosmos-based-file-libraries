"""Join provider accounting and latency for each answer, including a fresh selector call when needed."""

import argparse
from statistics import mean, median

from audit import ARMS, OUT, read, save


def distribution(values):
    return {"mean": mean(values), "median": median(values), "total": sum(values)}


def panel(folder):
    answers = read(folder / "answers.json")
    selected = {r["id"]: r for r in read(folder / "selections.json")} if (folder / "selections.json").exists() else {}
    result = {}
    for tier in sorted({r["tier"] for r in answers}):
        result[tier] = {}
        for arm in ARMS:
            groups = {
                k: []
                for k in (
                    "modelSeconds",
                    "perQuerySeconds",
                    "perQueryTokens",
                    "answerInput",
                    "answerOutput",
                    "cachedInput",
                    "selectionTokens",
                )
            }
            for r in answers:
                if r["tier"] != tier or r["arm"] != arm:
                    continue
                extra = selected.get(r["id"], {}) if arm == "governing" else {}
                e, u = extra.get("usage", {}), r["usage"]
                tokens = e.get("input_tokens", 0) + e.get("output_tokens", 0)
                groups["modelSeconds"].append(r["elapsedMs"] / 1000)
                groups["perQuerySeconds"].append((r["elapsedMs"] + extra.get("timeMs", 0)) / 1000)
                groups["perQueryTokens"].append(u["input_tokens"] + u["output_tokens"] + tokens)
                groups["answerInput"].append(u["input_tokens"])
                groups["answerOutput"].append(u["output_tokens"])
                groups["cachedInput"].append(u["cached_input_tokens"] + e.get("cached_input_tokens", 0))
                groups["selectionTokens"].append(tokens)
            result[tier][arm] = {k: distribution(v) for k, v in groups.items()}
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    result = {
        label: panel(folder)
        for label, folder in (("initial", OUT), ("revised", OUT / "transfer-v2"), ("selector", OUT / "small-selector"))
    }
    save(OUT / "cost-comparison.json", result, p.parse_args().verify)
    for label, by_tier in result.items():
        for tier, arms in by_tier.items():
            print(
                label,
                tier,
                [
                    (round(arm["perQuerySeconds"]["median"], 3), round(arm["perQueryTokens"]["mean"]))
                    for arm in arms.values()
                ],
            )
