"""Archive the real included-quota guard observations with the completed stage receipts."""

import argparse

import study


def capture(stage):
    out = study.root_for(stage)
    design, _ = study.verify_seal(out)
    assert (out / "reviews.json").exists()
    cap = design["quotaGuardPercent"]
    source = study.native.WORK / "meter"
    rows = []
    for p in sorted(source.glob("*.json")):
        d = study.read(p)
        windows = [w["usedPercent"] for w in (d["primary"], d["secondary"]) if w]
        assert d["limitId"] == "codex" and d["spendControlReached"] is False and windows and max(windows) < cap
        rows.append(dict(timeNs=int(p.stem), sha256=study.filehash(p), **d))
    local_receipts = list((out / "sessions").rglob("receipt.json"))
    attempts = sum(len(study.read(p)["attempts"]) for p in local_receipts)
    assert len(rows) >= attempts and attempts > 0, (stage, len(rows), attempts)
    summary = dict(
        stage=stage,
        providerAttemptReceipts=attempts,
        guardObservations=len(rows),
        cutoffPercent=cap,
        first=rows[0],
        last=rows[-1],
        observations=rows,
        note="Account-level usage includes concurrent Codex work. Additional observations include stage preflights.",
    )
    study.write_once(out / "quota-guard.json", summary)
    print(
        stage,
        attempts,
        "provider attempts",
        len(rows),
        "meter readings",
        rows[0]["primary"]["usedPercent"],
        "to",
        rows[-1]["primary"]["usedPercent"],
        "percent of account window used",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", default="primary")
    a = p.parse_args()
    with study.context(study.root_for(a.stage), a.stage):
        capture(a.stage)
