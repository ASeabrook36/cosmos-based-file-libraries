"""Seal original reading copies and questions without consulting publisher answers."""

import hashlib
import json
import re
import tarfile
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy_navigation.fixture import WORDS, anchors

ARCHIVE = Path("/private/tmp/library-public-bench")
OUT = study.root_for("capability-library-files")
SEED = "source-affordance-transfer-20261206/1/"
FILES = ("finqa-test.json", "qasper.tgz", "quality-dev.jsonl")
GENERIC = set(
    "Which Who Why What When Where How The They Does Did Is Was Will This Would In At After Before As".split()
)


def norm(text):
    return " ".join(text.split())


def order(key):
    return hashlib.sha256((SEED + key).encode()).hexdigest()


def inventory():
    financial = defaultdict(list)
    for item in study.read(ARCHIVE / FILES[0]):
        financial[item["filename"]].append(item)
    for name, items in financial.items():
        i = items[0]
        report = name.rsplit("/", 1)[0]
        grid = i["table_ori"]
        lines = [norm(t) for t in i["pre_text"] if t.strip()]
        if grid:
            rectangular = len(grid[0]) >= 2 and all(len(row) == len(grid[0]) for row in grid)
            for n, row in enumerate(grid):
                lines.append("| " + " | ".join(norm(str(cell)) for cell in row) + " |")
                if n == 0 and rectangular and any(str(x).strip() for x in row):
                    lines.append("| " + " | ".join("---" for _ in row) + " |")
        lines.extend(norm(t) for t in i["post_text"] if t.strip())
        yield "financial", name, report, name, lines, [(r["id"], norm(r["qa"]["question"]), None) for r in items]
    with tarfile.open(ARCHIVE / FILES[1]) as f:
        for split in ("train", "dev"):
            raw = json.load(f.extractfile(f"qasper-{split}-v0.3.json"))
            for paper, source in raw.items():
                lines = ["# " + norm(source["title"]), "## Abstract", norm(source["abstract"])]
                for sec in source["full_text"]:
                    if sec["section_name"]:
                        path = norm(sec["section_name"]).split(" ::: ")
                        lines.append("#" * min(6, len(path) + 1) + " " + path[-1])
                    lines.extend(norm(t) for t in sec["paragraphs"] if t.strip())
                yield (
                    "scientific",
                    paper,
                    paper,
                    source["title"],
                    lines,
                    [(q["question_id"], norm(q["question"]), None) for q in source["qas"]],
                )
    stories = {}
    with (ARCHIVE / FILES[2]).open() as f:
        for line in f:
            source = json.loads(line)
            if source["source"] != "Gutenberg":
                continue
            doc = source["article_id"]
            if doc not in stories:
                lines = ["# " + norm(source["title"])] + [
                    norm(s) for s in re.split(r"\n\s*\n", source["article"]) if s.strip()
                ]
                stories[doc] = (source["title"], lines, {})
            for q in source["questions"]:
                if len(q["options"]) == 4:
                    stories[doc][2][q["question_unique_id"]] = (
                        q["question_unique_id"],
                        norm(q["question"]),
                        [norm(x) for x in q["options"]],
                    )
    for doc, (title, lines, qs) in stories.items():
        yield "fiction", doc, doc, title, lines, list(qs.values())


def prior_keys():
    root = study.RECORDS
    originals, titles, reports = set(), set(), set()
    for p in [*root.glob("published/*/provenance.json"), *root.glob("unscoped/*/provenance.json")]:
        for info in study.read(p)["files"].values():
            originals.add(str(info["upstreamId"]))
            titles.add(norm(info["title"]).casefold())
    for p in (root / "paper-overviews/selection.json", *root.glob("paper-section-transfer/inputs/*/selection.json")):
        new = study.read(p)
        for row in new["questions"] if isinstance(new, dict) else new:
            originals.add(row["paper"])
            titles.add(norm(row["title"]).casefold())
    for p in root.glob("report-tables/*/design.json"):
        reports.update(study.read(p)["reportHashes"])
    sigs = defaultdict(set)
    viewed = set()
    for p in [*root.glob("**/corpus/*.md"), *(study.TRIAL / "fixture/corpus").glob("*.md")]:
        if OUT in p.parents:
            continue
        digest = study.filehash(p)
        if digest in viewed:
            continue
        viewed.add(digest)
        for a in set(anchors(p.read_text())):
            sigs[a].add(digest)
    return originals, titles, reports, sigs, viewed


