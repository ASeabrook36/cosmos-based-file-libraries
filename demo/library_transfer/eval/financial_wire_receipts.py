"""Verify the included-quota meter on every completed native call and count actual citation choices."""

import re
from collections import Counter, defaultdict

from demo.library_transfer.eval import financial_wire_native as trial
from demo.library_transfer.eval import study, supplement


def run():
    out = trial.OUT
    design, qs = study.verify_seal(out)
    assert (out / "results.json").is_file()
    answers = study.read(out / "answers.json")
    grades = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    assert len(answers) == len(grades) == 96
    guard = out / "included-supplement"
    observed = defaultdict(list)
    utilization = []
    for f in sorted((guard / "meter").glob("*.json")):
        rec = study.read(f)
        limit = supplement.allowed(rec["reading"])
        assert limit and rec["stage"] == trial.STAGE
        used = max(r["usedPercent"] for r in (rec["reading"]["primary"], rec["reading"]["secondary"]) if r)
        utilization.append(used)
        if rec["folder"]:
            assert type(rec["slot"]) is int and 0 <= rec["slot"] < max(n for _, n in supplement.LIMITS)
            observed[rec["folder"]].append(study.filehash(f))
        else:
            assert rec["slot"] is None
    previous_usage = list(utilization)
    earlier = set(observed)
    fresh = out / "fresh-window"
    policy = study.read(fresh / "protocol.json")
    fresh_usage = []
    for f in sorted((fresh / "meter").glob("*.json")):
        rec = study.read(f)
        reading = rec["reading"]
        assert reading["primary"]["resetsAt"] == policy["newPrimaryResetAt"]
        windows = [w["usedPercent"] for w in (reading["primary"], reading["secondary"]) if w]
        assert windows and all(0 <= w < policy["includedOnlyCutoff"] for w in windows)
        assert reading["limitId"] == "codex" and reading["spendControlReached"] is False
        assert rec["stage"] == trial.STAGE
        fresh_usage.append(max(windows))
        if rec["folder"]:
            assert rec["folder"] not in earlier
            observed[rec["folder"]].append(study.filehash(f))
    utilization.extend(fresh_usage)
    receipts = list((out / "sessions").rglob("receipt.json"))
    attempts = 0
    for f in receipts:
        r = study.read(f)
        location = str(f.parent.relative_to(out))
        assert len(observed[location]) == len(r["attempts"]), location
        attempts += len(r["attempts"])
    assert len(receipts) == len(observed)
    actual = defaultdict(Counter)
    choices = []
    for a in answers:
        arm, qid, tier = a["arm"], a["id"], a["tier"]
        p = qs[qid][arm]
        claims = set(re.findall(r"\bt[1-9]\d*\b", a["answer"]))
        known = claims & p["aliases"].keys()
        g = grades[tier, qid, arm]
        item = dict(
            id=qid,
            arm=arm,
            tier=tier,
            offered=len(p["aliases"]),
            cited=sorted(known),
            unknown=sorted(claims - known),
            supported=g["supported"],
            correct=g["correct"],
        )
        counts = actual[arm]
        counts["n"] += 1
        counts["withOffer"] += bool(p["aliases"])
        counts["withValidAlias"] += bool(known)
        counts["withUnknownAlias"] += bool(claims - known)
        counts["supportedWithValidAlias"] += g["supported"] and bool(known)
        counts["supportedWithoutAlias"] += g["supported"] and not known
        choices.append(item)
    study.write_once(
        out / "receipt-audit.json",
        dict(
            freezeSHA256=study.filehash(out / "freeze.json"),
            gradeSHA256=study.filehash(out / "reviews.json"),
            meterProtocolSHA256=study.filehash(guard / "protocol.json"),
            refreshedProtocolSHA256=study.filehash(fresh / "protocol.json"),
            priorWindow=dict(readings=len(previous_usage), used=[min(previous_usage), max(previous_usage)]),
            freshWindow=dict(readings=len(fresh_usage), used=[min(fresh_usage), max(fresh_usage)]),
            attempts=attempts,
            completedSessions=len(receipts),
            meterReadings=len(utilization),
            minUsedPercent=min(utilization),
            maxUsedPercent=max(utilization),
            meterByFolder=dict(observed),
            citedByArm={k: dict(c) for k, c in actual.items()},
            choices=choices,
            interpretation="Counts describe which citations models actually supplied. Answers with and without aliases "
            "are model-selected subgroups. Both included-quota periods had per-attempt admission and separate meters.",
        ),
    )
    print(attempts, len(utilization), min(utilization), max(utilization), dict(actual), design["models"])


if __name__ == "__main__":
    run()
