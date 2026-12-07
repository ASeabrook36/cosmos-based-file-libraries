"""Own the frozen two-lane native confirmation and retire only its verified idle predecessor."""

import argparse
import fcntl
import os
import signal
import subprocess
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import native, prepare, results

OLD = "/private/tmp/library-public-bench/versionqa_answer_finish.py"


def process(pid):
    proc = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True)
    return proc.stdout.strip()


def retire_idle(pid):
    command = process(pid)
    if not command:
        return dict(pid=pid, disposition="already exited")
    if not command.endswith(" " + OLD):
        raise RuntimeError("Refusing to change a process other than the expected idle watcher")
    os.kill(pid, signal.SIGSTOP)
    try:
        children = subprocess.run(["pgrep","-P",str(pid)], capture_output=True, text=True)
        if children.returncode != 1 or children.stdout.strip():
            raise RuntimeError("The original watcher has an active child and retains ownership")
        os.kill(pid, signal.SIGTERM)
    finally:
        os.kill(pid, signal.SIGCONT)
    return dict(pid=pid, command=command, disposition="replaced idle waiting parent", activeChildren=0)


def main(pid):
    record = prepare.OUT/"native-runner"
    record.mkdir(exist_ok=True)
    with (record/"writer.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX|fcntl.LOCK_NB)
        for domain in ("Software","Legal"):
            study.verify_seal(native.stage(domain))
        assert study.native.live.USAGE_CEILING == 90
        if not (record/"takeover.json").exists():
            if pid is None:
                raise ValueError("Initial takeover must identify the old watcher PID")
            status=retire_idle(pid)
            study.write_once(record/"takeover.json", dict(
                previous=status,runOrder=["Software","Legal"],workers=2,usageCeiling=90,
                runImplementation=study.filehash(Path(native.__file__)),
                sourceFreeze={d:study.filehash(native.stage(d)/"freeze.json") for d in ["Software","Legal"]},
            ))
        for domain in ("Software","Legal"):
            print("Running frozen",domain,flush=True)
            native.run(domain,2)
        results.run()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-pid",type=int)
    main(parser.parse_args().previous_pid)
