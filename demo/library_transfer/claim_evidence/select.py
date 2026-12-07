"""Draw two independent published-claim panels with no access to retrieval results."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_relationships import selection_common
from demo.library_transfer.paper_replication.selection import UNSUITABLE

HERE = Path(__file__).resolve().parent
DATA = Path("/private/tmp/library-public-bench")
OUT = study.RECORDS / "claim-evidence"
RELEASES = {
    "A": ("dev", "1ac8cfd964d4dcedc5de3375850fe3f93d39b89a73a475734bde864da1701f8f"),
    "B": ("train", "0c29ccba41e27c5b988ca5132085e8d67c7921f265707bea170bfbde12bceee7"),
}
ELEMENT = re.compile(r"^(.+?)_(header_cell|cell|table_caption|sentence|section|item|title)((?:_\d+)*)$")


def digest(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def title(s):
    return unicodedata.normalize("NFC", s.replace("_", " ")).strip()


def rank(group, value):
    return digest("source-claims-20261207/" + group + "/" + str(value))


def parse_ref(s):
    match = ELEMENT.fullmatch(s)
    if not match:
        raise ValueError("Unrecognized published evidence address")
    return title(match[1]), match[2], match[2] + match[3]


def run():
    if (OUT / "selection-lock.json").exists():
        return
    historic = study.read(study.RECORDS / "mixed-relationships/selection-history.json")
    old_titles = set(historic["titles"])
    # Protect more recent paper, table, and encyclopedia trials with their public file identities.
    for panel in "AB":
        docs = study.read(study.RECORDS / "prose-references" / panel / "documents.json")
        old_titles.update(selection_common.title(x["title"]) for x in docs.values())
        manifest = study.read(study.RECORDS / "mixed-relationships" / panel / "library.json")
        old_titles.update(selection_common.title(x["title"]) for x in manifest["documents"])
    used_titles, used_claims = set(), set()
    seals = {}
    for panel, (split, sha) in RELEASES.items():
        path = DATA / f"feverous-{split}.jsonl"
        assert study.filehash(path) == sha
        with path.open() as handle:
            rows = [r for line in handle if (r := json.loads(line)).get("claim", "").strip()]
        rows.sort(key=lambda r: rank(panel, r["id"]))
        public, grading, titles, cohort = [], [], set(), {}
        for group, quota in (("natural", 96), ("list", 12), ("sentences", 12)):
            chosen = 0
            for row in rows:
                claim = row["claim"].strip()
                key = selection_common.norm(claim)
                if key in used_claims or UNSUITABLE.search(claim):
                    continue
                elements = [parse_ref(s) for e in row["evidence"] for s in e["content"]]
                kinds = {k for _, k, _ in elements}
                if not elements or (group == "list" and "item" not in kinds):
                    continue
                if group == "sentences" and kinds != {"sentence"}:
                    continue
                sources = {n for n, _, _ in elements}
                norm_sources = {selection_common.title(n) for n in sources}
                if any(UNSUITABLE.search(n) for n in sources) or norm_sources & (old_titles | used_titles):
                    continue
                uid = rank("id/" + panel, row["id"])[:20]
                public.append(dict(id=uid, claim=claim))
                grading.append(
                    dict(
                        id=uid,
                        originalId=row["id"],
                        claim=claim,
                        label=row["label"],
                        evidence=row["evidence"],
                        cohort=group,
                    )
                )
                titles.update(sources)
                cohort[uid] = group
                used_titles.update(norm_sources)
                used_claims.add(key)
                chosen += 1
                if chosen == quota:
                    break
            assert chosen == quota, (panel, group, chosen)
        base = OUT / panel
        for name, value in (
            ("questions.json", public),
            ("eval/claims.json", grading),
            ("selection-titles.json", sorted(titles)),
        ):
            study.write_once(base / name, value)
        reserve = sorted(
            (q["id"] for q in public if cohort[q["id"]] == "natural"), key=lambda k: rank("native/" + panel, k)
        )[:24]
        seals[panel] = dict(
            release=sha,
            archive=split,
            natural=96,
            extraList=12,
            extraSentence=12,
            evidencePages=len(titles),
            reserved=reserve,
            files={
                name: study.filehash(base / name)
                for name in ("questions.json", "eval/claims.json", "selection-titles.json")
            },
        )
    study.write_once(
        OUT / "selection-lock.json",
        dict(
            panels=seals,
            implementation=study.filehash(Path(__file__)),
            protocol=study.filehash(HERE / "protocol.md"),
            screenedHistoricTitles=len(old_titles),
        ),
    )


if __name__ == "__main__":
    run()
