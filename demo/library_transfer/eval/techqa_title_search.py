"""Repeat the true title in each indexed unit and measure its effect on government and original technical notes."""

import gzip
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean

from demo.library_transfer.eval import doc2dial_neighbor_lookup as lookup
from demo.library_transfer.eval import doc2dial_neighbors as trial
from demo.library_transfer.eval import doc2dial_sections, study, techqa_sections, techqa_source
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid

OUT = techqa_source.OUT / "titles-in-index"


def make_index(docs, names, encoder):
    base = reader.Library.__new__(reader.Library)
    base.docs = {k: reader.Source(k, s) for k, s in docs.items()}
    by = defaultdict(list)
    for k, source in base.docs.items():
        for width in (125, 190, 500):
            by["fixed" + str(width)].extend(source.windows(source.root, width))
        sections = [s for s in source.sections if source.text[s.lo : s.hi].strip()]
        sections[0] = reader.Span(k, 0, sections[0].hi)
        by["wholeSection"].extend(sections)
        by["artificial"].extend(doc2dial_sections.cuts(source, sections))
    base.units = by
    base.indexes = {}
    for arm, spans in by.items():
        index_text = []
        for s in spans:
            title = names[s.doc]
            header = s.doc + "\n" + (title + "\n" if title else "")
            index_text.append(header + docs[s.doc][s.lo : s.hi])
        base.indexes[arm] = Hybrid(index_text, encoder)
    return base


def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    code = [Path(m.__file__) for m in (reader, doc2dial_sections, lookup)] + [Path(__file__)]
    study.write_once(
        OUT / "freeze.json",
        dict(
            protocol=study.filehash(techqa_source.OUT / "title-sensitivity-protocol.md"),
            original=study.filehash(techqa_source.OUT / "reader-freeze.json"),
            government={k: study.filehash(p / "freeze.json") for k, p in trial.STAGES.items()},
            code={str(p.relative_to(study.ROOT)): study.filehash(p) for p in code},
        ),
    )


def snapshot(kind, panel):
    if kind == "techqa":
        data = techqa_source.OUT / panel
        lock = study.read(data / "opening-lock.json")
        archive = data / "openings.json.gz"
        assert study.filehash(archive) == lock["openingsSHA256"]
        caps = json.loads(gzip.decompress(archive.read_bytes()))
        original = {(r["id"], r["arm"]): r for r in caps if r["scope"] == "library" and r["cap"] == 300}
        questions = study.read(data / "questions.json")
        keys = {r["id"]: (r["document"], r["witness"]) for r in study.read(data / "proof.json")}
    else:
        data = trial.SOURCES[kind] / panel
        _, qs = study.verify_seal(trial.STAGES[kind])
        questions = study.read(data / "gold.json")
        original = {(q["id"], arm): qs[q["id"]][arm] for q in questions for arm in trial.ARMS}
        keys = {r["id"]: (r["document"], r["solution"]) for r in study.read(data / "proof.json")}
    metadata = study.read(data / "files.json")
    docs = {k: (data / "corpus" / k).read_bytes().decode() for k in metadata}
    names = {}
    for k, v in metadata.items():
        if kind == "techqa":
            names[k] = " ".join(v["title"].split())
        else:
            match = re.search(r"^#\s+([^\r\n]+)", docs[k], flags=re.MULTILINE)
            names[k] = match.group(1).strip() if match else ""
    return docs, names, questions, keys, original


def collect(kind, panel):
    # The search path accepts only source documents, their titles and the original question. Evaluation joins later.
    docs, names, questions, _, original = snapshot(kind, panel)
    outputs = []
    ix_stats = []
    for treatment in (False, True):
        title = names if treatment else {k: "" for k in names}
        with DenseEncoder("/private/tmp/library-techqa-title.sqlite") as encoder:
            index = make_index(docs, title, encoder)
            try:
                for k, db in index.indexes.items():
                    ix_stats.append(
                        dict(
                            title=treatment,
                            arm=k,
                            units=len(index.units[k]),
                            lexicalBytes=len(db.db.serialize()),
                            vectorBytes=db.vectors.nbytes,
                        )
                    )
                for q in questions:
                    for arm in trial.ARMS:
                        got, query_ms = lookup.call(index, q["question"], arm, encoder)
                        if not treatment:
                            expected = original[q["id"], arm]
                            assert expected["ranges"] == got["ranges"] and expected["tokens"] == got["tokens"]
                        outputs.append(
                            dict(
                                id=q["id"],
                                title=treatment,
                                arm=arm,
                                ranges=got["ranges"],
                                tokens=got["tokens"],
                                queryMs=query_ms,
                            )
                        )
            finally:
                index.close()
    path = OUT / f"{kind}-{panel}.json"
    study.write_once(
        path, dict(freeze=study.filehash(OUT / "freeze.json"), names=names, indexes=ix_stats, rows=outputs)
    )
    print(kind, panel, "title/no-title packets", len(outputs), flush=True)


def score():
    seals = {}
    rows = []
    for kind in ("original", "new", "techqa"):
        for panel in "AB":
            path = OUT / f"{kind}-{panel}.json"
            seals[path.name] = study.filehash(path)
    for kind in ("original", "new", "techqa"):
        for panel in "AB":
            _, _, _, keys, _ = snapshot(kind, panel)
            for r in study.read(OUT / f"{kind}-{panel}.json")["rows"]:
                doc, solution = keys[r["id"]]
                shown = [(i, j) for k, i, j in r["ranges"] if k == doc]
                complete = (
                    techqa_sections.assess(solution, shown)[0]
                    if kind == "techqa"
                    else doc2dial_sections.contains(solution, shown)
                )
                rows.append(
                    dict(
                        panel=panel,
                        cohort=kind,
                        id=r["id"],
                        arm=r["arm"],
                        title=r["title"],
                        complete=complete,
                        correctFileFirst=r["ranges"][0][0] == doc,
                        correctFileVisible=bool(shown),
                        tokens=r["tokens"],
                    )
                )
    groups = defaultdict(list)
    for r in rows:
        for label in (r["cohort"], r["cohort"] + "/" + r["panel"], "all"):
            groups[label, r["arm"], r["title"]].append(r)
    sums = [
        dict(
            cohort=k,
            arm=a,
            hasTitle=t,
            n=len(v),
            complete=sum(s["complete"] for s in v),
            correctFileFirst=sum(s["correctFileFirst"] for s in v),
            correctFileVisible=sum(s["correctFileVisible"] for s in v),
            meanTokens=mean(s["tokens"] for s in v),
        )
        for (k, a, t), v in sorted(groups.items())
    ]
    study.write_once(
        OUT / "outcomes.json",
        dict(implementation=study.filehash(OUT / "freeze.json"), openings=seals, summary=sums, rows=rows),
    )
    for z in sums:
        if z["cohort"] in ("new", "techqa", "original") and z["arm"] in ("wholeSection", "fixed125", "near125"):
            print(z["cohort"], z["arm"], z["hasTitle"], z["complete"], flush=True)


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "freeze":
        prepare()
    elif sys.argv[1] == "run":
        prepare()
        for kind in ("original", "new", "techqa"):
            for panel in "AB":
                if not (OUT / f"{kind}-{panel}.json").exists():
                    collect(kind, panel)
        score()
