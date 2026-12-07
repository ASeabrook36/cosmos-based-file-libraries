"""Archive only drained, three-attempt 429-only native episodes, with a complete hash receipt."""
import fcntl
import json
from pathlib import Path
from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication.transport import exhausted_rate_limit
from . import prepare


def run():
    out=prepare.OUT;local=Path("/private/tmp")/f"fli-library-transfer-{out.name}-20261206"
    with (out/"worker.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for end in sorted((local/"sessions").rglob("receipt.json")):
            folder=end.parent;key=folder.relative_to(local/"sessions")
            if (out/"sessions"/key/"receipt.json").exists():continue
            failed=exhausted_rate_limit(folder)
            if not failed:continue
            prompt=(folder/"input.txt").read_bytes()
            hashes={str(f.relative_to(folder)):study.filehash(f) for f in folder.rglob("*") if f.is_file()}
            tag=prepare.order("429",json.dumps(hashes,sort_keys=True))[:16]
            dest=local/"transport-archive"/key/tag;dest.parent.mkdir(parents=True,exist_ok=True)
            assert not dest.exists()
            folder.rename(dest)
            assert hashes=={str(f.relative_to(dest)):study.filehash(f) for f in dest.rglob("*") if f.is_file()}
            study.write_once(out/"transport-archive"/key/tag/"archive.json",dict(case=str(key),files=hashes,**failed,
                             privateLocation=str(dest),promptSHA256=study.qc.digest(prompt)))
            print("Archived confirmed three-attempt 429-only episode",str(key),flush=True)


if __name__=="__main__":run()
