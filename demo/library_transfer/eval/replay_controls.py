"""Validate every observed successful and unsuccessful MCP response before reusing a native control."""

import argparse
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import bundle_confirm
import interactive
import interactive_tools
import study


def audit(out):
    design, _ = study.verify_seal(out)
    donor = study.root_for(design["reusedStage"])
    study.verify_seal(donor)
    aa = study.read(donor / "answers.json")
    rows = []
    with patch.object(interactive, "TOOLS", Path(bundle_confirm.__file__)), interactive.broker(design, True) as address:
        with TemporaryDirectory(prefix="replay-controls-") as scratch:
            for a in aa:
                if a["arm"] not in {"flat", "nearby"}:
                    continue
                folder = donor / "sessions" / a["receipt"]
                receipt = study.read(folder / "receipt.json")
                attempt = receipt["attempts"][-1]
                data = gzip.decompress((folder / f"events-{attempt['n']}.jsonl.gz").read_bytes())
                assert study.qc.digest(data) == attempt["eventsSHA256"]
                event = interactive.extract(data)
                proxy = interactive_tools.Proxy(
                    SimpleNamespace(arm=a["arm"], socket=address, ledger=Path(scratch) / (a["thread"] + ".jsonl"))
                )
                calls = []
                for c in event["calls"]:
                    assert c["result"] and not c["error"], (a["thread"], c)
                    expected = c["result"]["content"][0]["text"]
                    try:
                        actual = proxy.call(c["tool"], c["arguments"])
                    except ValueError as exc:
                        assert c["status"] == "failed" and str(exc) == expected, (a["thread"], c, str(exc))
                        ok = False
                    else:
                        assert c["status"] == "completed" and actual == json.loads(expected), (a["thread"], c)
                        ok = True
                    calls.append(
                        dict(
                            tool=c["tool"],
                            args=c["arguments"],
                            successful=ok,
                            visibleResponseSHA256=study.qc.digest(expected.encode()),
                        )
                    )
                rows.append(dict(id=a["id"], arm=a["arm"], tier=a["tier"], thread=a["thread"], calls=calls))
    calls = [c for x in rows for c in x["calls"]]
    result = dict(
        donor=design["reusedStage"],
        episodes=len(rows),
        calls=len(calls),
        rejections=sum(not c["successful"] for c in calls),
        auditorSHA256=study.filehash(Path(__file__)),
        rows=rows,
    )
    study.write_once(out / "complete-control-transcript-replay.json", result)
    print(
        len(rows),
        "episodes",
        len(calls),
        "tool responses",
        result["rejections"],
        "identical tool rejections",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", required=True)
    s = p.parse_args().stage
    with study.context(study.root_for(s), s):
        audit(study.root_for(s))
