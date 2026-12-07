"""Check ordinary narrow passage indexes against government sections without changing the primary holdout."""

from collections import defaultdict
from statistics import mean

import numpy as np

from demo.library_transfer.eval import doc2dial_sections as trial
from demo.library_transfer.eval import study
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid


class ShortIndex:
    def __init__(self, docs, encoder):
        base = self.base = reader.Library.__new__(reader.Library)
        base.docs = {k: reader.Source(k, v) for k, v in docs.items()}
        self.views = {}
        for width in (125, 190, 500):
            spans = [s for d in base.docs.values() for s in d.windows(d.root, width)]
            self.views[width] = (spans, Hybrid([s.doc + "\n" + docs[s.doc][s.lo : s.hi] for s in spans], encoder))

    def packets(self, query, vector):
        rankings = {}
        for width, (_, ix) in self.views.items():
            scores = ix.scores(query, vector)
            rankings[width] = (np.argsort(-scores, kind="stable").tolist(), scores)
        fine = defaultdict(list)
        large = self.views[500][0]
        for i in rankings[500][0]:
            fine[large[i].doc].append(large[i])
        for width in (125, 190):
            spans = self.views[width][0]
            self.base.units = {"fixed500": spans}
            rr, scores = rankings[width]
            for near in (False, True):
                arm = ("near" if near else "fixed") + str(width)
                for cap in trial.CAPS:
                    row = self.base.packet(
                        "near500" if near else "fixed500",
                        cap,
                        {"fixed500": rr},
                        {"fixed500": scores},
                        fine,
                        {"fixed500": 0.0},
                    )
                    yield arm, cap, row

    def close(self):
        for _, index in self.views.values():
            index.db.close()


def run():
    for panel in ("A", "B"):
        dest = trial.OUT / panel
        docs = {k: (dest / "corpus" / k).read_text() for k in study.read(dest / "files.json")}
        proofs = {p["id"]: p for p in study.read(dest / "proof.json")}
        rows = []
        by = defaultdict(list)
        with DenseEncoder("/private/tmp/library-gov-section-transfer.sqlite") as enc:
            full = ShortIndex(docs, enc)
            try:
                for q in study.read(dest / "gold.json"):
                    doc = q["sourceDocument"]
                    scoped = ShortIndex({doc: docs[doc]}, enc)
                    vec = enc.encode([q["question"]], cache=False)[0]
                    p = proofs[q["id"]]
                    try:
                        for scope, ix in [("file", scoped), ("library", full)]:
                            for arm, cap, opened in ix.packets(q["question"], vec):
                                shown = [(a, b) for name, a, b in opened["ranges"] if name == doc]
                                row = dict(
                                    id=q["id"],
                                    scope=scope,
                                    arm=arm,
                                    cap=cap,
                                    ranges=opened["ranges"],
                                    tokens=opened["tokens"],
                                    solution=trial.contains(p["solution"], shown),
                                    solutionAndCondition=trial.contains(p["solution"] + p["condition"], shown),
                                )
                                rows.append(row)
                                by[scope, arm, cap].append(row)
                    finally:
                        scoped.close()
            finally:
                full.close()
        summaries = [
            dict(
                scope=s,
                arm=a,
                cap=c,
                n=len(ns),
                solution=sum(int(x["solution"]) for x in ns),
                meanTokens=mean(x["tokens"] for x in ns),
            )
            for (s, a, c), ns in sorted(by.items())
        ]
        study.write_once(
            dest / "short-controls.json",
            dict(protocol=study.filehash(trial.OUT / "short-control-protocol.json"), summary=summaries, rows=rows),
        )
        print(panel, "short controls complete", flush=True)


if __name__ == "__main__":
    run()
