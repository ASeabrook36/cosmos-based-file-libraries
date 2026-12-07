"""Preserve and independently restore exact model receipts without private environment or billing logs."""

import argparse
import hashlib
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import run_trial as live

RAW = r"(?:input\.txt|schema\.json|receipt\.json|events-\d+\.jsonl|(?:reply|attempt)-\d+\.json)"
TRIAL = r"trials/[12]-(?:flat|structure)-[A-Za-z0-9_-]+/"
PRIVATE_FILES = re.compile(rf"(?:(?:shared-inputs/)?freeze\.json|{TRIAL}(?:trace\.json|decisions/\d\d/{RAW}))")
REVIEW_FILES = re.compile(rf"blind-review/grades/reviewer-[123]-\d\d/{RAW}")


def run(work, output, record, include_reviews, entry, review_entry):
    def choose(name):
        return PRIVATE_FILES.fullmatch(name) or (include_reviews and REVIEW_FILES.fullmatch(name))

    selected = {p.relative_to(work).as_posix(): p for p in work.rglob("*") if choose(p.relative_to(work).as_posix())}
    assert all(p.is_file() and not p.is_symlink() for p in selected.values())
    expected = {f"trials/{live.key(job)}/trace.json" for job in live.read_json(work / "freeze.json")["schedule"]}
    assert expected == {name for name in selected if name.endswith("/trace.json")}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as staging, tempfile.TemporaryDirectory() as restore_dir:
        temp = Path(staging) / output.name
        with ZipFile(temp, "w") as z:
            for name, path in sorted(selected.items()):
                info = ZipInfo(name, date_time=(2026, 12, 4, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                z.writestr(info, path.read_bytes())
        scratch = Path(restore_dir)
        with ZipFile(temp) as z:
            assert z.testzip() is None and set(z.namelist()) == set(selected)
            for info in z.infolist():
                assert choose(info.filename) and info.external_attr >> 16 == stat.S_IFREG | 0o600
                local = scratch / info.filename
                local.parent.mkdir(parents=True, exist_ok=True)
                local.touch(mode=0o600, exist_ok=False)
                local.write_bytes(z.read(info))
                assert local.read_bytes() == selected[info.filename].read_bytes()
        fresh = scratch / "republished.json"
        subprocess.run(
            [sys.executable, str(entry), "publish", "--record", str(fresh), "--work", str(scratch)], check=True
        )
        assert fresh.read_bytes() == record.read_bytes()
        if include_reviews:
            command = [sys.executable, str(review_entry), "--work", str(scratch / "blind-review")]
            if entry.name == "run_long_trial.py":
                command.append("--long")
            subprocess.run(command, check=True)
        temp.chmod(0o600)
        temp.replace(output)
    print(
        f"{len(selected)} verified restored members, {output.stat().st_size} bytes, "
        f"SHA256 {hashlib.sha256(output.read_bytes()).hexdigest()}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=live.WORK)
    parser.add_argument("--record", type=Path, default=live.RECORD)
    parser.add_argument("--output", type=Path, default=live.ROOT / "output/structure-visibility-replay.zip")
    parser.add_argument("--reviews", action="store_true")
    parser.add_argument("--entry", type=Path, default=live.HERE / "run_trial.py")
    parser.add_argument("--review-entry", type=Path, default=live.HERE / "review_answers.py")
    opts = parser.parse_args()
    run(opts.work.resolve(), opts.output.resolve(), opts.record.resolve(), opts.reviews, opts.entry, opts.review_entry)


if __name__ == "__main__":
    main()
