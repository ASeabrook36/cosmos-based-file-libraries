"""Repeat the frozen local visibility protocol on a separately sealed long-document library."""

import argparse
from contextlib import closing
from pathlib import Path

import run_trial as base
from reader import Library

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "long_fixture"
WORK = Path("/private/tmp/fli-structure-visibility-long-20261204")
RECORD = base.ROOT / "records/local-structure-visibility-long-trials-20261204.json"


def extra_files():
    return {
        str(p.relative_to(base.ROOT)): base.qc.digest(p.read_bytes())
        for p in (Path(__file__).resolve(), HERE / "long-protocol.md")
    }


def transfer_inputs(work):
    # The original runner has a module-level fixture location. Its full freeze is preserved unmodified below
    # shared-inputs/. The outer seal also pins this driver and the long-document protocol.
    base.FIXTURE = FIXTURE
    common = base.freeze(work / "shared-inputs")
    seal = {**common, "files": {**common["files"], **extra_files()}}
    assert len(seal["questions"]) == 12 and len(seal["schedule"]) == 48
    assert len({base.key(job) for job in seal["schedule"]}) == 48
    target = work / "freeze.json"
    if target.exists():
        assert base.read_json(target) == seal, "Frozen long-study inputs changed"
    else:
        base.qc.save(target, seal)
    return seal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", "run", "publish", "replay"])
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--record", type=Path, default=RECORD)
    parser.add_argument("--expect-freeze")
    args = parser.parse_args()
    work, record_path = args.work.resolve(), args.record.resolve()
    if work == base.WORK.resolve() or record_path == base.RECORD.resolve():
        parser.error("The long study needs its own work directory and record")
    stored = None
    if args.stage == "replay":
        stored = base.read_json(record_path)
        seal = stored["freeze"]
        assert extra_files().items() <= seal["files"].items()
        for f, digest in seal["files"].items():
            assert base.qc.digest((base.ROOT / f).read_bytes()) == digest
    else:
        seal = transfer_inputs(work)
    fingerprint = base.digest_obj(seal)
    print("long study seal", fingerprint, flush=True)
    if args.stage == "freeze":
        return
    if stored:
        assert fingerprint == stored["freezeSHA256"] and len(stored["trials"]) == len(seal["schedule"]) == 48
    if args.stage == "run":
        if args.expect_freeze != fingerprint:
            parser.error("Live runs require the preapproved long-study freeze digest")
        base.qc.check_login()
        base.meter(work)
        (work / "neutral").mkdir(exist_ok=True)
    rows = []
    with closing(Library(FIXTURE / "corpus")) as lib:
        for i, job in enumerate(seal["schedule"]):
            if args.stage == "run":
                base.run_one(work, lib, seal, job)
                continue
            if stored:
                row = stored["trials"][i]
            else:
                row = base.read_json(work / "trials" / base.key(job) / "trace.json")
            assert all(row[k] == v for k, v in job.items())
            base.verify_row(lib, seal, row, work if args.stage == "publish" else None)
            rows.append(row)
    if args.stage == "run":
        return
    sessions = [d["thread"] for r in rows for d in r["decisions"] if d["thread"]]
    assert len(sessions) == len(set(sessions))
    if args.stage == "publish":
        base.qc.save(record_path, {"freezeSHA256": fingerprint, "freeze": seal, "trials": rows})
    print("verified", len(rows), "trials and", len(sessions), "model turns", flush=True)


if __name__ == "__main__":
    main()
