"""Form two disjoint, library-wide search tasks from the published HotpotQA validation split."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

URL = "https://huggingface.co/datasets/hotpotqa/hotpot_qa/resolve/main/distractor/validation-00000-of-00001.parquet"
OMIT = re.compile(
    r"\b(?:weapon|bomb|terrorist|assassination|shooting|bioweapon|malware|phishing|exploit|massacre|armed attack)s?\b",
    re.I,
)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def save(file, content):
    if file.exists() and file.read_bytes() != content:
        raise ValueError(file)
    file.write_bytes(content)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--download", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    a = cli.parse_args()
    rows = pq.read_table(a.download).to_pylist()
    ordered = sorted(rows, key=lambda r: digest(("library-unscoped-hotpot-v1/" + r["id"]).encode()))
    used = set()
    keys = set()
    for stage in ("A", "B"):
        corpus = a.out / stage / "corpus"
        corpus.mkdir(exist_ok=True, parents=True)
        gold = []
        counts = defaultdict(int)
        manifest = {}
        for r in ordered:
            kind = r["type"]
            ct = r["context"]
            titles = ct["title"]
            key = r["question"].strip().casefold()
            if (
                counts[kind] >= 24
                or not ct["sentences"]
                or key in keys
                or set(titles) & used
                or len(set(titles)) != 10
                or OMIT.search(r["question"])
            ):
                continue
            docs = dict(zip(titles, ct["sentences"], strict=True))
            refs = []
            for title, idx in zip(r["supporting_facts"]["title"], r["supporting_facts"]["sent_id"], strict=True):
                if title not in docs or not 0 <= idx < len(docs[title]):
                    break
                refs.append((title, idx))
            else:
                if len({t for t, _ in refs}) < 2:
                    continue

                def fn(t):
                    return "article-" + digest(t.encode())[:14] + ".md"

                for title, ss in docs.items():
                    file = fn(title)
                    lines = ["# " + title] + [" ".join(s.split()) for s in ss]
                    raw = ("\n".join(lines) + "\n").encode()
                    save(corpus / file, raw)
                    manifest[file] = {"title": title, "sha256": digest(raw)}
                e = [
                    {
                        "document": fn(t),
                        "start_line": sid + 2,
                        "end_line": sid + 2,
                        "quote": " ".join(docs[t][sid].split()),
                    }
                    for t, sid in refs
                ]
                gold.append(
                    {
                        "id": "H" + r["id"],
                        "genre": kind,
                        "kind": kind,
                        "question": r["question"],
                        "answer": r["answer"],
                        "facts": [
                            {
                                "text": r["answer"] + "; cite evidence for the requested relationship or comparison.",
                                "evidence": e,
                            }
                        ],
                        "publisherId": r["id"],
                    }
                )
                used.update(titles)
                keys.add(key)
                counts[kind] += 1
            if len(gold) == 48:
                break
        assert len(gold) == 48 and len(manifest) == 480 and set(counts) == {"bridge", "comparison"}
        for filename, obj in [
            ("gold.json", gold),
            (
                "provenance.json",
                {"url": URL, "inputSHA256": digest(a.download.read_bytes()), "files": manifest, "sampleCounts": counts},
            ),
        ]:
            save(corpus.parent / filename, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode())
        print(
            stage,
            len(gold),
            "human-authored questions",
            len(manifest),
            "documents",
            sum(len(p.read_text().split()) for p in corpus.glob("*.md")),
            "words",
        )


if __name__ == "__main__":
    main()
