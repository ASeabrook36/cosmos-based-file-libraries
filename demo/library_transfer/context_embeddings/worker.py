"""Pool spans before or after independently encoding the same original passages on local CPU."""

import base64
import hashlib
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np

REVISION = "523cadcb9c2e71c7153fc46016e1fe79acb4f58f"
WEIGHTS = "70eff78f8bf60e10edfeab16a87eaf63a7e4f658aea21b456097224427c0caef"
TOKENIZER = "e9f999ac74497843ed9f4303246a8f43d9f100ee8aab8e133667903f447ceb48"


def envelopes(keys, lengths, cap, overlap=192):
    """Each atomic source span is wholly inside at least one encoder input."""
    i = 0
    while i < len(keys):
        j = i
        cost = 0
        while j < len(keys) and cost + lengths[keys[j]] <= cap:
            cost += lengths[keys[j]]
            j += 1
        if j == i:
            raise ValueError("One source atom exceeds the encoder window")
        yield keys[i:j]
        if j == len(keys):
            return
        p = j
        retained = 0
        while p > i + 1 and retained + lengths[keys[p - 1]] <= overlap:
            p -= 1
            retained += lengths[keys[p]]
        i = p


def normalized(rows):
    a = np.array(rows, dtype=np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-15)


def encode(s):
    return base64.b64encode(np.asarray(s, dtype="<f4").tobytes()).decode()


class Pooler:
    def __init__(self, folder):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        for name, h in (("onnx/model_quantized.onnx", WEIGHTS), ("tokenizer.json", TOKENIZER)):
            with (folder / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != h:
                    raise ValueError(name)
        if json.loads((folder / "receipt.json").read_bytes())["revision"] != REVISION:
            raise ValueError("Unexpected model revision")
        ort.disable_telemetry_events()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(folder / "onnx/model_quantized.onnx"), opts, providers=["CPUExecutionProvider"]
        )
        self.tk = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tk.no_padding()
        self.tk.no_truncation()
        self.names = {v.name for v in self.session.get_inputs()}
        self.start, self.end = [self.tk.token_to_id(s) for s in ("[CLS]", "[SEP]")]
        self.calls = 0
        self.processed = 0

    def infer(self, ids):
        tokens = np.asarray([ids], dtype=np.int64)
        feed = {"input_ids": tokens, "attention_mask": np.ones_like(tokens)}
        if "token_type_ids" in self.names:
            feed["token_type_ids"] = np.zeros_like(tokens)
        self.calls += 1
        self.processed += len(ids)
        hidden = self.session.run(None, feed)[0]
        if hidden.shape != (1, len(ids), 512):
            raise ValueError(f"Token states required, got {hidden.shape}")
        return hidden[0]

    def document(self, req):
        units = req["windows"]
        chunks = [
            e.ids or [self.tk.token_to_id("[UNK]")]
            for e in self.tk.encode_batch(req["texts"], add_special_tokens=False)
        ]
        prefix = [self.start] + self.tk.encode(req["title"], add_special_tokens=False).ids[:48]
        sizes = [len(v) for v in chunks]

        def infer(keys):
            return self.infer(prefix + [i for k in keys for i in chunks[k]] + [self.end])

        arrays = {}
        start = time.perf_counter()
        standard = []
        matched = []
        for g in units:
            hid = infer(g)
            standard.append(hid.mean(axis=0))
            matched.append(hid[len(prefix) : -1].mean(axis=0))
        arrays["standard"] = encode(normalized(standard))
        arrays["isolated"] = encode(normalized(matched))
        times = {"isolated": round(time.perf_counter() - start, 4)}
        envelopes_by_key = {}
        for mode in ("document", "section"):
            start = time.perf_counter()
            selected = {}
            best = {}
            keys = list(range(len(chunks)))
            groups = (
                [keys]
                if mode == "document"
                else [list(g) for _, g in itertools.groupby(keys, key=lambda k: req["sections"][k])]
            )
            for group in groups:
                for block in envelopes(group, sizes, 1024 - len(prefix) - 1):
                    sig = tuple(block)
                    if sig not in envelopes_by_key:
                        hid = infer(block)
                        offset = len(prefix)
                        total = len(hid) - len(prefix) - 1
                        rows = []
                        for k in block:
                            n = sizes[k]
                            relative = offset - len(prefix)
                            rows.append((k, min(relative, total - relative - n), hid[offset : offset + n].sum(axis=0)))
                            offset += n
                        envelopes_by_key[sig] = rows
                    for k, margin, v in envelopes_by_key[sig]:
                        if margin > best.get(k, -1):
                            selected[k] = v
                            best[k] = margin
            assert len(selected) == len(chunks)
            means = [
                sum((selected[k] for k in u), np.zeros(512, dtype=np.float32)) / sum(sizes[k] for k in u) for u in units
            ]
            arrays[mode] = encode(normalized(means))
            times[mode] = round(time.perf_counter() - start, 4)
        return dict(vectors=arrays, seconds=times, shape=[len(units), 512])

    def __call__(self, req):
        calls = self.calls
        used = self.processed
        if "query" in req:
            v = self.tk.encode(req["query"], add_special_tokens=True).ids[:1024]
            result = {"query": encode(normalized([self.infer(v).mean(axis=0)]))}
        else:
            result = self.document(req)
        return {**result, "encoderCalls": self.calls - calls, "encoderTokens": self.processed - used}


if __name__ == "__main__":
    model = Pooler(Path(sys.argv[1]))
    for line in sys.stdin:
        print(json.dumps(model(json.loads(line))), flush=True)
