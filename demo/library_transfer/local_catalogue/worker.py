"""Generate two search phrasings per input with a pinned public model and deterministic local CPU inference."""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
import torch  # noqa: E402
from transformers import AutoTokenizer, T5ForConditionalGeneration  # noqa: E402


def main():
    model_path, inp, out = map(Path, sys.argv[1:4])
    manifest = json.loads((model_path / "receipt.json").read_bytes())
    if manifest["revision"] != "eb04306040c87ff35caa4c87078dfd94a6b7b64e":
        raise ValueError("Unexpected question generator revision")
    for filename, digest in manifest["sha256"].items():
        with (model_path / filename).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Model file changed: {filename}")
    torch.set_num_threads(2)
    model = T5ForConditionalGeneration.from_pretrained(model_path, local_files_only=True, weights_only=True).eval()
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    data = json.loads(inp.read_bytes())
    # Length batching avoids charging the longest input's padding to every short table row.
    ordered = sorted(data, key=lambda x: (len(x["indexText"]), x["id"]))
    rows = []
    elapsed = time.monotonic()
    with torch.inference_mode():
        for offset in range(0, len(ordered), 12):
            part = ordered[offset : offset + 12]
            if not part:
                continue
            batch = tokenizer(
                [x["indexText"] for x in part], padding=True, truncation=True, max_length=208, return_tensors="pt"
            )
            sequences = model.generate(**batch, max_new_tokens=24, num_beams=2, num_return_sequences=2, do_sample=False)
            outputs = tokenizer.batch_decode(sequences, skip_special_tokens=True)
            for i, item in enumerate(part):
                rows.append({"id": item["id"], "queries": list(dict.fromkeys(outputs[2 * i : 2 * i + 2]))})
            if offset % 120 == 0:
                print(offset + len(part), "/", len(data), round(time.monotonic() - elapsed, 1), "s", flush=True)
    out.write_text(
        json.dumps(
            {"model": manifest, "seconds": time.monotonic() - elapsed, "cpuThreads": 2, "items": rows},
            ensure_ascii=False,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
