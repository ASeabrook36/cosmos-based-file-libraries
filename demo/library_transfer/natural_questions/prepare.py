"""Bind independent question annotations to the original HTML token positions without feeding them to retrieval."""

import hashlib
import re
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

from demo.library_transfer.eval import study

OUT = study.RECORDS / "natural-questions"
DATA = Path("/private/tmp/library-public-bench")
REV = "e8103d566bef4154c2c12b17c6095ec5275840cc"
LIMITS = {"short": 48, "long": 8, "null": 8}
BLOCK = {"P", "TABLE", "UL", "OL", "DL", "TR", "LI", "BLOCKQUOTE", "PRE"}
HEAD = re.compile(r"H[1-6]$")
TAG = re.compile(r"</?([A-Za-z0-9]+)")


def h(v):
    return hashlib.sha256(v.encode()).hexdigest()


def norm(s):
    return " ".join(re.findall(r"[^\W_]+", s.casefold()))


def project(tokens):
    parts = []
    positions = []
    blocks = []
    heads = []
    stack = []
    at = 0
    new_line = False
    heading = ""
    for i, (raw, is_tag) in enumerate(zip(tokens["token"], tokens["is_html"], strict=True)):
        if is_tag:
            m = TAG.match(raw)
            tag = m[1].upper() if m else ""
            closing = raw.startswith("</")
            if tag in BLOCK or HEAD.fullmatch(tag):
                new_line = True
                if not closing:
                    stack.append((tag, i))
                    if HEAD.fullmatch(tag):
                        heading = "#" * int(tag[1]) + " "
                else:
                    j = next((j for j in range(len(stack) - 1, -1, -1) if stack[j][0] == tag), None)
                    if j is not None:
                        _, begin = stack[j]
                        del stack[j:]
                        if tag in BLOCK:
                            blocks.append((begin, i + 1))
                        else:
                            heads.append((begin, i + 1))
                    if HEAD.fullmatch(tag):
                        heading = ""
            positions.append(None)
            continue
        sep = ("\n" if new_line else " ") if parts else ""
        parts.extend([sep, heading, raw])
        at += len(sep) + len(heading)
        positions.append((at, at + len(raw)))
        at += len(raw)
        new_line = False
        heading = ""
    text = "".join(parts)

    def extent(pair):
        start, end = pair
        seq = [p for p in positions[start:end] if p]
        return (seq[0][0], seq[-1][1]) if seq else None

    html_units = sorted({r for pair in blocks if (r := extent(pair))})
    return text, positions, html_units


def candidates(z):
    a = z["annotations"]
    short_pos = sum(
        bool(s["start_token"]) or y >= 0 for s, y in zip(a["short_answers"], a["yes_no_answer"], strict=True)
    )
    long_pos = sum(x["start_token"] >= 0 for x in a["long_answer"])
    if short_pos >= 2 and long_pos >= 2:
        return "short"
    if long_pos >= 2:
        return "long"
    if not short_pos and not long_pos:
        return "null"
    return "other"


def annotations(q, pos):
    a = q["annotations"]
    longs = []
    shorts = []
    targets = []

    def span(start, end):
        v = [p for p in pos[start:end] if p]
        return [v[0][0], v[-1][1]] if v else None

    for long, short, y in zip(a["long_answer"], a["short_answers"], a["yes_no_answer"], strict=True):
        if long["start_token"] >= 0 and (l := span(long["start_token"], long["end_token"])):
            longs.append(l)
        ss = [span(x, b) for x, b in zip(short["start_token"], short["end_token"], strict=True)]
        if ss and all(ss):
            shorts.append(ss)
            targets.append(short["text"])
        if y >= 0:
            targets.append([["no", "yes"][y]])
    return dict(long=longs, short=shorts, targets=targets, yesNo=any(n >= 0 for n in a["yes_no_answer"]))


def earlier_titles():
    dest = OUT / "prior-titles.json"
    if dest.exists():
        return set(study.read(dest))
    titles = set()
    for folder in [study.RECORDS, study.TRIAL / "fixture"]:
        for f in folder.glob("**/corpus/**/*.md"):
            if OUT in f.parents:
                continue
            with f.open(errors="replace") as io:
                first = next((line[2:].strip() for line in io if line.startswith("# ")), "")
            if first:
                titles.add(norm(first))
    study.write_once(dest, sorted(titles))
    return titles


