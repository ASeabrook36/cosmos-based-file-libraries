"""Add a fixed set of same-domain competitors, excluding every external holdout file."""

import argparse
import json
import shutil
from pathlib import Path

from demo.library_transfer.public_panel import prepare


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("downloads", "panels", "fixture", "out"):
        cli.add_argument("--" + arg, type=Path, required=True)
    cli.add_argument("--per-domain", type=int, default=40)
    a = cli.parse_args()
    excluded = {n for path in a.panels.glob("*/provenance.json") for n in prepare.read(path.parent, path.name)["files"]}
    source = a.fixture / "corpus"
    corpus = a.out / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    for p in source.glob("*.md"):
        shutil.copyfile(p, corpus / p.name)
    shutil.copyfile(a.fixture / "gold.json", a.out / "gold.json")
    groups = {}
    for produce in (prepare.papers, prepare.finance, prepare.fiction, prepare.encyclopedias, prepare.gov):
        for genre, doc, title, lines, _ in produce(a.downloads):
            n = genre + "-" + prepare.order(genre, doc)[:10] + ".md"
            if n in excluded or not 75 <= len(" ".join(lines).split()) <= 22000:
                continue
            groups.setdefault(genre, []).append((prepare.order("scale/20261206/" + genre, doc), n, lines))
    files = {}
    for genre, docs in groups.items():
        for _, name, lines in sorted(docs)[: a.per_domain]:
            raw = ("\n".join(lines) + "\n").encode()
            (corpus / name).write_bytes(raw)
            files[name] = {"sourceSHA256": prepare.sha(raw), "role": "unqueried competitor", "genre": genre}
    report = {
        "perDomainLimit": a.per_domain,
        "targetDocuments": len(list(source.glob("*.md"))),
        "competitors": files,
        "totalBytes": sum(p.stat().st_size for p in corpus.glob("*.md")),
        "words": sum(len(p.read_text().split()) for p in corpus.glob("*.md")),
    }
    (a.out / "distractors.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["targetDocuments"], "targets +", len(files), "additional files,", report["words"], "words")


if __name__ == "__main__":
    main()
