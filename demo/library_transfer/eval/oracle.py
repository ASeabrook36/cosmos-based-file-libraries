"""Build a diagnostic ceiling from independently keyed original excerpts, without model inference."""

import argparse
import hashlib
import itertools
import json
from pathlib import Path

from demo.library_transfer.reader.engine import tokens


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fixture", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--cap", type=int, default=900)
    a = cli.parse_args()
    lines = {
        p.relative_to(a.fixture / "corpus").as_posix(): p.read_text().splitlines()
        for p in (a.fixture / "corpus").rglob("*.md")
    }
    hashes = {n: hashlib.sha256((a.fixture / "corpus" / n).read_bytes()).hexdigest() for n in lines}

    def make(groups):
        refs = {}
        for fact in groups:
            for r in fact:
                for n in range(r["start_line"], r["end_line"] + 1):
                    doc = r["document"]
                    if lines[doc][n - 1].strip():
                        refs[doc, n] = lines[doc][n - 1]
        sources = []
        parts = []
        for (doc, n), text in refs.items():
            citation = f"{doc}:L{n}-L{n}"
            sources.append(
                dict(
                    document=doc,
                    start_line=n,
                    end_line=n,
                    start_char=0,
                    end_char=len(text),
                    text=text,
                    citation=citation,
                    source_sha256=hashes[doc],
                )
            )
            parts.append(f"[{citation}]\n{text}")
        text = "\n\n".join(parts)
        return dict(text=text, sources=sources, tokens=tokens(text))

    results = []
    limited = []
    for q in json.loads((a.fixture / "gold.json").read_bytes()):
        options = [[v for v in [f["evidence"]] + f.get("alternatives", []) if v] for f in q["facts"]]
        if all(options):
            best = min((make(choices) for choices in itertools.product(*options)), key=lambda p: p["tokens"])
        else:
            best = make([])
        if best["tokens"] > a.cap:
            alt = best
            limited.append([q["id"], best["tokens"]])
            best = make([])
            for s in alt["sources"]:
                test = make([best["sources"] + [s]])
                if test["tokens"] <= a.cap:
                    best = test
        if not all(options):
            limited.append([q["id"], "unkeyed"])
        results.append({"id": q["id"], "question": q["question"], "arms": {"oracle": best}})
    a.out.write_text(json.dumps(results, indent=2) + "\n")
    print("Answer-key diagnostic", len(results), "questions; incomplete or over ceiling", limited)


if __name__ == "__main__":
    main()
