"""Choose a single serving reader using only independently generated source probes."""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from demo.library_transfer.catalogue.bundles import validate
from demo.library_transfer.eval import study
from demo.library_transfer.minimal_evidence.exposure import packet_ranges
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.scoped.reader import ScopedLibrary

HERE = Path(__file__).resolve().parent
ORDER = ("flat", "nearby", "raw_multiscale", "structure", "bundle900")


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for name in ("fixture", "probes", "ingest", "cache"):
        c.add_argument("--" + name, type=Path, required=True)
    c.add_argument("--scope", choices=("library", "named"), required=True)
    a = c.parse_args()
    corpus = a.fixture / "corpus"
    validate(corpus, a.ingest)
    rows = study.read(a.probes / "probes.json")
    catalogue = study.read(a.ingest / "records.json")
    meta = study.read(a.fixture / "provenance.json").get("files", {})
    docs = {
        p.relative_to(corpus).as_posix(): (p.read_text().splitlines(), study.filehash(p)) for p in corpus.glob("*.md")
    }
    details = []
    books = defaultdict(lambda: defaultdict(list))
    with DenseEncoder(a.cache) as enc:
        lib = ScopedLibrary(corpus, enc, meta, catalogue)
        raw = {}
        try:
            for q in rows:
                doc = q["document"] if a.scope == "named" else None
                # Library-wide retrieval receives only the synthetic question.
                e = lib.get_engine(doc)
                s = q["question"]
                if doc not in raw:
                    raw[doc] = RawReader(e)
                views = {m: e.packet(s, m) for m in ("flat", "nearby", "structure")}
                views["raw_multiscale"] = raw[doc].packet(s, "raw_multiscale")
                views["bundle900"] = lib.get_bundle(doc).retrieve(s, "bundle", 900)
                measures = {}
                for m, view in views.items():
                    intervals = packet_ranges(view, docs)
                    ok = all(
                        any(
                            lo <= t["start"] and hi >= t["end"]
                            for lo, hi in intervals.get((t["document"], t["line"]), [])
                        )
                        for t in q["required"]
                    )
                    measures[m] = dict(complete=ok, evidenceTokens=view["tokens"])
                    books[m][q["document"]].append(ok)
                details.append(dict(id=q["id"], document=q["document"], measures=measures))
        finally:
            for v in raw.values():
                v.close()
            lib.close()
    scores = {m: statistics.mean(statistics.mean(b) for b in v.values()) for m, v in books.items()}
    top = max(scores.values())
    choice = next(m for m in ORDER if scores[m] >= top - 0.03)
    sel = dict(
        scope=a.scope,
        selected=choice,
        scores=scores,
        margin=0.03,
        priority=ORDER,
        docs=len(books[choice]),
        n=len(rows),
        probeSHA256=study.filehash(a.probes / "probes.json"),
        ingestSHA256=study.filehash(a.ingest / "records.json"),
        policySHA256=study.filehash(Path(__file__)),
        protocolSHA256=study.filehash(HERE / "protocol.md"),
    )
    # JSON round-trip puts the tuple into its canonical list form on replay.
    study.write_once(a.probes / "choice.json", json.loads(json.dumps(sel)))
    study.write_once(a.probes / "source-scores.json", details)
    print(a.probes.name, choice, scores, flush=True)


if __name__ == "__main__":
    main()
