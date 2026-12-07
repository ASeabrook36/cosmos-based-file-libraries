"""BGE-base v1.5 passage and query embeddings, using a pinned quantized local checkpoint."""

import base64
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

PREFIX = "Represent this sentence for searching relevant passages: "


def main():
    root = Path(sys.argv[1])
    receipt = json.loads((root / "receipt.json").read_bytes())
    if receipt["revision"] != "4d6cd88e18e51a5e020c2c305726d76ada9c03cf":
        raise ValueError("Unexpected encoder revision")
    for n, h in receipt["sha256"].items():
        with (root / n).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != h:
                raise ValueError("Mismatched model digest")
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 2
    opt.inter_op_num_threads = 1
    sess = ort.InferenceSession(str(root / "onnx/model_quantized.onnx"), opt, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    input_names = {i.name for i in sess.get_inputs()}
    for raw in sys.stdin:
        req = json.loads(raw)
        texts = req["texts"]
        encoded = [x.ids for x in tokenizer.encode_batch([(PREFIX + t if req["query"] else t) for t in texts])]
        out = np.empty((len(encoded), 768), dtype=np.float32)
        order = sorted(range(len(encoded)), key=lambda i: len(encoded[i]))
        for a in range(0, len(order), 12):
            ids = order[a : a + 12]
            width = max(len(encoded[i]) for i in ids)
            vals = np.zeros((len(ids), width), dtype=np.int64)
            mask = np.zeros_like(vals)
            for j, i in enumerate(ids):
                vals[j, : len(encoded[i])] = encoded[i]
                mask[j, : len(encoded[i])] = 1
            feed = {"input_ids": vals, "attention_mask": mask}
            if "token_type_ids" in input_names:
                feed["token_type_ids"] = np.zeros_like(vals)
            hidden = sess.run(None, feed)[0]
            cls = hidden[:, 0, :] if hidden.ndim == 3 else hidden
            out[ids] = cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-12)
        print(base64.b64encode(out.astype("<f4").tobytes()).decode(), flush=True)


if __name__ == "__main__":
    main()
