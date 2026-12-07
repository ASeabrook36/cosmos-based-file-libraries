"""Replay a side-by-side model trace from sealed reader receipts without another model call."""

import argparse
import json

import study


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", required=True)
    p.add_argument("--question", required=True, help="Frozen question ID")
    p.add_argument("--tier", choices=list(study.native.MODELS), required=True)
    p.add_argument("--arms", nargs="+", help="Display only these reader names in this order")
    p.add_argument(
        "--sources", action="store_true", help="Print the original source text for every opening and follow-up"
    )
    opts = p.parse_args()
    out = study.root_for(opts.stage)
    d, packets = study.verify_seal(out)
    if opts.question not in packets:
        p.error("No such question in this stage")
    arms = opts.arms or d["arms"]
    if set(arms) - set(d["arms"]):
        p.error("Available readers: " + ", ".join(d["arms"]))
    q = packets[opts.question]
    answers = {
        z["arm"]: z for z in study.read(out / "answers.json") if z["tier"] == opts.tier and z["id"] == opts.question
    }
    reviews = {}
    if (out / "reviews.json").is_file():
        reviews = {
            z["arm"]: z
            for z in study.read(out / "reviews.json")["rows"]
            if z["tier"] == opts.tier and z["id"] == opts.question
        }
    print(q["question"], "\n", d["models"][opts.tier], sep="")
    for arm in arms:
        a = answers[arm]
        print(f"\n{arm}")
        print(f"  Opening: {q[arm]['tokens']} source tokens")
        if opts.sources:
            print(q[arm]["text"])
        for i, op in enumerate(a.get("followups", []), start=1):
            print(f"  Follow-up {i}: {op['tool']} {json.dumps(op['args'], ensure_ascii=False, sort_keys=True)}")
            if opts.sources:
                print(op["packet"]["text"])
        print("  " + a["answer"])
        if arm in reviews:
            r = reviews[arm]
            print(f"  Correct: {r['correct']}. Fully supported: {r['supported']}.")
        tokens = a["usage"]["input_tokens"] + a["usage"]["output_tokens"]
        print(
            f"  {a.get('followupCalls', 0)} follow-up calls, {tokens:,} full model tokens, {a['elapsedMs'] / 1000:.1f}s"
        )


if __name__ == "__main__":
    main()
