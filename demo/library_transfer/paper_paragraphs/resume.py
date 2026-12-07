"""Keep the original reader's diagnostic bundle metadata without building unused vector indexes."""

import argparse
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study

from . import prepare, retrieve


def run(panel):
    key = prepare.OUT / "reader-metadata-amendment.json"
    if not key.exists():
        assert not any(prepare.OUT.glob("*/openings/*.gz"))
    study.write_once(
        key,
        dict(
            initial=study.filehash(prepare.OUT / "reader-lock.json"),
            code=study.filehash(Path(__file__)),
            rule="The original implementation computes "
            "unchanged displacement diagnostics for unindexed bundle boundaries after packing. "
            "Keep all source coordinates accessible while indexing exactly the same five "
            "prespecified physical indexes. No query, source, rank or packet changed.",
        ),
    )

    class IndexedUnits(dict):
        def items(self):
            return ((name, self[name]) for name in ("flat85", "flat190", "flat425", "paragraph", "shifted"))

    build = retrieve.reader.build
    runfile = retrieve.search.runfile

    def replay(file, encoder):
        def aligned(source, bounds):
            return IndexedUnits(build(source, bounds))

        with patch.object(retrieve.reader, "build", aligned):
            return runfile(file, encoder)

    with patch.object(retrieve.search, "runfile", replay):
        retrieve.run(panel)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    run(cli.parse_args().panel)
