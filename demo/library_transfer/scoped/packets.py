"""Prepare scoped evidence with one common resolver for baseline and structure readers."""

import argparse
import json
import time
from pathlib import Path

from demo.library_transfer.catalogue.packets import validate
from demo.library_transfer.reader import DenseEncoder

from .reader import ScopedLibrary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("fixture", "questions", "ingest", "cache", "output", "stats"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    corpus = a.fixture / "corpus"
    validate(corpus, a.ingest)
    titles = json.loads((a.fixture / "provenance.json").read_text())["files"]
    qs = json.loads(a.questions.read_text())
    if any(set(q) != {"id", "question"} for q in qs):
        raise ValueError("Retrieval accepts only neutral IDs and questions.")
    rows = json.loads((a.ingest / "records.json").read_text())
    with DenseEncoder(a.cache) as enc:
        start = time.perf_counter()
        library = ScopedLibrary(corpus, enc, titles, rows)
        try:
            selected = {library.resolver.resolve(q["question"]).document for q in qs}
            for doc in sorted(selected, key=lambda k: k or ""):
                library.get_engine(doc)
                library.get_bundle(doc)
            preprocessed = time.perf_counter() - start
            result = []
            for ix, q in enumerate(qs):
                text = q["question"]
                resolved = library.resolver.resolve(text)
                arms = ["flat", "nearby", "structure", "aliases", "bundle760", "bundle900"]
                arms = arms[ix % len(arms) :] + arms[: ix % len(arms)]
                packets = {}
                for arm in arms:
                    begin = time.perf_counter()
                    method = "bundle" if arm.startswith("bundle") else arm
                    budget = 760 if arm == "bundle760" else 900
                    r = library.packet(text, method, budget)
                    r["retrievalMs"] = (time.perf_counter() - begin) * 1000
                    if resolved.document:
                        assert all(src["document"] == resolved.document for src in r["sources"])
                    packets[arm] = r
                # Isolate title removal from pre-ranking scope restriction for each ordinary reader.
                for arm in ("flat", "nearby", "structure"):
                    packets["strip-only-" + arm] = library.global_index.packet(resolved.query, arm)
                    packets["scope-only-" + arm] = library.get_engine(resolved.document).packet(text, arm)
                result.append({**q, "arms": packets})
            a.output.parent.mkdir(exist_ok=True, parents=True)
            a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            a.stats.write_text(
                json.dumps(
                    dict(
                        resolved=len([q for q in qs if library.resolver.resolve(q["question"]).document]),
                        questions=len(qs),
                        globalAndViewsBuildSeconds=preprocessed,
                        encoderBuildCacheHits=enc.warm_hits,
                        indexedDocumentViews=len(library.engines) - 1,
                        sourceSHA256=library.global_index.digests,
                    ),
                    indent=2,
                )
                + "\n"
            )
        finally:
            library.close()


if __name__ == "__main__":
    main()
