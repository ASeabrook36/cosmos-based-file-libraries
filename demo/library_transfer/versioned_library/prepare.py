"""Lock the original open-source releases, neutral queries and document version metadata."""

import argparse
import csv
import hashlib
import re
import subprocess
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from demo.library_transfer.eval import study
from demo.library_transfer.published_pdf import prepare as pdf

DATA = pdf.DATA / "versionqa"
OUT = study.RECORDS / "versioned-library"
REVISIONS = {
    "Legal": "6490cd770a69ddb451fed57a7cddf8ada9824f16",
    "Software": "6b76a11a2337597adf555c2d953a0432b0d17634",
}
EXCLUDE = re.compile(
    r"\b(cve|vulnerabilit\w*|exploit\w*|attack\w*|weapon\w*|ammunition|ransomware|"
    r"sshdump|packet sniff\w*|gunpowder|payload|malware|remote code execution)\b",
    re.I,
)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def raw(domain):
    return DATA / domain / "original-release"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def version(text, fallback):
    m = re.search(r"^Version:\s*([^\n]+)", "\n".join(text.splitlines()[:8]), re.M)
    if m:
        return m[1].strip()
    title = text.splitlines()[0]
    m = re.search(r"(?<![\w.])v?(\d+(?:\.\d+)+(?:[a-z]+\d*)?)(?![\d.])", title, re.I)
    return m[1] if m else fallback


def build(domain):
    root = DATA / domain
    repo = raw(domain)
    revision = REVISIONS[domain]
    assert git(repo, "rev-parse", "HEAD").decode().strip() == revision
    blobs = {}
    for row in git(repo, "ls-tree", "-r", "-z", revision, "corpus").split(b"\0"):
        if row:
            meta, path = row.split(b"\t", 1)
            blobs[path.decode()] = meta.decode().split()[-1]
    # These fields describe the source files. No release-provided chunk text or question labels are used by the index.
    columns = ["file_path", "doc_type", "category", "document", "version_raw"]
    compiled = root / "chunks/chunks.parquet"
    source = {}
    for a in pq.read_table(compiled, columns=columns).to_pylist():
        s = a["file_path"].split("raw/", 1)[1]
        path = "corpus/" + s
        properties = tuple(a[c] for c in columns[1:])
        if path in source:
            assert source[path] == properties
        else:
            source[path] = properties
    assert set(source) == set(blobs)
    docs = []
    for path, (kind, cat, name, rev) in sorted(source.items()):
        buf = (repo / path).read_bytes()
        assert hashlib.sha1(b"blob " + str(len(buf)).encode() + b"\0" + buf).hexdigest() == blobs[path]
        txt = buf.decode()
        docs.append(
            dict(
                path=path,
                id="v" + digest(domain + "/" + path)[:14],
                blob=blobs[path],
                kind=kind,
                category=cat,
                series=name,
                version=version(txt, rev),
                title=txt.splitlines()[0].lstrip("# "),
            )
        )
    qfile = root / "evaluation/evaluation_set.parquet"
    cols = pq.ParquetFile(qfile).schema_arrow.names
    keys = {k.lower(): k for k in cols}
    questions = pq.read_table(qfile, columns=[keys["type"], keys["question"]]).to_pylist()
    with (repo / "gold_audit/audit_sample.csv").open(newline="") as handle:
        audited = {
            int(r["evaluation_set_row"]) for r in csv.DictReader(handle) if r["domain"].lower() == domain.lower()
        }
    strata = defaultdict(list)
    for i, q in enumerate(questions):
        text = q[keys["question"]]
        if not EXCLUDE.search(text):
            strata[q[keys["type"]], i in audited].append((digest("library-versionqa-frozen-1/" + text), text, i))
    selected, grading = [], []
    picked = set()
    for typ, audited_flag in sorted(strata, key=lambda v: (not v[1], v[0])):
        group = []
        for h, text, i in sorted(strata[typ, audited_flag]):
            if text not in picked:
                group.append((h, text, i))
                picked.add(text)
                if len(group) == 2:
                    break
        for panel, (h, text, i) in zip("AB", group, strict=True):
            uid = domain[0] + h[:16]
            selected.append(dict(id=uid, question=text))
            grading.append(dict(id=uid, panel=panel, category=typ, evaluationRow=i, audited=audited_flag))
    assert len(selected) == 24 and len({q["id"] for q in selected}) == len(selected)
    dest = OUT / domain
    for name, obj in (("documents", docs), ("questions", selected), ("strata", grading)):
        study.write_once(dest / (name + ".json"), obj)
    study.write_once(
        dest / "lock.json",
        dict(
            revision=revision,
            implementation=study.filehash(Path(__file__)),
            design=study.filehash(Path(__file__).with_name("protocol.md")),
            metadata=study.filehash(compiled),
            releasedQuestions=study.filehash(qfile),
            source=study.filehash(dest / "documents.json"),
            questions=study.filehash(dest / "questions.json"),
            strata=study.filehash(dest / "strata.json"),
            retrievedData="https://huggingface.co/datasets/VersionRAG/VersionQA-" + domain,
        ),
    )
    print(domain, len(docs), len(selected), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("domain", choices=REVISIONS)
    build(p.parse_args().domain)
