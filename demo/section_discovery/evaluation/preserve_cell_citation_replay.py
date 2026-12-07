"""Pack the raw worksheet-study model receipts, then restore them and verify both studies entirely offline."""

import argparse
import hashlib
import re
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from quota_cli import load
from run_cell_citation_transfer import HERE, ROOT

RAW = re.compile(r"input\.txt|schema\.json|receipt\.json|events-[1-9]\d*\.jsonl|(?:reply|failure)-[1-9]\d*\.json")
STUDY_ID = re.compile(r"gpt-(?:6-luna|6\.2-sol)-(?:current|combined)-[A-Z][0-9]{2}")
SEALS = {"freeze.json", "search-ms.json", "answers.json", "spelling/freeze.json"}


def allowed(name):
    if name in SEALS:
        return True
    parts = PurePosixPath(name).parts
    if len(parts) != 4:
        return False
    category, job, phase, filename = parts
    return bool(
        category in {"sessions", "spelling"}
        and STUDY_ID.fullmatch(job)
        and ((phase == "answer" and category == "sessions") or re.fullmatch(r"judge-[1-3]", phase))
        and RAW.fullmatch(filename)
    )


def pack(work, output):
    selected = {}
    for path in work.rglob("*"):
        name = path.relative_to(work).as_posix()
        if allowed(name):
            assert path.is_file() and not path.is_symlink()
            selected[name] = path
    assert SEALS <= selected.keys()
    completed = Counter(PurePosixPath(k).parts[0] for k in selected if k.endswith("/receipt.json"))
    planned = len(load(work / "freeze.json")["schedule"])
    assert sum(k.endswith("/answer/receipt.json") for k in selected) == planned
    assert completed["sessions"] >= planned * 3 and completed["spelling"] >= 2 * len(
        load(work / "spelling/freeze.json")["affected"]
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".zip", delete=False) as tmp:
        target = Path(tmp.name)
    try:
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
            for name, path in sorted(selected.items()):
                info = ZipInfo(name, date_time=(2026, 12, 4, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(info, path.read_bytes())
        with ZipFile(target) as archive, tempfile.TemporaryDirectory() as directory:
            assert archive.testzip() is None and set(archive.namelist()) == selected.keys()
            scratch = Path(directory)
            for entry in archive.infolist():
                assert allowed(entry.filename) and entry.external_attr >> 16 == stat.S_IFREG | 0o600
                data = archive.read(entry)
                assert data == selected[entry.filename].read_bytes()
                saved = scratch / entry.filename
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.touch(mode=0o600, exist_ok=False)
                saved.write_bytes(data)
            for script in ("run_cell_citation_transfer.py", "review_cell_citation_spelling.py"):
                subprocess.run(
                    [sys.executable, str(HERE / script), "replay", "--work", str(scratch)], check=True, cwd=ROOT
                )
        target.chmod(0o600)
        target.replace(output)
    finally:
        target.unlink(missing_ok=True)
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    signature = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"{len(selected)} verified members, {dict(completed)} receipts, SHA-256 {signature}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--output", type=Path, default=ROOT / "output/worksheet-citation-run-replay.zip")
    a = p.parse_args()
    pack(a.work.resolve(), a.output.resolve())


if __name__ == "__main__":
    main()
