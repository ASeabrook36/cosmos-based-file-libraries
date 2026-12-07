"""Compare paired fully supported answers and the real transport, context and elapsed resources."""

from collections import Counter, defaultdict
from statistics import mean, median

from demo.library_transfer import analysis
from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens

from . import product as p


def report():
    _, qs = study.verify_seal(p.OUT)
    bank = study.read(p.OUT / "source-bank.json")
    grade = {(r["tier"], r["id"], r["arm"]): r for r in study.read(p.OUT / "reviews.json")["rows"]}
    rows = []
    pairs = defaultdict(dict)
    for a in study.read(p.OUT / "answers.json"):
        arm = a["arm"]
        q = qs[a["id"]]
        g = grade[a["tier"], a["id"], arm]
        u = a["usage"]
        config = [] if arm == "nearby" else bank[a["id"]][("compact" if arm == "compact" else "detailed") + "Schemas"]
        wire = a["transport"]
        fs = a["followups"]
        init = [e for e in wire if e["method"] in ("initialize", "tools/list")]
        calls = [e for e in wire if e["method"] == "tools/call"]
        opening = q[arm]["text"]
        base = q[arm]["tokens"]
        setup_tokens = tokens(p.compact(config)) if config else 0
        instructions = next(
            (e["response"]["result"].get("instructions", "") for e in init if e["method"] == "initialize"), ""
        )
        setup_tokens += tokens(instructions)
        model_evidence = tokens(p.prompt(q, arm)) + sum(e["sdkText"] for e in calls)
        row = dict(
            id=q["id"],
            tier=a["tier"],
            arm=arm,
            genre=q["group"],
            original=q["original"],
            supported=g["supported"],
            correct=g["correct"],
            sourceTokens=base + sum(v["sourceTokens"] for v in fs),
            openingTokens=base,
            openingSDKText=tokens(opening),
            attempts=a["attemptedCalls"],
            successful=len(fs),
            failed=a["attemptedCalls"] - len(fs),
            emptyMenu=not bank[q["id"]]["actualCompactResponse"]["structuredContent"]["openings"],
            actionCounts=dict(Counter(v["method"] for v in fs)),
            actualPromptAndSDKToolText=model_evidence,
            firstUseSchemaInstructions=setup_tokens,
            amortizedVisible=model_evidence + setup_tokens / 16,
            firstUseWire=sum(v["requestWire"] + v["responseWire"] for v in init),
            followupWire=sum(v["requestWire"] + v["responseWire"] for v in calls),
            grossInput=u["input_tokens"],
            cachedInput=u["cached_input_tokens"],
            uncachedInput=u["input_tokens"] - u["cached_input_tokens"],
            output=u["output_tokens"],
            seconds=a["elapsedMs"] / 1000,
            usedOpenedShortAlias=arm == "compact" and any(v["ref"] in a["answer"] for v in fs),
            receipt=a["receipt"],
        )
        rows.append(row)
        pairs[row["tier"], row["id"]][arm] = row
    metrics = {}
    for tier in study.native.MODELS:
        for arm in p.ARMS:
            x = [r for r in rows if r["arm"] == arm and r["tier"] == tier]
            metrics[tier + "/" + arm] = dict(
                n=len(x),
                supported=sum(r["supported"] for r in x),
                correct=sum(r["correct"] for r in x),
                failed=sum(r["failed"] for r in x),
                zeroOpens=sum(r["successful"] == 0 for r in x),
                medianSeconds=round(median(r["seconds"] for r in x), 2),
                **{
                    k: round(mean(r[k] for r in x), 2)
                    for k in (
                        "sourceTokens",
                        "openingSDKText",
                        "actualPromptAndSDKToolText",
                        "firstUseSchemaInstructions",
                        "amortizedVisible",
                        "firstUseWire",
                        "followupWire",
                        "grossInput",
                        "cachedInput",
                        "uncachedInput",
                        "output",
                        "successful",
                    )
                },
            )
    compares = {
        b: analysis.paired(pairs, b, "compact", {q: row["original"] for q, row in qs.items()})
        for b in ("detailed", "nearby")
    }
    data = dict(
        answers=study.filehash(p.OUT / "answers.json"),
        reviews=study.filehash(p.OUT / "reviews.json"),
        sample=study.filehash(p.OUT / "selection.json"),
        comparisons=compares,
        metrics=metrics,
        rows=rows,
    )
    study.write_once(p.OUT / "outcomes.json", data)
    print(p.compact(dict(comparisons=compares, metrics=metrics)), flush=True)


if __name__ == "__main__":
    report()
