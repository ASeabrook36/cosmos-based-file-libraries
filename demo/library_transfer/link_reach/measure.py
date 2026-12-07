"""Measure where previously tested cross-file retrieval is possible before reading any labels."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import HEADING, clean, slices
from demo.library_transfer.scoped.reader import Resolver
from demo.library_transfer.title_links.reader import Names

R = study.RECORDS
PANELS = {
    "mixed": (study.TRIAL / "fixture", R / "questions.json", "primary"),
    "authored": (R / "unscoped-fixture", R / "unscoped/questions.json", "unscoped"),
    "u1": (R / "unscoped/U1", R / "u1-base/questions.json", "u1-base"),
    "u2": (R / "unscoped/U2", R / "u2-base/questions.json", "u2-base"),
    **{f"named-{p.lower()}": (R / f"published/{p}", R / f"external-{p.lower()}-scoped/questions.json", f"external-{p.lower()}-scoped") for p in "BC"},
    **{f"hotpot-{p.lower()}": (R / f"hotpot/{p}", R / f"hotpot-{p.lower()}/questions.json", f"hotpot-{p.lower()}") for p in "AB"},
    **{f"news-{p.lower()}": (R / f"news/{p}", R / f"news/{p}/questions.json", f"news-{p.lower()}-answer") for p in "AB"},
    **{f"longform-{p.lower()}": (R / f"longform/{p}", R / f"longform-{p.lower()}-neutral.json", f"longform-{p.lower()}") for p in "AB"},
}

def measure(fixture, questions):
    corpus = fixture / "corpus"
    docs = {}
    titles = {}
    digests = {}
    for p in sorted(corpus.rglob("*.md")):
        doc = p.relative_to(corpus).as_posix()
        data = p.read_bytes()
        digests[doc] = hashlib.sha256(data).hexdigest()
        lines = data.decode("utf-8-sig").splitlines()
        docs[doc] = lines
        title = next((clean(m[2]) for line in lines if (m := HEADING.match(line)) and len(m[1]) == 1), "")
        if title:
            titles[doc] = title
    index = Names(titles)
    body = {d for d, lines in docs.items() if any(line.strip() and not HEADING.match(line) for line in lines)}
    edges = Counter()
    witness = {}
    for doc, lines in docs.items():
        for n, line in enumerate(lines, 1):
            if not line.strip() or HEADING.match(line):
                continue
            for a, b in slices(line):
                for target in index.match(line[a:b]):
                    if doc == target or target not in body:
                        continue
                    edges[doc, target] += 1
                    w = dict(document=doc, line=n, start=a, end=b, target=target, documentSHA256=digests[doc], targetSHA256=digests[target])
                    witness.setdefault(doc, w)
                    witness.setdefault(target, w)
    metadata = study.read(fixture / "provenance.json").get("files", {})
    resolver = Resolver(titles, metadata)
    choices = {}
    for q in study.read(questions):
        query = q["question"]
        scoped = resolver.resolve(query).document
        named = index.match(query)
        connected = [n for n in named if n in witness]
        choices[q["id"]] = dict(route="linked" if not scoped and connected else "nearby", explicitScope=scoped,
                                matchedTitles=named, exampleLink=witness[connected[0]] if connected and not scoped else None)
    active = sum(x["route"] == "linked" for x in choices.values())
    return dict(documents=len(docs), documentsWithTitle=len(titles), sourceTargetPairs=len(edges),
                uniqueSourceMentions=sum(edges.values()), documentsWithRelations=len(witness),
                questions=len(choices), explicitlyScoped=sum(bool(x["explicitScope"]) for x in choices.values()),
                eligible=active, maximumPossibleGainPP=round(100*active/len(choices),2), choices=choices)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(exist_ok=True,parents=True)
    for panel, (fixture, queries, stage) in PANELS.items():
        if not queries.exists():
            print(panel, "neutral questions unavailable", flush=True)
            continue
        result = measure(fixture, queries)
        target = a.out / (panel+".json")
        study.write_once(target, dict(protocol=study.filehash(Path(__file__).with_name("protocol.md")),
                                     code=study.filehash(Path(__file__)), neutralQueries=study.filehash(queries), stage=stage, **result))
        print(panel, result["documents"], result["eligible"], "/", result["questions"], flush=True)

if __name__ == "__main__":
    main()
