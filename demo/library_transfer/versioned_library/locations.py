"""Score source-file and full-line coverage using external auditors' original addresses."""

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.linked_tables.outcomes import load
from demo.library_transfer.paper_tree.pack import subtract

from . import prepare, reader

ADDRESS = re.compile(r"([\w./%-]+\.md)(?::(?:L)?(\d+)(?:[-–](?:L)?(\d+))?)?", re.I)


def question_set(domain):
    with (prepare.raw(domain) / "gold_audit/audit_sample.csv").open(newline="") as f:
        return [
            r for r in csv.DictReader(f) if r["domain"] == domain.lower() and not prepare.EXCLUDE.search(r["question"])
        ]


def freeze(domain):
    base = prepare.OUT / domain
    qs = question_set(domain)
    neutral = [dict(id=r["audit_id"], question=r["question"]) for r in qs]
    assert len({r["id"] for r in neutral}) == len(neutral)
    study.write_once(base / "audit-questions.json", neutral)
    study.write_once(
        base / "audit-lock.json",
        dict(
            code=study.filehash(Path(__file__)),
            protocol=study.filehash(Path(__file__).with_name("audit-protocol.md")),
            reader=study.filehash(Path(reader.__file__)),
            neutral=study.filehash(base / "audit-questions.json"),
            duplicateWordings=len(qs) - len({r["question"] for r in qs}),
        ),
    )


def run(domain, evaluation):
    base = prepare.OUT / domain
    freeze(domain)
    folder = base / evaluation
    assert study.read(folder / "packets-lock.json")["packets"] == study.filehash(folder / "packets.json.gz")
    packets = {r["id"]: r for r in load(folder / "packets.json.gz")}
    docs = study.read(base / "documents.json")
    paths = {d["path"].removeprefix("corpus/"): i for i, d in enumerate(docs)}
    originals = [(prepare.raw(domain) / d["path"]).read_bytes().decode() for d in docs]
    line_locations = []
    for t in originals:
        pos = 0
        bounds = []
        for ln in t.splitlines(keepends=True):
            a = pos + len(ln) - len(ln.lstrip())
            b = pos + len(ln.rstrip())
            bounds.append((a, b) if b > a else None)
            pos += len(ln)
        line_locations.append(bounds)
    with (prepare.raw(domain) / "gold_audit/final_labels.csv").open(newline="") as handle:
        labels = {r["audit_id"]: r for r in csv.DictReader(handle)}
    rows = []
    for q in question_set(domain):
        uid = q["audit_id"]
        report = labels[uid]
        refs = set()
        files = set()
        unresolved = []
        for path, a, b in ADDRESS.findall(report["evidence"]):
            path = path.lstrip("./")
            matches = [i for k, i in paths.items() if k == path or path.endswith("/" + k)]
            if len(matches) != 1:
                unresolved.append(path)
                continue
            n = matches[0]
            files.add(n)
            if a:
                for line in range(int(a), int(b or a) + 1):
                    if 0 < line <= len(line_locations[n]) and line_locations[n][line - 1]:
                        refs.add((n, line))
                    else:
                        unresolved.append(f"{path}:{line}")
        row = dict(
            id=uid,
            category=q["category"],
            fileCount=len(files),
            lineCount=len(refs),
            unresolved=unresolved,
            verdict=report["final_verdict"],
            methods={},
        )
        for arm, v in packets[uid]["views"].items():
            spans = defaultdict(list)
            included = set()
            for n, a, b, kind in v["ranges"]:
                included.add(n)
                if kind == "text":
                    spans[n].append((a, b))
            seen = sum(not subtract(*line_locations[n][line - 1], spans[n]) for n, line in refs)
            row["methods"][arm] = dict(
                anyFile=bool(files & included) if files else None,
                allFiles=files.issubset(included) if files and not unresolved else None,
                anyLine=bool(seen) if refs else None,
                allLines=seen == len(refs) if refs and not unresolved else None,
                fractionLines=seen / len(refs) if refs else None,
            )
        rows.append(row)
    groups = defaultdict(list)
    for r in rows:
        for name in ("all", r["category"], r["verdict"]):
            groups[name].append(r)
    stats = {}
    for k, items in groups.items():
        stats[k] = {}
        for arm in reader.ARMS:
            stats[k][arm] = {}
            for metric in ("anyFile", "allFiles", "anyLine", "allLines", "fractionLines"):
                values = [v["methods"][arm][metric] for v in items if v["methods"][arm][metric] is not None]
                stats[k][arm][metric] = dict(n=len(values), sum=sum(values))
    output = dict(
        domain=domain,
        ranker=evaluation,
        rows=rows,
        stats=stats,
        source=study.filehash(folder / "packets-lock.json"),
        limitation="Verified source locations cited by published auditors. Full-line recall requires visible original "
        "words, including their exact edition. The released gold may have other valid supporting evidence.",
    )
    study.write_once(folder / "audited-source-recall.json", output)
    print(domain, evaluation, {k: v["allLines"] for k, v in stats["all"].items()}, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("domain", choices=prepare.REVISIONS)
    p.add_argument("action", choices=("freeze", "source-bm25", "source-hybrid"))
    args = p.parse_args()
    if args.action == "freeze":
        freeze(args.domain)
    else:
        run(args.domain, args.action)