def shared_source(text, index):
    w = WORDS.findall(text.casefold())
    matches, seen = set(), set()
    for i in range(len(w) - 14):
        a = tuple(w[i : i + 15])
        if a not in index or a in seen:
            continue
        seen.add(a)
        if matches & index[a]:
            return True
        matches.update(index[a])
    return False


def prepare():
    if (OUT / "selection.json").exists():
        return
    originals, titles, reports, index, viewed = prior_keys()
    candidates = defaultdict(list)
    for genre, doc, group, title, lines, qs in inventory():
        if not qs or doc in originals or norm(title).casefold() in titles:
            continue
        if genre == "financial" and hashlib.sha256(group.encode()).hexdigest() in reports:
            continue
        if not 75 <= sum(len(s.split()) for s in lines) <= 22000:
            continue
        candidates[genre].append((order("doc/" + doc), doc, group, title, lines, qs))
    neutral, sources = [], {}
    used, hashed = set(), set()
    dropped = defaultdict(int)
    for genre, records in sorted(candidates.items()):
        taken = 0
        for _, doc, group, title, lines, qs in sorted(records, key=lambda r: r[0]):
            if group in used:
                continue
            body = "\n".join(lines) + "\n"
            digest = hashlib.sha256(body.encode()).hexdigest()
            if digest in viewed or shared_source(body, index) or digest in hashed:
                dropped[genre] += 1
                continue
            qid, stem, choices = min(qs, key=lambda q: order("question/" + q[0]))
            name = genre + "-" + order("file/" + doc)[:9] + ".md"
            source = OUT / "corpus" / name
            source.parent.mkdir(parents=True, exist_ok=True)
            if source.exists():
                assert source.read_text() == body
            else:
                source.write_bytes(body.encode())
            original_question = stem
            if choices:
                original_question += " " + " ".join(f"({chr(65 + n)}) {x}" for n, x in enumerate(choices))
            neutral.append(
                dict(
                    id="C" + order(qid)[:16],
                    upstreamQuestion=qid,
                    question=original_question,
                    stem=stem,
                    genre=genre,
                    kind=genre + " comprehension",
                    document=name,
                    title=title,
                    upstream=doc,
                )
            )
            sources[name] = dict(
                genre=genre, upstream=doc, group=group, title=title, sha256=digest, words=len(body.split())
            )
            taken += 1
            used.add(group)
            hashed.add(digest)
            if taken == 8:
                break
    words = {n: WORDS.findall((OUT / "corpus" / n).read_text().casefold()) for n in sources}
    for q in neutral:
        doc = q["document"]
        marker = None
        if q["genre"] == "fiction":
            title = sources[doc]["title"]
            if len(title.split()) >= 2 and title.casefold() in q["stem"].casefold():
                marker = title
            else:
                for token in re.findall(r"\b[A-Z][a-z]{3,}\b", q["stem"]):
                    word = token.casefold()
                    if (
                        token not in GENERIC
                        and words[doc].count(word) >= 2
                        and all(word not in w for n, w in words.items() if n != doc)
                    ):
                        marker = token
                        break
        q["scope"] = "whole-library" if marker else "active-file"
        q["originalScopeMarker"] = marker
    study.write_once(OUT / "neutral.json", neutral)
    study.write_once(
        OUT / "selection.json",
        {
            "seed": SEED,
            "codeSHA256": study.filehash(Path(__file__)),
            "protocolSHA256": study.filehash(Path(__file__).with_name("protocol.md")),
            "inputs": {f: study.filehash(ARCHIVE / f) for f in FILES},
            "sources": sources,
            "exclusionFrame": dict(
                originalIds=len(originals),
                titles=len(titles),
                priorReportHashes=len(reports),
                priorOriginalBodies=len(viewed),
            ),
            "bodyOverlapExclusions": dict(dropped),
        },
    )
    print("Frozen fresh originals", len(neutral), [(q["genre"], q["scope"]) for q in neutral], flush=True)


if __name__ == "__main__":
    prepare()
