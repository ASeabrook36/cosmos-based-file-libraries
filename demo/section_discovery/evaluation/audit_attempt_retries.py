"""Account for provider attempts excluded from accepted model transcripts without publishing their contents."""

import argparse
import json
from collections import Counter
from pathlib import Path

from quota_cli import digest, load, save


def summarize(work):
    accepted = 0
    extra = []
    usage = Counter()
    events_count = 0
    for path in sorted(work.rglob("receipt.json")):
        receipt = load(path)
        if not {"attempt", "eventsHash", "provider"} <= receipt.keys():
            continue
        folder = path.parent
        accepted += 1
        for event in sorted(folder.glob("events-*.jsonl")):
            events_count += 1
            attempt = int(event.stem.rsplit("-", 1)[1])
            if attempt == receipt["attempt"]:
                continue
            records = []
            for line in event.read_text().splitlines():
                if line.startswith("{"):
                    try:
                        records.append(json.loads(line))
                    except ValueError:
                        pass
            quota = [r.get("usage", {}) for r in records if r.get("type") == "turn.completed"]
            for u in quota:
                usage.update(u)
            calls = []
            for r in records:
                item = r.get("item", {})
                if r.get("type") != "item.completed" or item.get("type") != "mcp_tool_call":
                    continue
                typename = item.get("tool")
                summary = {"server": item.get("server"), "tool": typename}
                if typename == "list_mcp_resources":
                    result = item.get("result", {})
                    for c in result.get("content", []) if isinstance(result, dict) else []:
                        if c.get("type") == "text":
                            try:
                                data = json.loads(c["text"])
                            except ValueError:
                                continue
                            if isinstance(data, dict) and isinstance(data.get("resources"), list):
                                summary["countReturnedResources"] = len(data["resources"])
                calls.append(summary)
            extra.append(
                {
                    "receiptFolder": str(folder.relative_to(work)),
                    "excludedAttempt": attempt,
                    "acceptedAttempt": receipt["attempt"],
                    "eventsSHA256": digest(event.read_bytes()),
                    "reportedUsage": quota,
                    "toolCalls": calls,
                }
            )
    return {
        "acceptedReceipts": accepted,
        "providerAttemptEventFilesInThoseFolders": events_count,
        "excludedEvents": extra,
        "availableExcludedUsage": dict(usage),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", nargs="+", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    result = {w.name: summarize(w) for w in args.work}
    save(
        args.output,
        {
            "studies": result,
            "interpretation": "Previously rejected or incomplete attempts are separate from "
            "the successful decision and review cost summaries. Some transports do not report usage.",
        },
    )
    print({name: len(r["excludedEvents"]) for name, r in result.items()})


if __name__ == "__main__":
    main()
