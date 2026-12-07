"""Build disjoint, prospective public pools without exposing reserved panels or retrieval outputs."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.public_panel import prepare as old

HERE = Path(__file__).resolve().parent
DEST = HERE.parents[2] / "records/library-transfer-20261206/unscoped"
FAMILIES = ("dmv", "encyclopedia", "finance", "fiction", "research", "studentaid")
PANELS = ("U1", "U2")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def order(domain, ident, axis="source"):
    return sha(f"library-explicitly-unscoped-20261206-v1/{axis}/{domain}/{ident}".encode())


def read(path):
    return json.loads(path.read_text())


def save(path, obj):
    buf = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode()
    if path.exists() and path.read_bytes() != buf:
        raise ValueError("Sealed output changed: " + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf)


def norm(s):
    return " ".join(s.split()).casefold()


def prepare(downloads):
    pools = defaultdict(list)
    for f in (old.papers, old.finance, old.fiction, old.encyclopedias, old.gov):
        for genre, doc, title, lines, questions in f(downloads):
            if not 75 <= len(" ".join(lines).split()) <= 22000:
                continue
            choices = {}
            for q in sorted(questions, key=lambda q: order(genre, q[0], "question")):
                choices.setdefault(norm(q[1]), q)
            text = "\n".join(lines) + "\n"
            pools[genre].append(
                dict(
                    id=str(doc),
                    title=old.norm(title),
                    genre=genre,
                    text=text,
                    contentHash=sha(norm(" ".join(lines[1:])).encode()),
                    questions=list(choices.values()),
                )
            )
    reserve_hash = set()
    excluded_titles = set()
    for genre, group in pools.items():
        eligible = sorted((d for d in group if len(d["questions"]) >= 2), key=lambda d: old.order(genre, d["id"]))
        for d in eligible[:12]:
            reserve_hash.add(d["contentHash"])
            excluded_titles.add(norm(d["title"]))
    assignments = {panel: [] for panel in PANELS}
    seen_bodies = set(reserve_hash)
    seen_titles = set(excluded_titles)
    for genre in FAMILIES:
        unique = []
        for d in sorted(pools[genre], key=lambda d: order(genre, d["id"])):
            if d["contentHash"] in seen_bodies or norm(d["title"]) in seen_titles:
                continue
            seen_bodies.add(d["contentHash"])
            seen_titles.add(norm(d["title"]))
            unique.append(d)
        eligible = [d for d in unique if d["questions"]][:16]
        target_ids = {d["id"] for d in eligible}
        extra = sorted(
            (d for d in unique if d["id"] not in target_ids), key=lambda d: order(genre, d["id"], "distractor")
        )[:8]
        for i, panel in enumerate(PANELS):
            assignments[panel].extend((d, "target") for d in eligible[i::2])
            assignments[panel].extend((d, "distractor") for d in extra[i::2])
    inputs = {f: dict(sha256=sha((downloads / f).read_bytes()), url=u) for f, u in old.FILES.items()}
    idsets = []
    for p, docs in assignments.items():
        base = DEST / p
        corpus = base / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        manifest = {}
        questions = []
        ident = set()
        for d, role in sorted(docs, key=lambda pair: order(p, pair[0]["id"], "catalog")):
            genre = d["genre"]
            doc = d["id"]
            name = genre + "-" + order(genre, doc)[:12] + ".md"
            ident.add((genre, doc))
            buf = d["text"].encode()
            output = corpus / name
            if output.exists() and output.read_bytes() != buf:
                raise ValueError(name)
            output.write_bytes(buf)
            manifest[name] = dict(
                upstreamId=doc,
                title=d["title"],
                sha256=sha(buf),
                bodyHash=d["contentHash"],
                genre=genre,
                samplingRole=role,
                words=len(d["text"].split()),
            )
            if role == "target":
                for uid, question, answer, kind, lines in d["questions"][:2]:
                    spans = [dict(document=name, start_line=n, end_line=n) for n in lines]
                    questions.append(
                        dict(
                            id=genre + "-" + order(genre, uid, "question")[:14],
                            question=question,
                            genre=genre,
                            kind=kind,
                            answer=answer,
                            facts=[dict(text=answer, evidence=spans)],
                            upstreamQuestion=uid,
                            coordinateCoverageAvailable=bool(spans),
                            sourceDocument=name,
                        )
                    )
        save(
            base / "provenance.json",
            dict(
                inputs=inputs,
                files=manifest,
                protocolSHA256=sha((HERE / "protocol.md").read_bytes()),
                importerSHA256=sha(Path(old.__file__).read_bytes()),
                generatorSHA256=sha(Path(__file__).read_bytes()),
            ),
        )
        save(base / "candidates.json", questions)
        idsets.append(ident)
        print(p, len(manifest), "sources", len(questions), "prospective questions")
    assert idsets[0].isdisjoint(idsets[1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--downloads", type=Path, required=True)
    prepare(p.parse_args().downloads)
