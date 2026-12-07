"""Keep the complete original traces and cost of protocol-excluded native attempts."""

import gzip
import json
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.eval import study


def costs():
    excluded = defaultdict(list)
    base = p.OUT / "protocol-exclusions"
    for manifest in sorted(base.rglob("*.json")):
        receipt = study.read(manifest)
        archived = Path(receipt["retainedPath"])
        dest = p.OUT / "excluded-originals" / manifest.relative_to(base).with_suffix(".json.gz")
        if not dest.exists():
            assert archived.is_dir(), ("Missing protocol exception originals", str(archived))
            events = sorted(archived.glob("events-*.jsonl"))
            assert [study.filehash(f) for f in events] == receipt["eventHashes"]
            assert study.filehash(archived / "input.txt") == receipt["inputSHA256"]
            archive = dict(
                files={f.name: f.read_text() for f in sorted(archived.iterdir()) if f.is_file()},
                seconds=sum(f.stat().st_mtime - f.stat().st_birthtime for f in events),
                firstCreatedNS=round(min(f.stat().st_birthtime for f in events) * 1_000_000_000),
                timing="Event log creation through its final write on the original host. Estimated wall time.",
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(gzip.compress(json.dumps(archive, ensure_ascii=False).encode(), mtime=0))
        archive = json.loads(gzip.decompress(dest.read_bytes()))
        files = archive["files"]
        assert study.qc.digest(files["input.txt"].encode()) == receipt["inputSHA256"]
        assert [study.qc.digest(files[key].encode()) for key in sorted(files) if key.startswith("events-")] == receipt[
            "eventHashes"
        ]
        label = manifest.parent.relative_to(base).as_posix()
        excluded[label].append(
            dict(
                archive=dest.relative_to(p.OUT).as_posix(),
                sha256=study.filehash(dest),
                tools=receipt["tools"],
                usage=receipt["usage"],
                seconds=archive["seconds"],
                firstCreatedNS=archive["firstCreatedNS"],
            )
        )
    return dict(excluded)