def build():
    excluded = earlier_titles()
    seen_title = set(excluded)
    seen_body = set()
    seen_q = set()
    manifest = study.read(DATA / "nq-official-manifest.json")
    assert manifest["sha"] == REV
    files = {x["rfilename"]: x for x in manifest["siblings"]}
    summary = {}
    for panel, n in [("A", "00000"), ("B", "00001")]:
        root = OUT / panel
        root.mkdir(parents=True, exist_ok=True)
        src = DATA / f"nq-official-{n}.parquet"
        filekey = f"default/validation-{n}-of-00007.parquet"
        assert study.filehash(src) == files[filekey]["lfs"]["sha256"]
        corpus = root / "corpus"
        corpus.mkdir(exist_ok=True)
        source = pq.ParquetFile(src)
        metadata = source.read(columns=["id", "document.title", "question.text", "annotations"]).to_pylist()
        order = sorted(range(len(metadata)), key=lambda i: h("library-nq-20261206/" + metadata[i]["id"]))
        selected = {}
        counts = Counter()
        decs = []
        for i in order:
            z = metadata[i]
            title = norm(z["document"]["title"])
            question = norm(z["question"]["text"])
            cat = candidates(z)
            if title in seen_title or question in seen_q or not title:
                continue
            if cat in LIMITS and counts[cat] < LIMITS[cat]:
                selected[i] = cat
                counts[cat] += 1
                seen_title.add(title)
                seen_q.add(question)
        assert counts == LIMITS, (panel, counts)
        for i in order:
            z = metadata[i]
            title = norm(z["document"]["title"])
            if i in selected or title in seen_title or not title:
                continue
            decs.append(i)
            seen_title.add(title)
            if len(decs) == 64:
                break
        assert len(decs) == 64
        candidates_idx = set(selected) | set(decs)
        docs = {}
        qs = []
        gold = []
        base = 0
        for batch in source.iter_batches(batch_size=12):
            keep = [j for j in range(batch.num_rows) if base + j in candidates_idx]
            for j in keep:
                z = batch.slice(j, 1).to_pylist()[0]
                i = base + j
                doc = z["document"]
                txt, pos, blocks = project(doc["tokens"])
                dig = h(txt)
                assert dig not in seen_body and txt.strip()
                seen_body.add(dig)
                name = "article-" + dig[:18] + ".md"
                (corpus / name).write_text(txt)
                docs[name] = dict(
                    title=doc["title"], url=doc["url"], textSHA256=dig, htmlSHA256=h(doc["html"]), units=blocks
                )
                if i not in selected:
                    continue
                row = dict(
                    id="nq-" + z["id"].replace("-", "n"),
                    question=z["question"]["text"],
                    document=name,
                    category=selected[i],
                )
                qs.append(row)
                gold.append(dict(**row, **annotations(z, pos)))
            base += batch.num_rows
        assert len(qs) == 64 and len(docs) == 128
        public = [{k: v for k, v in q.items() if k not in ("document", "category")} for q in qs]
        study.write_once(root / "questions.json", public)
        study.write_once(root / "gold.json", gold)
        study.write_once(root / "documents.json", docs)
        safe = sorted(qs, key=lambda z: h("library-nq-native/" + z["id"]))
        native = [
            q["id"]
            for c, count in [("short", 24), ("null", 4)]
            for q in [r for r in safe if r["category"] == c][:count]
        ]
        summary[panel] = dict(
            input=files[filekey]["lfs"]["sha256"],
            documents=len(docs),
            questions=dict(counts),
            native=native,
            receipts={s: study.filehash(root / s) for s in ("questions.json", "gold.json", "documents.json")},
        )
        print(panel, len(docs), counts, flush=True)
    study.write_once(
        OUT / "source-lock.json",
        dict(
            panels=summary,
            protocol=study.filehash(Path(__file__).with_name("protocol.md")),
            source=study.filehash(Path(__file__)),
            excludedPriorTitles=len(excluded),
            revision=REV,
        ),
    )


if __name__ == "__main__":
    build()
