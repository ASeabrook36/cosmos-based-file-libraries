"""Skip the three unused structural vector indexes while retaining all frozen passage implementations."""

from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study as artifacts
from demo.library_transfer.reader import engine

from . import study


def passage_engine(corpus, encoder):
    hybrid = engine.Hybrid
    built = []

    def construct(texts, enc):
        built.append(len(texts))
        if len(built) == 1:
            return hybrid(texts, enc)
        return None

    with patch.object(engine, "Hybrid", construct):
        e = engine.Engine(corpus, encoder)
    assert len(built) == 4 and len(e.flat) == built[0] and e.flat_index is not None
    assert e.unit_index is None and e.sec_index is None and e.doc_index is None
    return e


def main():
    study.design(study.Manual(study.ROOT))
    path = study.OUT / "passage-index-plan.json"
    artifacts.write_once(
        path,
        {
            "frozenDesignSHA256": artifacts.filehash(study.OUT / "design.json"),
            "implementationSHA256": artifacts.filehash(Path(__file__)),
            "scope": "Build the unchanged original 190, 125 and 425 token hybrid indexes. Skip embedding the parsed "
            "unit, section and document indexes, which none of the eight prespecified arms calls. "
            "Their fields are None and cannot return scores. Serving and scoring are unchanged.",
        },
    )
    with patch.object(study, "Engine", passage_engine):
        m = study.Manual(study.ROOT)
        study.retrieve(m)
        study.score(m)


if __name__ == "__main__":
    main()
