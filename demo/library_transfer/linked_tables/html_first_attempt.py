"""Blind sensitivity for the first completed ordinary answer, including empty inventory probes."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

from demo.library_transfer import analysis
from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.compact_usability.trial import visible
from demo.library_transfer.eval import study
from demo.library_transfer.eval.compact_finish import wait_for
from demo.library_transfer.published_pdf.strict_completion import source_only

from .html_protocol_costs import costs

OUT = study.root_for("mixed-mcp-first")
EMPTY = {"list_mcp_resources": {"resources": []}, "list_mcp_resource_templates": {"resourceTemplates": []}}


def plan():
    study.verify_seal(p.OUT)
    study.write_once(
        OUT / "plan.json",
        dict(
            source=study.filehash(p.OUT / "freeze.json"),
            code=study.filehash(Path(__file__)),
            archiveCode=study.filehash(Path(__file__).with_name("html_protocol_costs.py")),
            rule="For every native answer with an archived empty-inventory probe, replace the accepted ordinary reply "
            "with the earliest completed attempt by original event-log creation time. Verify identical prompt, empty "
            "inventory and zero source calls. Keep every other answer and reuse identical blinded cards. All 16 files "
            "and both tiers remain. Supplement fixed before any complete primary answers or reviews existed.",
        ),
    )


def first_answer(entries, q, accepted):
    item = min(entries, key=lambda v: v["firstCreatedNS"])
    assert accepted["arm"] == "nearby"
    archive = p.OUT / item["archive"]
    assert study.filehash(archive) == item["sha256"]
    files = json.loads(gzip.decompress(archive.read_bytes()))["files"]
    assert files["input.txt"] == p.prompt(q, "nearby")
    assert json.loads(files["schema.json"]) == study.native.live.FINAL
    runs = []
    count = 0
    for key in sorted(k for k in files if k.startswith("events-")):
        events = [json.loads(line) for line in files[key].splitlines() if line.startswith("{")]
        turns = [x for x in events if x["type"] == "turn.completed"]
        clean = []
        for event in events:
            it = event.get("item", {})
            if it.get("type") != "mcp_tool_call":
                clean.append(event)
                continue
            assert it["server"] == "codex" and it["tool"] in EMPTY and it["arguments"] == {}
            if event["type"] == "item.completed":
                assert it["status"] == "completed" and not it.get("error")
                content = it["result"]["content"]
                assert len(content) == 1 and content[0]["type"] == "text"
                assert json.loads(content[0]["text"]) == EMPTY[it["tool"]]
                count += 1
        study.qc.verify_events(clean)
        if turns:
            assert len(turns) == 1
            answer = json.loads(
                next(
                    e["item"]["text"]
                    for e in reversed(clean)
                    if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
                )
            )
            uid = next(e["thread_id"] for e in clean if e["type"] == "thread.started")
            runs.append((answer, uid, turns[0]["usage"]))
    assert len(runs) == 1 and count
    answer, uid, usage = runs[0]
    assert usage == item["usage"]
    return {
        **accepted,
        "answer": answer["answer"],
        "thread": uid,
        "usage": usage,
        "elapsedMs": item["seconds"] * 1000,
        "receipt": str(archive.relative_to(study.ROOT)),
        "attemptedCalls": count,
        "emptyInventoryCalls": count,
        "firstArchived": True,
    }


def join():
    design, qs = study.verify_seal(p.OUT)
    primary = study.read(p.OUT / "answers.json")
    archive = costs()
    actual = []
    for a in primary:
        rejects = archive.get(a["receipt"])
        actual.append(first_answer(rejects, qs[a["id"]], a) if rejects else {**a, "firstArchived": False})
    assert len({a["thread"] for a in actual}) == len(actual) == 96
    joined = dict(
        design,
        reusedStage=p.OUT.name,
        stage=OUT.name,
        files={
            str(x.relative_to(study.ROOT)): study.filehash(x)
            for x in (
                p.OUT / "freeze.json",
                p.OUT / "answers.json",
                OUT / "plan.json",
                *(
                    p.OUT / v["archive"]
                    for vs in archive.values()
                    for v in vs
                    if v["archive"].startswith("excluded-originals/answer/")
                ),
            )
        },
    )
    study.write_once(OUT / "design.json", joined)
    study.write_once(OUT / "packets.json", study.read(p.OUT / "packets.json"))
    study.write_once(
        OUT / "freeze.json",
        dict(designSHA256=study.filehash(OUT / "design.json"), packetsSHA256=study.filehash(OUT / "packets.json")),
    )
    study.write_once(OUT / "answers.json", actual)
    return qs, actual


def run(action, workers):
    if action == "plan":
        assert not (p.OUT / "answers.json").exists() and not (p.OUT / "reviews.json").exists()
        plan()
        return
    plan()
    if action == "queue":
        wait_for(p.OUT / "outcomes.json")
    qs, actual = join()
    with study.context(OUT, OUT.name), source_only(OUT):
        if action != "verify" and not (OUT / "reviews.json").exists():
            study.grades(OUT, True, workers, visible_evidence=visible)
        study.grades(OUT, False, workers, visible_evidence=visible)
    rows = study.read(OUT / "reviews.json")["rows"]
    cases = {(a["tier"], a["id"], a["arm"]): a for a in actual}
    pairs = defaultdict(dict)
    counts = Counter()
    for r in rows:
        a = cases[r["tier"], r["id"], r["arm"]]
        if not a["firstArchived"]:
            assert r["reusedGrade"]
        pares = dict(r, genre=qs[r["id"]]["group"])
        pairs[r["tier"], r["id"]][r["arm"]] = pares
        counts[r["tier"] + "/" + r["arm"]] += int(r["supported"])
    output = dict(
        files=len(qs),
        replacedFirstOrdinary=sum(a["firstArchived"] for a in actual),
        newCards=sum(not r["reusedGrade"] for r in rows),
        supported=dict(counts),
        compactVsFirstNearby=analysis.paired(pairs, "nearby", "compact", {i: q["original"] for i, q in qs.items()}),
    )
    study.write_once(OUT / "outcomes.json", output)
    print(output, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("plan", "queue", "live", "verify"))
    cli.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    args = cli.parse_args()
    run(args.action, args.workers)
