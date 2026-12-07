"""Verified answer outcomes and complete native usage for the faithful project controls."""

import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from statistics import mean, median

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.join import verify_stage
from demo.library_transfer.geometry.report import table

from .native_pairs import run as refresh_pairs
from .sizes import OUT


def run():
    stages = [
        "current-v1-primary",
        "current-v1-unscoped",
        *["current-size-" + n for n in ("u1", "u2", "scope-b", "scope-c")],
    ]
    decisions = []
    pending = []
    for stage in stages:
        root = study.root_for(stage)
        status, verified = verify_stage(stage)
        if not verified:
            d = study.read(root / "design.json")
            model_counts = Counter()
            for p in (root / "sessions/answer").glob("*/*/receipt.json"):
                model_counts[p.parents[1].name] += 1
            pending.append(
                dict(stage=stage, status=status["status"], newAnswerReceipts=model_counts, guard=d["quotaGuardPercent"])
            )
            continue
        _, packets = study.verify_seal(root)
        grouped = defaultdict(list)
        for (tier, qid, arm), a in verified["answers"].items():
            grouped[tier, arm].append((qid, a, verified["grades"][tier, qid, arm], packets[qid][arm]))
        for (tier, arm), rs in grouped.items():
            usage = Counter()
            full = []
            invocations = []
            for _, a, _, _ in rs:
                usage.update(a["usage"])
                source = root
                receipt = source / "sessions" / a["receipt"] / "receipt.json"
                while not receipt.exists():
                    parent = study.read(source / "design.json").get("reusedStage")
                    if not parent:
                        raise FileNotFoundError(receipt)
                    source = study.root_for(parent)
                    receipt = source / "sessions" / a["receipt"] / "receipt.json"
                events = study.read(receipt)
                assert events["inputSHA256"] == a["promptSHA256"]
                invocations.append(len(events["attempts"]))
                full.append(a["usage"]["input_tokens"] + a["usage"]["output_tokens"])
            timing = [a["elapsedMs"] for _, a, _, _ in rs]
            decisions.append(
                dict(
                    stage=stage,
                    tier=tier,
                    arm=arm,
                    n=len(rs),
                    nativeAnswerSessions=len(rs),
                    newNativeAnswerSessions=sum(a["reusedFrom"] is None for _, a, _, _ in rs),
                    nativeAnswerInvocations=sum(invocations),
                    fullySupported=sum(g["supported"] for _, _, g, _ in rs),
                    inputTokens=usage["input_tokens"],
                    cachedInput=usage["cached_input_tokens"],
                    outputTokens=usage["output_tokens"],
                    reasoningOutput=usage["reasoning_output_tokens"],
                    uncachedInput=usage["input_tokens"] - usage["cached_input_tokens"],
                    totalTokens=sum(full),
                    meanFullTokens=round(mean(full), 1),
                    meanPacketTokens=round(mean(p["tokens"] for *_, p in rs), 1),
                    medianFullTokens=median(full),
                    meanElapsedSec=round(mean(timing) / 1000, 2),
                    medianElapsedSec=round(median(timing) / 1000, 2),
                )
            )
    stamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    data = dict(asOfUTC=stamp, verified=decisions, pending=pending)
    (OUT / "native-latest.json").write_text(json.dumps(data, indent=2) + "\n")
    text = [
        "# Native answer outcomes and usage",
        "Snapshot recorded at " + stamp + ".",
        (
            "Fully supported means the answer is correct on each fact and cites visible source evidence for "
            "it. Counts are published by complete verified panel and reader. Full tokens include the "
            "provider's entire native input and output, including cached input. Wall time includes shared "
            "host and service load."
        ),
        table(
            [
                "Stage",
                "Model",
                "Arm",
                "Supported/all",
                "Mean full tokens",
                "Mean source tokens",
                "Total input",
                "Total cached input",
                "Total output",
                "Median elapsed seconds",
            ],
            [
                [
                    r["stage"],
                    r["tier"],
                    r["arm"],
                    f"{r['fullySupported']}/{r['n']}",
                    r["meanFullTokens"],
                    r["meanPacketTokens"],
                    r["inputTokens"],
                    r["cachedInput"],
                    r["outputTokens"],
                    r["medianElapsedSec"],
                ]
                for r in decisions
            ],
        ),
    ]
    if pending:
        text += [
            "## Pending",
            table(
                ["Stage", "Status", "New answer receipts by model"],
                [[r["stage"], r["status"], dict(r["newAnswerReceipts"])] for r in pending],
            ),
        ]
    (OUT / "native-readout.md").write_text("\n\n".join(text) + "\n")


if __name__ == "__main__":
    run()
    refresh_pairs()
