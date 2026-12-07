"""Find short candidate answer spans in already retrieved windows using local ONNX inference."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


def main():
    model = Path(sys.argv[1])
    receipt = json.loads((model / "receipt.json").read_bytes())
    if receipt["revision"] != "7c9f69b7e6228375169a4553bcfa6639152e3a69":
        raise ValueError("Unexpected model revision")
    for name, h in receipt["sha256"].items():
        with (model / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != h:
                raise ValueError("Invalid model contents")
    config = ort.SessionOptions()
    config.intra_op_num_threads = 2
    config.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model / "onnx/model_quantized.onnx"), config, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(model / "tokenizer.json"))
    for line in sys.stdin:
        job = json.loads(line)
        tok.no_truncation()
        qids = tok.encode(job["q"], add_special_tokens=False).ids
        q = tok.decode(qids[:112], skip_special_tokens=True) if len(qids) > 112 else job["q"]
        tok.enable_truncation(max_length=384, strategy="only_second", stride=64)
        items = []
        for j, body in enumerate(job["windows"]):
            full = tok.encode(q, body)
            items.extend((j, enc) for enc in [full, *full.overflowing])
        found = []
        for start in range(0, len(items), 6):
            batch = items[start : start + 6]
            width = max(len(enc.ids) for _, enc in batch)
            inp = np.ones((len(batch), width), dtype=np.int64)
            mask = np.zeros_like(inp)
            for i, (_, enc) in enumerate(batch):
                inp[i, : len(enc.ids)] = enc.ids
                mask[i, : len(enc.ids)] = 1
            s, e = session.run(["start_logits", "end_logits"], {"input_ids": inp, "attention_mask": mask})
            for i, (win, enc) in enumerate(batch):
                allowed = np.array(
                    [k for k, v in enumerate(enc.sequence_ids) if v == 1 and enc.offsets[k][1] > enc.offsets[k][0]]
                )
                if not len(allowed):
                    continue
                starts = allowed[np.argsort(-s[i, allowed])[:12]]
                ends = allowed[np.argsort(-e[i, allowed])[:12]]
                hits = sorted(
                    (
                        (float(s[i, a] + e[i, b] - s[i, 0] - e[i, 0]), enc.offsets[a][0], enc.offsets[b][1])
                        for a in starts
                        for b in ends
                        if a <= b < a + 35
                    ),
                    reverse=True,
                )
                chosen = []
                for score, lo, hi in hits:
                    if all(min(hi, d) <= max(lo, c) for c, d in chosen):
                        found.append([win, lo, hi, score])
                        chosen.append((lo, hi))
                    if len(chosen) == 2:
                        break
        print(json.dumps(found), flush=True)


if __name__ == "__main__":
    main()
