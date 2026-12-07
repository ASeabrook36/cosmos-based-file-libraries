"""Apply the frozen paragraph comparison to all 157 older QASPER study files as development only."""

import argparse
import gzip
import json
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.paper_replication import selection as papers
from demo.library_transfer.paragraph_transfer import reader, search
from demo.library_transfer.reader import DenseEncoder

from . import prepare, retrieve, score

OLDER = prepare.OUT / "historical"
COHORTS = ("first85", "sectionsA", "sectionsB")


def materials(name):
    if name == "first85":
        root = study.root_for("paper-overviews")
        rows = study.read(root / "selection.json")["questions"]
    else:
        root = study.root_for("paper-section-transfer") / "inputs" / name[-1]
        rows = study.read(root / "selection.json")
    return root, rows


def run(name):
    root, rows = materials(name)
    target = OLDER / name
    target.mkdir(parents=True, exist_ok=True)
    out = target / "openings"
    out.mkdir(exist_ok=True)
    study.write_once(
        target / "plan.json",
        dict(
            sourceSelection=study.filehash(root / "selection.json"),
            replication=study.filehash(prepare.OUT / "reader-lock.json"),
            code=study.filehash(Path(__file__)),
            questions=[r["id"] for r in rows],
            policy="All earlier study question and file identities, reused only for development. Same paragraph, shifted, "
            "small flat, 425 flat and two neighbor source paths. No native answers or outcome-based selection.",
        ),
    )
    pub = {s: prepare.read(s) for s in ("train", "dev")}
    result = []

    class Used(dict):
        def items(self):
            return ((a, self[a]) for a in ("flat85", "flat190", "flat425", "paragraph", "shifted"))

    original = reader.build

    def relevant(src, units):
        return Used(original(src, units))

    with ExitStack() as stack:
        stack.enter_context(patch.multiple(search, OUT=root, CAPS=(900,), ARMS=tuple(retrieve.ARMS)))
        stack.enter_context(patch.object(reader, "build", relevant))
        enc = stack.enter_context(DenseEncoder("/private/tmp/fli-paragraph-earlier-" + name + ".sqlite"))
        for i, q in enumerate(rows, 1):
            pid = q["paper"]
            uid = q["id"]
            split = q.get("split") or q["sourceSplit"]
            article = pub[split][pid]
            qa = next(a for a in article["qas"] if a["question_id"] == uid)
            lines, anns, _ = papers.annotate(article, qa)
            assert qa["question"] == q["question"]
            doc = pid + ".md"
            path = root / "corpus" / doc
            data = path.read_bytes()
            text = data.decode()
            assert text.removesuffix("\n") == "\n".join(lines)
            cuts = []
            pos = 0
            for line in lines:
                cuts.append([pos, pos + len(line)])
                pos += len(line) + 1
            dest = out / (uid + ".json.gz")
            if not dest.exists():
                packed = search.runfile(
                    dict(document=doc, sha256=study.qc.digest(data), units=cuts, questions=[q]), enc
                )
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(
                    gzip.compress(json.dumps(packed, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)
                )
                tmp.replace(dest)
            packed = json.loads(gzip.decompress(dest.read_bytes()))
            assert packed["source"] == study.qc.digest(data)
            annotations = [
                {**a, "extractive": raw["answer"]["extractive_spans"]}
                for a, raw in zip(anns, qa["answers"], strict=True)
            ]
            result.append(
                dict(
                    id=uid,
                    document=doc,
                    panel="A" if split == "train" else "B",
                    views=score.assess(score.Source(text), doc, annotations, packed, uid),
                )
            )
            if i % 12 == 0:
                print(name, i, "of", len(rows), flush=True)
    study.write_once(
        target / "complete.json",
        dict(
            files={p.name: study.filehash(p) for p in sorted(out.glob("*.gz"))},
            plan=study.filehash(target / "plan.json"),
        ),
    )
    score.summarize("historical-" + name, result)


def pool():
    groups = [study.read(score.OUT / ("historical-" + n + ".json"))["rows"] for n in COHORTS]
    rows = [r for g in groups for r in g]
    fresh = {r["id"] for r in study.read(score.OUT / "pooled.json")["rows"]}
    assert len(rows) == 157 and len({r["document"] for r in rows}) == 157 and not fresh & {r["id"] for r in rows}
    score.summarize("historical-all-157", rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cohort", choices=(*COHORTS, "all"))
    args = cli.parse_args()
    pool() if args.cohort == "all" else run(args.cohort)
