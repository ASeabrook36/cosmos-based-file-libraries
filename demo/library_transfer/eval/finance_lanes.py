"""Fill disjoint unstarted native answer groups and a separate blind reviewer's cards using the frozen prompts."""

import concurrent.futures
import os
import shlex
import signal
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import native_financial_rows as finance
import study


def owner(action):
    matches = []
    for line in subprocess.check_output(["ps", "-axo", "pid=,command="], text=True).splitlines():
        s = line.strip().split(None, 1)
        if len(s) != 2:
            continue
        try:
            words = shlex.split(s[1])
        except ValueError:
            continue
        if len(words) == 5 and "python" in Path(words[0]).name.lower() and words[2:] == [action, "--workers", "4"]:
            if Path(words[1]).resolve() == Path(finance.__file__).resolve():
                matches.append(int(s[0]))
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one canonical native finance {action} owner, found {len(matches)}")
    return matches[0]


def parallel(action, jobs, remaining, issue):
    pid = owner(action)
    paused = False
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            pending = {pool.submit(issue, j) for j in jobs}
            while pending:
                # Four active native children can close together. Hold the exact canonical dispatcher
                # eight incomplete groups before this reservation, keeping every in-flight child intact.
                if not paused and remaining() <= 8:
                    assert owner(action) == pid
                    os.kill(pid, signal.SIGSTOP)
                    paused = True
                    print("Held canonical dispatcher at the disjoint reservation.", flush=True)
                ready, pending = concurrent.futures.wait(
                    pending, timeout=0.25, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for f in ready:
                    f.result()
    finally:
        if paused:
            os.kill(pid, signal.SIGCONT)
            print("Resumed canonical dispatcher.", flush=True)


def answers():
    out = finance.OUT
    d, qs = study.verify_seal(out)
    if (out / "answers.json").exists():
        return
    def path(j, a):
        return f"answer/{j['tier']}/{j['id']}-{a}"

    def done(j):
        return all((out / "sessions" / path(j, a) / "receipt.json").is_file() for a in j["arms"])

    schedule = d["schedule"]
    ranges = out / "disjoint-answer-lanes.json"
    if ranges.exists():
        cut = study.read(ranges)["cut"]
    else:
        missing = sum(not done(j) for j in schedule)
        cut = len(schedule) - max(0, (missing - 8) // 2)
        if cut >= len(schedule):
            return
        for j in schedule[cut:]:
            for a in j["arms"]:
                assert not (study.native.WORK / "sessions" / path(j, a)).exists()
                assert not (out / "sessions" / path(j, a)).exists()
        study.write_once(
            ranges,
            dict(
                cut=cut,
                groups=schedule[cut:],
                workers=4,
                sourceSeal=study.filehash(out / "freeze.json"),
                guard="Hold the canonical four-worker parent with eight incomplete groups before the reservation.",
            ),
        )

    def issue(j):
        q = qs[j["id"]]
        for a in j["arms"]:
            body = study.native.prompt(q["question"], q[a]["text"])
            study.native.session(path(j, a), body, study.native.live.FINAL, d["models"][j["tier"]], True)
        print("Completed reserved group", j["tier"], j["id"], flush=True)

    study.native.preflight()
    parallel(
        "answer", [j for j in schedule[cut:] if not done(j)], lambda: sum(not done(j) for j in schedule[:cut]), issue
    )
    assert all(done(j) for j in schedule[cut:])


def second_reviewer():
    out = finance.OUT
    for _ in range(720):
        if (out / "answers.json").exists() and any((out / "sessions" / "review").glob("r1-*")):
            break
        time.sleep(5)
    else:
        raise TimeoutError("No canonical finance reviewer appeared.")
    d, qs = study.verify_seal(out)
    gold = {q["id"]: q for q in study.read(study.ROOT / d["fixture"] / "gold.json")}
    cards = {}
    groups = defaultdict(set)
    for a in study.read(out / "answers.json"):
        q = gold[a["id"]]
        payload = dict(
            question=q["question"],
            referenceAnswer=q["answer"],
            facts=[f["text"] for f in q["facts"]],
            evidence=qs[a["id"]][a["arm"]]["neutralEvidence"],
            candidateAnswer=a["answer"],
        )
        key = study.common.idhash(payload)[:16]
        cards[key] = dict(caseId=key, **payload)
        groups[q["id"]].add(key)
    batches = [study.common.batches(groups, i, set(cards)) for i in [0, 1]]

    def loc(role, ids):
        return f"review/r{role + 1}-{study.common.idhash(ids)[:12]}"

    for ids in batches[1]:
        assert not (study.native.WORK / "sessions" / loc(1, ids)).exists()
        assert not (out / "sessions" / loc(1, ids)).exists()
    study.write_once(
        out / "disjoint-reviewer-lanes.json",
        dict(
            role=2,
            groups=batches[1],
            sourceSeal=study.filehash(out / "freeze.json"),
            physicalPromptSHA256={
                loc(1, ids): study.qc.digest(
                    (
                        study.common.ROLES[1] + "\n" + finance.RULES + "\n" + study.qc.encode([cards[i] for i in ids])
                    ).encode()
                )
                for ids in batches[1]
            },
        ),
    )

    def issue(ids):
        prompt = study.common.ROLES[1] + "\n" + finance.RULES + "\n" + study.qc.encode([cards[i] for i in ids])
        study.native.session(loc(1, ids), prompt, study.common.SCHEMA, study.JUDGE, True)

    def remaining():
        return sum(not (out / "sessions" / loc(0, ids) / "receipt.json").exists() for ids in batches[0])

    study.native.preflight()
    parallel("grade", batches[1], remaining, issue)
    print("Precomputed all independent second-reviewer cards.", flush=True)


if __name__ == "__main__":
    with study.context(finance.OUT, finance.STAGE), patch.object(study.native, "INSTRUCTION", finance.INSTRUCTION):
        answers()
        second_reviewer()
