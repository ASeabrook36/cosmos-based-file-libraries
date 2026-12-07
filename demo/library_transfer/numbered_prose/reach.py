"""Count source-only reach of the frozen ordinal detector on heterogeneous local benchmark representations."""

from collections import defaultdict
from pathlib import Path

from demo.library_transfer.capabilities import manifest
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.overview_transfer import trial as overview

from . import outline, select


def sources():
    base = study.RECORDS
    paths = [
        ("original six-family fixture", study.TRIAL / "fixture" / "corpus"),
        ("public mixed named", [base / "published" / p / "corpus" for p in "ABC"]),
        ("public mixed standalone", [base / "unscoped" / p / "corpus" for p in ["U1", "U2"]]),
        (
            "science",
            [
                base / "paper-overviews" / "corpus",
                *[base / "paper-section-transfer" / "inputs" / p / "corpus" for p in "AB"],
            ],
        ),
        ("encyclopedia HTML", [base / "natural-questions" / p / "corpus" for p in "AB"]),
        (
            "other government libraries",
            [
                base / tag / p / "corpus"
                for tag in ("doc2dial-direct-sections", "doc2dial-agency-replication")
                for p in "AB"
            ],
        ),
        ("menu replication", base / "menu-public-files" / "corpus"),
        ("new NDAs", select.OUT / "corpus"),
    ]
    for cohort, roots in paths:
        for d in roots if isinstance(roots, list) else [roots]:
            for p in sorted(d.glob("*")):
                if p.is_file() and p.suffix in (".md", ".txt"):
                    yield cohort, str(p.relative_to(study.ROOT)), p.read_bytes().decode()
    data = Path("/private/tmp/library-public-bench")
    for fam, (name, *_) in overview.SOURCES.items():
        if not (data / name).exists():
            continue
        _, rows = overview.samples(data / name, fam)
        for _, sha, body, _ in rows:
            yield "long " + fam, sha, body


def main():
    groups = defaultdict(dict)
    for name, ident, body in sources():
        digest = study.qc.digest(body.encode())
        detected = outline.detect(body)[0]
        # A document may offer genuine Markdown sections elsewhere even when the numbered sequence is new.
        visible = manifest.structure_lines(body.splitlines())
        explicit = any(manifest.HEADING.match(line) for line in visible)
        groups[name][digest] = dict(
            id=ident, sourceSHA256=digest, explicitHeading=explicit, ordinalRegions=len(detected)
        )
    data = {}
    for name, rows in groups.items():
        docs = list(rows.values())
        data[name] = dict(
            documents=len(docs),
            numbered=sum(bool(d["ordinalRegions"]) for d in docs),
            hasSemanticHeading=sum(d["explicitHeading"] for d in docs),
            numberedWithoutRetainedHeading=sum(bool(d["ordinalRegions"]) and not d["explicitHeading"] for d in docs),
            rows=docs,
        )
    study.write_once(select.OUT / "cross-domain-reach.json", data)
    md = [
        "# Where the same printed-ordinal rule can operate",
        "These are existing local source representations, including structured HTML projections and plain transcripts. "
        "Each cohort deduplicates identical rendered document digests. The cohorts have different selection rules, "
        "lengths and source formats. Their proportions do not estimate a customer library. The check measures whether "
        "the frozen detector can attach a source-spanning series; a series still needs semantic and retrieval validation.",
        table(
            [
                "Existing cohort",
                "Distinct rendered documents",
                "Series detected",
                "With a retained heading",
                "Series and no retained heading",
            ],
            [
                [k, d["documents"], d["numbered"], d["hasSemanticHeading"], d["numberedWithoutRetainedHeading"]]
                for k, d in data.items()
            ],
        ),
    ]
    (select.OUT / "cross-domain-reach.md").write_text("\n\n".join(md) + "\n")


if __name__ == "__main__":
    main()
