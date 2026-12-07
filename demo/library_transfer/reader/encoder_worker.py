"""Local ONNX MiniLM server. Newline-delimited JSON, one batch per request."""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


def serve(model_dir):
    ort.disable_telemetry_events()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    for request in sys.stdin:
        texts = json.loads(request)
        output = np.zeros((len(texts), 384), dtype=np.float64)
        windows = []
        for i, enc in enumerate(tokenizer.encode_batch(texts, add_special_tokens=False)):
            ids = enc.ids
            windows.extend((i, ids[k : k + 254]) for k in range(0, len(ids), 254))
            if not ids:
                windows.append((i, []))
        windows.sort(key=lambda v: len(v[1]))
        for k in range(0, len(windows), 32):
            batch = windows[k : k + 32]
            width = max(len(ids) for _, ids in batch) + 2
            values = np.zeros((len(batch), width), dtype=np.int64)
            mask = np.zeros_like(values)
            for j, (_, ids) in enumerate(batch):
                values[j, : len(ids) + 2] = [101, *ids, 102]
                mask[j, : len(ids) + 2] = 1
            hidden = session.run(
                ["last_hidden_state"],
                {"input_ids": values, "attention_mask": mask, "token_type_ids": np.zeros_like(values)},
            )[0]
            pooled = (hidden * mask[:, :, None]).sum(axis=1, dtype=np.float64) / mask.sum(axis=1, keepdims=True)
            for (i, ids), vector in zip(batch, pooled, strict=True):
                output[i] += vector * max(len(ids), 1)
        output /= np.maximum(np.linalg.norm(output, axis=1, keepdims=True), 1e-12)
        print(base64.b64encode(output.astype("<f4").tobytes()).decode(), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
