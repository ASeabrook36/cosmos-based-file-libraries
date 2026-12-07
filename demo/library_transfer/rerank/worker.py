"""Pairwise query/passage scoring with a fingerprinted, local MS MARCO cross-encoder."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c440f23af6f7d6e94d2946bac0bee0a"
ASSETS = {
    "reranker-arm64.onnx": "3573b6b9593cb2f75987a31815d409ca3dd8808629118fd20451bb1a5d90cec7",
    "reranker-tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


def serve(folder):
    for name, expected in ASSETS.items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError(name)
    ort.disable_telemetry_events()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    model = ort.InferenceSession(str(folder / "reranker-arm64.onnx"), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(folder / "reranker-tokenizer.json"))
    tokenizer.enable_truncation(max_length=384)
    tokenizer.no_padding()
    for line in sys.stdin:
        question, texts = json.loads(line)
        encodings = tokenizer.encode_batch([(question, text) for text in texts])
        scores = np.zeros(len(texts))
        by_length = sorted(range(len(texts)), key=lambda i: len(encodings[i].ids))
        for n in range(0, len(by_length), 12):
            indexes = by_length[n : n + 12]
            ids = np.zeros((len(indexes), max(len(encodings[i].ids) for i in indexes)), dtype=np.int64)
            mask = np.zeros_like(ids)
            types = np.zeros_like(ids)
            for j, i in enumerate(indexes):
                encoded = encodings[i]
                k = len(encoded.ids)
                ids[j, :k] = encoded.ids
                types[j, :k] = encoded.type_ids
                mask[j, :k] = 1
            values = model.run(["logits"], {"input_ids": ids, "attention_mask": mask, "token_type_ids": types})[0]
            scores[indexes] = values[:, 0]
        print(json.dumps(scores.tolist()), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
