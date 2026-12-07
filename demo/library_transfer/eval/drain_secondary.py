"""Stop queueing secondary study jobs while allowing each currently running question group to finish."""

import os
import signal
import subprocess

from . import study

TARGETS = {
    "menu-primary": (
        "demo.library_transfer.evidence_menu.finish primary --workers 1",
        "demo.library_transfer.evidence_menu.selector primary run --wave rest --workers 1",
    ),
    "menu-unscoped": (
        "demo.library_transfer.evidence_menu.finish unscoped --workers 2",
        "demo.library_transfer.evidence_menu.trial unscoped answer --workers 2",
    ),
    "append-external-c-scoped": (
        "demo.library_transfer.eval.append_finish external-c-scoped",
        "demo.library_transfer.eval.append_study answer --stage append-external-c-scoped",
    ),
}


def main():
    ps = subprocess.run(["ps", "-ax", "-o", "pid=,ppid=,command="], text=True, capture_output=True, check=True)
    processes = {}
    for line in ps.stdout.splitlines():
        fields = line.split(None, 2)
        if len(fields) == 3 and " -m demo.library_transfer." in fields[2]:
            processes[int(fields[0])] = (int(fields[1]), fields[2].split(" -m ", 1)[1])
    for name, (parent, stage) in TARGETS.items():
        matches = [
            pid
            for pid, (parent_pid, cmd) in processes.items()
            if (cmd == stage or cmd.startswith(stage + " --workers "))
            and parent_pid in processes
            and (processes[parent_pid][1] == parent or processes[parent_pid][1].startswith(parent + " --workers "))
        ]
        if len(matches) != 1:
            raise RuntimeError(f"Expected one active study runner for {name}, found {len(matches)}")
        pid = matches[0]
        # Signal only the Python map iterator. Its pending futures cancel in finally; native children and
        # active worker threads complete and save their provider receipts normally.
        os.kill(pid, signal.SIGINT)
        print(
            "Draining",
            name,
            pid,
            "archived",
            len(list((study.root_for(name) / "sessions").rglob("receipt.json"))),
            flush=True,
        )


if __name__ == "__main__":
    main()
