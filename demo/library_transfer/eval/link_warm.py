"""Repeat the registered warm packet timings while measuring the extra source-title index build separately."""

import argparse
import time
from unittest.mock import patch

import study
import warm

from demo.library_transfer.reader import Engine
from demo.library_transfer.title_links.reader import Links


def main():
    cli = argparse.ArgumentParser(add_help=False)
    cli.add_argument("--stage", required=True)
    opts, _ = cli.parse_known_args()
    out = study.root_for(opts.stage)
    design, _ = study.verify_seal(out)
    assert set(design["arms"]) == {"flat", "nearby", "linked", "named"}
    assert not (out / "warm-timings.json").exists()
    build = {}

    class TimedLibrary:
        def __init__(self, corpus, enc, extra_records):
            assert not extra_records
            t = time.perf_counter()
            self.base = Engine(corpus, enc)
            n = enc.inferred
            build["baseSeconds"] = time.perf_counter() - t
            t = time.perf_counter()
            self.links = Links(self.base)
            build.update(
                extraLinkSeconds=time.perf_counter() - t,
                baseEmbeddings=n,
                extraLinkEmbeddings=enc.inferred - n,
                titleMentions=len(self.links.edges),
                documents=len(self.base.lines),
            )

        def packet(self, question, arm, budget):
            if arm in {"named", "linked"}:
                return self.links.packet(question, arm, budget)
            return self.base.packet(question, arm, budget)

        def close(self):
            self.links.close()
            self.base.close()

    with patch.object(warm, "Engine", TimedLibrary):
        warm.main()
    study.write_once(
        out / "link-build-timing.json",
        dict(
            **build,
            freezeSHA256=study.filehash(out / "freeze.json"),
            warmRunSHA256=study.filehash(out / "warm-timings.json"),
            conditions="Fresh local vector cache and one serial constructor per index, on a shared host.",
        ),
    )
    print(build)


if __name__ == "__main__":
    main()
