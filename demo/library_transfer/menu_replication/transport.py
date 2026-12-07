"""Preserve failed rate-limited calls before retrying the same prompt after its process lock releases."""

import argparse
import fcntl
import gzip
import json
import shutil
from pathlib import Path

from demo.library_transfer.capability_panel import prepare
from demo.library_transfer.eval import study

from . import bank, run


def exhausted_rate_limit(folder):
    """Describe three evidenced throttles without a completed turn, or leave the case alone."""
    attempt_files = {p.name for p in folder.glob("attempt-*.json")}
    if attempt_files != {f"attempt-{n}.json" for n in range(1, 4)}:
        return None
    receipt = folder / "receipt.json"
    if receipt.exists() and study.read(receipt).get("decision"):
        return None
    threads = []
    elapsed = 0
    for n in range(1, 4):
        info = study.read(folder / f"attempt-{n}.json")
        if info["n"] != n or info.get("completedTurns") or info.get("returnCode", info.get("exitCode")) in (None, 0):
            return None
        plain = folder / f"events-{n}.jsonl"
        compressed = folder / f"events-{n}.jsonl.gz"
        if plain.exists() == compressed.exists():
            return None
        data = plain.read_bytes() if plain.is_file() else gzip.decompress(compressed.read_bytes())
        assert study.qc.digest(data) == info["eventsSHA256"]
        events = [json.loads(line) for line in data.splitlines() if line.startswith(b"{")]
        if any(e["type"] == "turn.completed" or "usage" in e for e in events):
            return None
        errors = [str(e).lower() for e in events if e["type"] in ("error", "turn.failed")]
        if not any("429" in e for e in errors):
            return None
        if any(
            word in e
            for e in errors
            for word in ("spend control", "usage limit", "quota exhausted", "insufficient_quota")
        ):
            return None
        threads.extend(e["thread_id"] for e in events if e["type"] == "thread.started")
        elapsed += info["elapsedMs"]
    return dict(eventThreads=threads, elapsedMs=elapsed, attempts=3)


def archive(stage):
    public = {"ordinary": bank.ORDINARY, "interactive": bank.MAIN}[stage]
    local = Path("/private/tmp") / ("fli-library-transfer-" + public.name + "-20261206")
    with (public / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        design, rows = study.verify_seal(public)
        assert design["quotaGuardPercent"] == 90 and not (public / "reviews.json").exists()
        answer_root = public if stage == "interactive" else local
        folders = [(answer_root, p) for p in sorted((answer_root / "sessions" / "answer").glob("*/*"))]
        folders += [(local, p) for p in sorted((local / "sessions" / "review").glob("*"))]
        archived = []
        for root, folder in folders:
            if not folder.is_dir():
                continue
            rel = folder.relative_to(root / "sessions")
            published = public / "sessions" / rel / "receipt.json"
            if published.exists():
                continue
            episode = exhausted_rate_limit(folder)
            if not episode:
                continue
            if root == local:
                prompt = (folder / "input.txt").read_text()
                if rel.parts[0] == "answer":
                    uid, arm = folder.name.rsplit("-", 1)
                    q = rows[uid]
                    with run.active_file_prompt():
                        assert prompt == study.native.prompt(q["question"], q[arm]["text"])
            else:
                uid, arm = folder.name.rsplit("-", 1)
                prompt = prepare.prompt(rows[uid], arm)
            hashes = {str(p.relative_to(folder)): study.filehash(p) for p in folder.rglob("*") if p.is_file()}
            tag = study.qc.digest(json.dumps(hashes, sort_keys=True).encode())[:16]
            dest = public / "transport-archive" / rel / tag
            dest.parent.mkdir(parents=True, exist_ok=True)
            if root == public:
                assert not dest.exists()
                folder.rename(dest)
            else:
                if not dest.exists():
                    shutil.copytree(folder, dest)
                assert all(study.filehash(dest / key) == value for key, value in hashes.items())
                backup = root / "transport-archive" / rel / tag
                backup.parent.mkdir(parents=True, exist_ok=True)
                assert not backup.exists()
                folder.rename(backup)
            study.write_once(
                dest / "archive.json",
                dict(
                    case=str(rel),
                    sourceFiles=hashes,
                    **episode,
                    promptSHA256=study.qc.digest(prompt.encode()),
                    reason="Provider 429, no completed turn or usage.",
                ),
            )
            archived.append(str(rel))
        print("Archived rate-limited cases", len(archived), archived, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("ordinary", "interactive"))
    archive(cli.parse_args().stage)
