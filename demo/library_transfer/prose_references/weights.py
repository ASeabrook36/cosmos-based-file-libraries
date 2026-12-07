"""Fetch only the four public inference files from the pinned release and verify each before installation."""

import hashlib
import shutil
import urllib.request

from . import prepare

REVISION = "0f443a373774a4df03c4ddee9dfb87212e3fcd7a"
FILES = {
    "affinity_config.json": "a0de89a5ecb19b365450ed3716d6829ae03b3f7c0f58fed0a9e151ca7b360037",
    "model.safetensors": "9261ddd4ba31b2d19f889e71b16dd0e087f23f6a96271c74dfe3779483a85554",
    "tokenizer.json": "343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1",
    "tokenizer_config.json": "9cd988573a9588a6085cd353eeefa09b803dba75b03f58d0c1d302aad3078193",
}


def main():
    root = prepare.DATA / "coreference-weights"
    root.mkdir(exist_ok=True, parents=True)
    for name, expected in FILES.items():
        path = root / name
        if not path.is_file():
            url = f"https://huggingface.co/mhaugestad/cross-boundary-coref/resolve/{REVISION}/{name}"
            tmp = path.with_suffix(".download")
            with urllib.request.urlopen(url, timeout=90) as response, tmp.open("wb") as target:
                shutil.copyfileobj(response, target)
            with tmp.open("rb") as data:
                assert hashlib.file_digest(data, "sha256").hexdigest() == expected
            tmp.replace(path)
        with path.open("rb") as data:
            assert hashlib.file_digest(data, "sha256").hexdigest() == expected


if __name__ == "__main__":
    main()
