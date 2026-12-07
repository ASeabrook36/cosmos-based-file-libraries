import gzip
import json

import pytest

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication.transport import exhausted_rate_limit


def episode(folder, final_event, compressed=False):
    for n in range(1, 4):
        events = [
            {"type": "thread.started", "thread_id": str(n)},
            {"type": "error", "message": "429 Too Many Requests"},
        ]
        if n == 3 and final_event:
            events.append(final_event)
        data = b"".join(json.dumps(e).encode() + b"\n" for e in events)
        path = folder / f"events-{n}.jsonl"
        if compressed:
            path.with_suffix(".jsonl.gz").write_bytes(gzip.compress(data))
        else:
            path.write_bytes(data)
        (folder / f"attempt-{n}.json").write_text(
            json.dumps({"n": n, "exitCode": 124, "elapsedMs": 100, "eventsSHA256": study.qc.digest(data)})
        )


@pytest.mark.parametrize("compressed", [False, True])
def test_three_throttles_are_eligible_only_with_matching_event_hashes(tmp_path, compressed):
    episode(tmp_path, None, compressed)
    assert exhausted_rate_limit(tmp_path) == {"eventThreads": ["1", "2", "3"], "elapsedMs": 300, "attempts": 3}
    meta = tmp_path / "attempt-2.json"
    info = json.loads(meta.read_text())
    info["eventsSHA256"] = "altered"
    meta.write_text(json.dumps(info))
    with pytest.raises(AssertionError):
        exhausted_rate_limit(tmp_path)


@pytest.mark.parametrize(
    "event",
    [
        {"type": "turn.completed"},
        {"type": "error", "usage": {}},
        {"type": "turn.failed", "error": "usage limit reached"},
    ],
)
def test_completion_usage_or_account_limit_cannot_be_retried(tmp_path, event):
    episode(tmp_path, event)
    assert exhausted_rate_limit(tmp_path) is None
