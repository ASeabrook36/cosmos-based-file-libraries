"""Verify and project every original benchmark filing before opening its answer/evidence annotations."""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication.selection import UNSUITABLE
from demo.library_transfer.published_pdf.search import tool

CACHE = Path("/private/tmp/library-public-bench")
TEMP = CACHE / "filing-scope"
OUT = study.root_for("filing-scope")
HERE = Path(__file__).resolve().parent
REV = "cc39aeb4afdf33909ee1412188bf89035950c2eb"
TREE = CACHE / "financebench-tree.json"
CAT = CACHE / "financebench-docs.jsonl"
QUEST = CACHE / "financebench-questions.jsonl"
ARCHIVE = CACHE / "financebench-original.zip"


def sha(value):
    return hashlib.sha256(value).hexdigest()


def blob(value):
    return hashlib.sha1(b"blob " + str(len(value)).encode() + b"\0" + value).hexdigest()


def read_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line]


def catalog():
    tree = study.read(TREE)
    assert tree["sha"] == REV and not tree["truncated"]
    members = {x["path"]: x for x in tree["tree"]}
    for f, name in ((CAT, "financebench_document_information"), (QUEST, "financebench_open_source")):
        assert blob(f.read_bytes()) == members["data/" + name + ".jsonl"]["sha"]
    ds = defaultdict(list)
    for d in read_lines(CAT):
        ds[d["doc_name"]].append(d)
    items = []
    for k, v in sorted(members.items()):
        if not k.startswith("pdfs/") or not k.lower().endswith(".pdf"):
            continue
        name = Path(k).stem
        options = ds.get(name, [])
        fields = {(o["company"], str(o["doc_period"]), o["doc_type"]) for o in options}
        # Conflicts remain explicit. Original filenames exist even without exact connector metadata.
        issuer0 = re.split(r"_20\d\d", name)[0]
        company, period, kind = next(iter(fields)) if len(fields) == 1 else (issuer0, "", "")
        year = re.search(r"_(20\d\d)", name)
        form = re.search(r"_(10K|8K|10Q|EARNINGS)(?:_|$)", name, re.I)
        date = re.search(r"(20\d\d[-_]\d\d[-_]\d\d)", name)
        items.append(
            dict(
                id=name,
                path=k,
                gitBlob=v["sha"],
                bytes=v["size"],
                company=company,
                period=period or (year[1] if year else ""),
                kind=kind or (form[1] if form else ""),
                fileCompany=issuer0,
                fileYear=year[1] if year else "",
                fileForm=form[1] if form else "",
                date=date[1].replace("_", "-") if date else "",
                metadataRows=len(options),
                metadataVariants=len(fields),
            )
        )
    return items


def reserve(docs):
    by_company = defaultdict(list)
    req = []
    eligible = []
    for q in read_lines(QUEST):
        if UNSUITABLE.search(q["question"]):
            continue
        req.append(dict(id=q["financebench_id"], question=q["question"]))
        by_company[q["company"]].append(q["financebench_id"])
        eligible.append(q)
    companies = sorted(by_company, key=lambda s: sha(("finbench-issuer-mix-dec7/" + s).encode()))
    labels = {s: "AB"[i % 2] for i, s in enumerate(companies)}
    by_stratum = defaultdict(list)
    for q in eligible:
        by_stratum[labels[q["company"]], q["question_type"]].append(q)
    reserved = []
    for (panel, kind), rows in sorted(by_stratum.items()):
        used = set()
        for q in sorted(rows, key=lambda q: sha(("filing-scope-reserve-1/" + q["financebench_id"]).encode())):
            if q["doc_name"] in used:
                continue
            used.add(q["doc_name"])
            reserved.append(q["financebench_id"])
            if len(used) == 5:
                break
    eval_metadata = [
        dict(
            id=q["financebench_id"],
            panel=labels[q["company"]],
            company=q["company"],
            kind=q["question_type"],
            declaredFile=q["doc_name"],
        )
        for q in eligible
    ]
    study.write_once(OUT / "questions.json", req)
    study.write_once(OUT / "eval-cohorts.json", eval_metadata)
    study.write_once(
        OUT / "selection.json",
        dict(
            revision=REV,
            tree=study.filehash(TREE),
            release=study.filehash(QUEST),
            catalog=study.filehash(CAT),
            questions=study.filehash(OUT / "questions.json"),
            cohorts=study.filehash(OUT / "eval-cohorts.json"),
            reserve=reserved,
            protocol=study.filehash(HERE / "protocol.md"),
            program=study.filehash(Path(__file__)),
            pdfs=len(docs),
            uniqueBlobs=len({d["gitBlob"] for d in docs}),
            n=len(req),
            exclusions=len(read_lines(QUEST)) - len(req),
            issuerPanels=labels,
        ),
    )


def extract(d):
    local = TEMP / "pdfs" / (d["gitBlob"] + ".pdf")
    dest = TEMP / "pages" / (d["gitBlob"] + ".json.gz")
    if not local.exists():
        with zipfile.ZipFile(ARCHIVE) as z:
            m = "financebench-" + REV + "/" + d["path"]
            body = z.read(m)
        assert len(body) == d["bytes"] and blob(body) == d["gitBlob"] and body.startswith(b"%PDF-")
        local.write_bytes(body)
    assert blob(local.read_bytes()) == d["gitBlob"]
    if not dest.exists():
        proc = subprocess.run(
            [tool("pdftotext"), "-layout", "-enc", "UTF-8", str(local), "-"], capture_output=True, check=True
        )
        pages = proc.stdout.decode().split("\f")
        if pages and not pages[-1].strip():
            pages.pop()
        info = subprocess.run([tool("pdfinfo"), str(local)], capture_output=True, check=True, text=True)
        count = int(re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)[1])
        assert len(pages) == count, (d["id"], len(pages), count)
        raw = json.dumps(dict(blob=d["gitBlob"], pages=pages), ensure_ascii=False, separators=(",", ":")).encode()
        dest.write_bytes(gzip.compress(raw, compresslevel=3, mtime=0))
    obj = json.loads(gzip.decompress(dest.read_bytes()))
    return dict(
        blob=obj["blob"],
        pages=len(obj["pages"]),
        textChars=sum(map(len, obj["pages"])),
        lowTextPages=sum(len(s.strip()) < 80 for s in obj["pages"]),
        fileHash=study.filehash(local),
        projection=study.filehash(dest),
    )


def run(only):
    docs = catalog()
    reserve(docs)
    study.write_once(OUT / "documents.json", docs)
    if only:
        return
    for name in ("pdfs", "pages"):
        (TEMP / name).mkdir(exist_ok=True, parents=True)
    unique = {d["gitBlob"]: d for d in docs}
    with ThreadPoolExecutor(4) as pool:
        data = list(pool.map(extract, unique.values()))
    study.write_once(
        OUT / "source-audit.json",
        dict(
            git=REV,
            pages=sum(d["pages"] for d in data),
            distinctPDFs=len(data),
            documents=study.filehash(OUT / "documents.json"),
            originals=data,
            converter=subprocess.run(
                [tool("pdftotext"), "-v"], capture_output=True, text=True, check=True
            ).stderr.splitlines()[0],
        ),
    )
    print(
        "Original files",
        len(docs),
        "distinct PDFs",
        len(data),
        "physical pages",
        sum(d["pages"] for d in data),
        flush=True,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--select", action="store_true")
    run(cli.parse_args().select)
