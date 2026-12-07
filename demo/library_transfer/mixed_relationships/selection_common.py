"""Shared identity, revision, and prior-contamination checks for independent mixed-library selection."""

import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[3]
DATA = Path("/private/tmp/library-public-bench")
R = ROOT / "records/library-transfer-20261206"
OUT = R / "mixed-relationships"
CODE = Path(__file__).parent
SEED = "guarded-mixed-library/20261206/v1/"


def read(p):
    return json.loads(p.read_bytes())


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def order(kind, value):
    return digest(SEED + kind + "/" + str(value))


def blob(buf):
    return hashlib.sha1(b"blob " + str(len(buf)).encode() + b"\0" + buf).hexdigest()


def norm(s):
    return " ".join(re.findall(r"[^\W_]+", str(s).casefold()))


def title(s):
    return norm(re.sub(r"#\d+(?:_\d+)?$", "", unquote(str(s).removeprefix("/wiki/")).replace("_", " ")))


def write(p, data):
    if p.is_file():
        assert read(p) == data, f"Frozen artifact changed: {p}"
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".pending")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        tmp.replace(p)


def corpus_paths():
    cp = subprocess.run(
        [
            "rg",
            "--files",
            "--hidden",
            "-g",
            "!**/sessions/**",
            "-g",
            "!**/mixed-relationships/**",
            "-g",
            "!**/mixed_relationships/**",
            "records",
            "demo",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [ROOT / s for s in cp.stdout.splitlines()]


def history():
    path = OUT / "selection-history.json"
    if path.exists():
        return read(path)
    titles = set()
    questions = set()
    ids = set()
    snapshots = {}
    seen = set()
    files = corpus_paths()
    manifestnames = {
        "provenance.json",
        "selection.json",
        "documents.json",
        "gold.json",
        "files.json",
        "candidates.json",
        "scope.json",
        "extra-documents.json",
        "questions.json",
    }
    itemkeys = {
        "upstream",
        "upstreamId",
        "upstreamQuestion",
        "paper",
        "qid",
        "table",
        "table_id",
        "article_id",
        "question_id",
        "id",
    }

    def collect(z):
        if isinstance(z, dict):
            for key, v in z.items():
                if key in {"title", "rootTitle", "page_title", "document_title", "articleTitle"} and isinstance(v, str):
                    titles.add(title(v))
                if key == "question" and isinstance(v, str):
                    questions.add(norm(v))
                if key in itemkeys and isinstance(v, (str, int)):
                    ids.add(str(v))
                if key not in {
                    "answer",
                    "evidence",
                    "facts",
                    "provenance",
                    "sourceText",
                    "context",
                    "original",
                    "text",
                    "source",
                    "tokens",
                }:
                    collect(v)
        elif isinstance(z, list):
            for v in z:
                collect(v)

    meta_count = 0
    for f in files:
        if f.name in manifestnames and f.stat().st_size < 35_000_000:
            h = digest(f.read_bytes())
            if h in seen:
                continue
            seen.add(h)
            collect(read(f))
            meta_count += 1
        if f.parent.name == "corpus" and f.suffix in (".md", ".txt"):
            b = f.read_bytes()
            h = digest(b)
            if h in snapshots:
                continue
            snapshots[h] = str(f.relative_to(ROOT))
            ls = b.decode(errors="replace").splitlines()
            for s in ls[:3]:
                if s.startswith("# "):
                    titles.add(title(s[2:]))
                    break
    titles.update(read(R / "natural-questions/prior-titles.json"))
    old = read(R / "linked-tables/selection.json")
    targets = defaultdict(set)
    for panel, rs in old["groups"].items():
        for r in rs:
            ids.update((r["table"], r["id"]))
            titles.add(title(r["title"]))
            y = read(DATA / "hybridqa-corpus" / (r["passageBlob"] + ".json"))
            for link in y:
                targets[title(link)].add(panel + "/" + r["table"])
    result = dict(
        titles=sorted(titles),
        questions=sorted(questions),
        ids=sorted(ids),
        sourceSnapshots=snapshots,
        metadataFiles=meta_count,
        priorLinkedTargets={k: sorted(v) for k, v in targets.items()},
    )
    write(path, result)
    return result
