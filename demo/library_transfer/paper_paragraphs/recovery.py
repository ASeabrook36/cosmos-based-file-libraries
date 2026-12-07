"""Preserve an exhausted transport or malformed grade after the original stage worker drains."""

import argparse
import fcntl
import json
import shutil
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication.transport import exhausted_rate_limit
from demo.library_transfer.scoped import quarantine_incomplete_review

from . import native


def preserve(panel, block):
    out = native.stage(panel, block)
    local = Path("/private/tmp") / ("fli-library-transfer-" + out.name + "-20261206")
    with (out / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        design, qs = study.verify_seal(out)
        assert design["quotaGuardPercent"] == 90 and not (out / "quota-guard.json").exists()
        episodes = 0
        for p in sorted((local / "sessions").rglob("attempt-3.json")):
            folder = p.parent
            key = folder.relative_to(local / "sessions")
            if (out / "sessions" / key / "receipt.json").exists():
                continue
            desc = exhausted_rate_limit(folder)
            if desc is None:
                continue
            prompt = (folder / "input.txt").read_text()
            if key.parts[0] == "answer":
                uid, arm = folder.name.rsplit("-", 1)
                assert prompt == study.native.prompt(qs[uid]["question"], qs[uid][arm]["text"])
            elif key.parts[0] == "review":
                cards = json.loads(prompt[prompt.rindex("\n[") + 1 :])
                ids = [c["caseId"] for c in cards]
                assert folder.name.split("-")[-1] == study.common.idhash(ids)[:12]
                assert all(
                    c["caseId"] == study.common.idhash({k: v for k, v in c.items() if k != "caseId"})[:16]
                    for c in cards
                )
            else:
                raise ValueError("Unexpected session type")
            hashes = {str(f.relative_to(folder)): study.filehash(f) for f in folder.rglob("*") if f.is_file()}
            identity = study.qc.digest(json.dumps(hashes, sort_keys=True).encode())[:16]
            public = out / "transport-archive" / key / identity
            archived = local / "transport-archive" / key / identity
            public.parent.mkdir(parents=True, exist_ok=True)
            if not public.exists():
                shutil.copytree(folder, public)
            assert all(study.filehash(public / k) == v for k, v in hashes.items())
            archived.parent.mkdir(parents=True, exist_ok=True)
            assert not archived.exists()
            folder.rename(archived)
            study.write_once(
                public / "archive.json",
                dict(
                    case=str(key),
                    sourceFiles=hashes,
                    **desc,
                    promptSHA256=study.qc.digest(prompt.encode()),
                    reason="HTTP 429 on all three attempts, zero completed turns.",
                ),
            )
            episodes += 1
        print("Preserved", episodes, "uncompleted rate-limited episodes", flush=True)
        with patch.object(quarantine_incomplete_review, "STAGE", out.name):
            quarantine_incomplete_review.quarantine()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    cli.add_argument("block", type=int, choices=(1, 2))
    a = cli.parse_args()
    preserve(a.panel, a.block)
