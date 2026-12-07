"""Fetch immutable public artifacts for two offline readers, verifying each byte count and checksum."""

import hashlib
import subprocess
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path("/private/tmp/library-public-bench/offline-readers")
RUNTIME = "llama-b13043-bin-macos-arm64.tar.gz"
BASE = "https://huggingface.co/Qwen/"
SMALL = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
LARGE = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
LAST = "qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf"
SMALL_URL = BASE + "Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/"
LARGE_URL = BASE + "Qwen2.5-7B-Instruct-GGUF/resolve/bb5d59e06d9551d752d08b292a50eb208b07ab1f/"
ARTIFACTS = {
    RUNTIME: (
        "https://github.com/ggml-org/llama.cpp/releases/download/b13043/" + RUNTIME,
        17196954,
        "59f83eb1d6ca44da1df84a7d7cd4f36f7cb42a3769ac3bdc5dc737be133303d8",
    ),
    SMALL: (SMALL_URL + SMALL, 1117320736, "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
    LARGE: (LARGE_URL + LARGE, 3993201344, "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db"),
    LAST: (LARGE_URL + LAST, 689872288, "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a"),
}


def fetch(item):
    filename, (url, size, expected) = item
    dest = ROOT / filename
    path = dest if dest.exists() else dest.with_suffix(dest.suffix + ".part")
    if not dest.exists():
        subprocess.run(["curl", "-fLsS", "--retry", "3", "--continue-at", "-", "--output", str(path), url], check=True)
    with path.open("rb") as f:
        if path.stat().st_size != size or hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum or length mismatch: {filename}")
    if path != dest:
        path.replace(dest)
    if filename == RUNTIME:
        with tarfile.open(dest) as archive:
            archive.extractall(ROOT / "runtime", filter="data")
    print("Verified", filename, size, flush=True)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(fetch, ARTIFACTS.items()))
