"""Create revision-bound, inferred mention edges offline, using only the source document."""

import argparse
import hashlib
import json
import os
import re
from bisect import bisect_right
from pathlib import Path
from time import perf_counter

import torch
from safetensors.torch import load_file
from tokenizers import Tokenizer
from transformers import DistilBertConfig, DistilBertModel

ARTIFACT = Path(__file__).resolve().parents[3] / "records/library-transfer-20261206/prose-references"
WEIGHTS = Path("/private/tmp/library-public-bench/coreference-weights")
WEIGHT_SHA = "9261ddd4ba31b2d19f889e71b16dd0e087f23f6a96271c74dfe3779483a85554"
TOKENIZER_SHA = "343989712a36cd8b253efeaf8baf6a08b9d2583f78e395e83832e8ee9f8d8ee1"
PRONOUN = re.compile(r"\b(he|she|her|his|him|they|their|them|it|its)\b", re.I)
NAME = re.compile(r"\b[A-Z][\w’'-]*(?:[ \t]+(?:de |von |van |of )?[A-Z][\w’'-]*)*")
STOP = set(
    (
        "a an as at by in if on but for since from before the this that these those there then when after while "
        "meanwhile however he she his her him it its they their them"
    ).split()
)
BOUNDARY = re.compile(r'(?<=[.!?])(?:["”’)]*)\s+(?=[A-Z“("])|\n\s*\n')


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(value, separators=(",", ":")))
    tmp.replace(path)


def sentences(text):
    start = 0
    for m in BOUNDARY.finditer(text):
        if "\n" not in m[0] and re.search(
            r"\b(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|[A-Z])\.$", text[max(0, m.start() - 10) : m.start()]
        ):
            continue
        stop = m.end()
        while stop > start and text[stop - 1].isspace():
            stop -= 1
        if stop > start:
            yield start, stop
        start = m.end()
    if start < len(text):
        yield start, len(text)


class Resolver:
    def __init__(self):
        os.environ["HF_HUB_OFFLINE"] = "1"
        assert sha(WEIGHTS / "model.safetensors") == WEIGHT_SHA and sha(WEIGHTS / "tokenizer.json") == TOKENIZER_SHA
        self.tokenizer = Tokenizer.from_file(str(WEIGHTS / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        weights = load_file(str(WEIGHTS / "model.safetensors"))
        self.affinity = weights.pop("affinity.weight")[0]
        assert all(k.startswith("encoder.") for k in weights)
        cfg = DistilBertConfig(vocab_size=28996, n_layers=6, n_heads=12, dim=768, hidden_dim=3072)
        self.encoder = DistilBertModel(cfg).eval()
        self.encoder.load_state_dict({k.removeprefix("encoder."): v for k, v in weights.items()}, strict=True)

    @torch.inference_mode()
    def predict(self, context, sentence):
        enc = self.tokenizer.encode(context, sentence)
        c = [i for i, v in enumerate(enc.sequence_ids) if v == 0]
        s = [i for i, v in enumerate(enc.sequence_ids) if v == 1]
        if not c or not s:
            return []
        h = self.encoder(torch.tensor([enc.ids]), attention_mask=torch.tensor([enc.attention_mask])).last_hidden_state[
            0
        ]
        scores = ((h[c] @ self.affinity) @ h[s].T).sigmoid().numpy()
        names = []
        for m in NAME.finditer(context):
            lo = m.start()
            words = list(re.finditer(r"\S+", m[0]))
            while words and words[0][0].casefold() in STOP:
                words.pop(0)
            if not words:
                continue
            lo += words[0].start()
            indices = [j for j, i in enumerate(c) if enc.offsets[i][0] < m.end() and enc.offsets[i][1] > lo]
            if indices:
                names.append((lo, m.end(), indices))
        edges = []
        for pron in PRONOUN.finditer(sentence):
            cols = [j for j, i in enumerate(s) if enc.offsets[i][0] < pron.end() and enc.offsets[i][1] > pron.start()]
            if not cols:
                continue
            choices = {}
            for lo, hi, idx in names:
                prob = float(scores[idx][:, cols].max())
                form = context[lo:hi].casefold()
                choices[form] = max(choices.get(form, (-1, 0, 0)), (prob, lo, hi))
            ranked = sorted(choices.values(), reverse=True)
            if ranked and ranked[0][0] >= 0.95 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.10):
                prob, lo, hi = ranked[0]
                edges.append((pron.start(), pron.end(), lo, hi, round(prob, 5)))
        return edges

    def project(self, text):
        ss = list(sentences(text))
        starts = [a for a, _ in ss]
        result = []
        passes = 0
        for n, (a, b) in enumerate(ss):
            if n == 0 or not PRONOUN.search(text[a:b]):
                continue
            off = ss[max(0, n - 4)][0]
            words = list(re.finditer(r"\S+", text[off:a]))
            if len(words) > 160:
                off += words[-160].start()
            if not NAME.search(text[off:a]):
                continue
            passes += 1
            for x, y, lo, hi, prob in self.predict(text[off:a], text[a:b]):
                prev = bisect_right(starts, off + lo) - 1
                assert 0 <= prev < n and off + hi <= ss[prev][1]
                result.append(
                    dict(mention=[a + x, a + y], name=[off + lo, off + hi], source=n, target=prev, score=prob)
                )
        return dict(sentences=ss, edges=result, passes=passes)


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=["A", "B", "smoke"])
    args = p.parse_args()
    torch.set_num_threads(2)
    start = perf_counter()
    model = Resolver()
    load_seconds = perf_counter() - start
    sample = "Marie Curie discovered radium. She later won a Nobel Prize."
    proof = model.project(sample)["edges"]
    assert any(sample[slice(*e["mention"])] == "She" and sample[slice(*e["name"])] == "Marie Curie" for e in proof)
    if args.panel == "smoke":
        print(proof, flush=True)
        return
    base = ARTIFACT / args.panel
    docs = json.loads((base / "documents.json").read_bytes())
    assert json.loads((base / "selection.json").read_bytes())["inputs"]["documents.json"] == sha(
        base / "documents.json"
    )
    impl = sha(Path(__file__))
    times = 0
    edges = 0
    for i, (d, z) in enumerate(docs.items(), 1):
        dest = base / "inferred" / (d + ".json")
        if dest.exists():
            row = json.loads(dest.read_bytes())
            assert row["source"] == z["sha256"] and row["implementation"] == impl
        else:
            t = perf_counter()
            row = dict(
                **model.project(z["text"]),
                source=z["sha256"],
                implementation=impl,
                weights=WEIGHT_SHA,
                seconds=perf_counter() - t,
            )
            save(dest, row)
        times += row["seconds"]
        edges += len(row["edges"])
        if i % 8 == 0:
            print(args.panel, i, "files", edges, "links", round(times, 1), "seconds", flush=True)
    save(
        base / "ingestion.json",
        dict(
            files=len(docs),
            links=edges,
            seconds=times,
            loadSeconds=load_seconds,
            implementation=impl,
            weights=WEIGHT_SHA,
        ),
    )


if __name__ == "__main__":
    run()
