"""Generate or verify the benchmark lock using only the preserved local inputs."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main(verify):
    paths = [*ROOT.glob("*.py"), *ROOT.glob("*.md"), *(ROOT / "originals").glob("*"), *(ROOT / "corpus").glob("*.md")]
    paths.extend(ROOT / name for name in ["gold.json", "provenance.json", "source-map.json"])
    files = {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in sorted(paths)}
    checksum = digest(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    manifest = dict(algorithm="SHA-256", sha256=checksum, files=files)
    encoded = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    lock = ROOT / "lock.json"
    if verify:
        if not lock.exists() or lock.read_bytes() != encoded:
            raise SystemExit("Fixture differs from frozen lock.")
    else:
        if lock.exists() and lock.read_bytes() != encoded:
            raise SystemExit("Refusing to overwrite a different frozen fixture lock.")
        lock.write_bytes(encoded)
    print(checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    main(parser.parse_args().verify)
