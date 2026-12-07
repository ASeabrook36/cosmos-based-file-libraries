"""Measure which tools were available, chosen, executed and cited on the original frozen hits."""

import argparse
import re
from collections import Counter

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import load, sha, wire

from . import actions, interactive, offline, offline_grades


def trace(r):
    menu = "\n\nAvailable reads\n" + wire(r["offered"])
    _, end, followup = r["visibleText"].partition(menu)
    if not end:
        raise ValueError("Recorded menu differs from the shown source choices")
    chosen = r["decision"].get("action") or "malformed"
    hit = r["decision"].get("hit")
    offered = {a for s in r["offered"] for a in s["actions"]}
    legal = (chosen == "finish" and hit == 0) or any(hit == s["hit"] and chosen in s["actions"] for s in r["offered"])
    if r["actionValid"] and not legal:
        raise ValueError("Execution recorded an unavailable action")
    handles = set()
    for s in r["sources"]:
        label = s["citation"]
        title = "Verified original-source operation" if label == "V1" else s["path"]
        if re.search(r"(?:^|\n\n)" + re.escape(f"[{label}] {title}\n"), followup):
            handles.add(label)
    cited = set()
    for value in (r["answer"] or {}).get("citations") or []:
        match = offline_grades.HANDLE.fullmatch(str(value).strip())
        if match:
            cited.add(match[1].upper())
    return dict(
        id=r["id"],
        panel=r["panel"],
        tier=r["size"],
        menu=r["arm"],
        available=sorted(offered),
        chosen=chosen,
        offeredOnSelectedHit=legal,
        successful=r["actionValid"],
        followupHandles=sorted(handles),
        citedFollowup=sorted(handles & cited),
        calls=len(r["calls"]),
        promptTokens=r["usage"]["prompt_tokens"],
        outputTokens=r["usage"]["completion_tokens"],
    )


def assess(root):
    rows = []
    for tier in offline.MODELS:
        locks = study.read(root / (tier + "-complete.json"))
        for key, expected in sorted(locks["cases"].items()):
            path = root / tier / (sha(key) + ".json.gz")
            assert study.filehash(path) == expected
            r = load(path)
            assert key == wire([r["panel"], r["id"], r["arm"]])
            assert r["size"] == tier and sha(r["visibleText"]) == r["visibleSHA256"]
            rows.append(trace(r))
    groups = {}
    for tier in offline.MODELS:
        for menu in ("read", "source"):
            group = [r for r in rows if r["tier"] == tier and r["menu"] == menu]
            counts = {}
            for action in ("nearby", "whole", "context", "calculate"):
                selected = [r for r in group if r["chosen"] == action]
                counts[action] = dict(
                    available=sum(action in r["available"] for r in group),
                    chosen=len(selected),
                    chosenOnValidHit=sum(r["offeredOnSelectedHit"] for r in selected),
                    executed=sum(r["successful"] for r in selected),
                    citedFollowup=sum(bool(r["citedFollowup"]) for r in selected),
                )
            groups[tier + "/" + menu] = dict(
                trajectories=len(group),
                actions=counts,
                decisions=dict(Counter(r["chosen"] for r in group)),
                successful=sum(r["successful"] for r in group),
                extraAvailable=sum(bool(set(r["available"]) & set(actions.EXTRA)) for r in group),
                calls=sum(r["calls"] for r in group),
            )
    study.write_once(root / "usage-by-action.json", dict(groups=groups, traces=rows))
    return groups


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["pilot", "strict"])
    assess(interactive.RESULT / cli.parse_args().stage)
