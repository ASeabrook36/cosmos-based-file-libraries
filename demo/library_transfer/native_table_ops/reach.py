"""Describe selective operation reach in the complete original test release, without reading answer values."""
import csv
import io
import zipfile
from collections import defaultdict
from statistics import mean

import numpy as np
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops import select
from . import prepare, routing


def run():
    used = set()
    for panel in "AB":
        used.update(d["context"] for d in study.read(prepare.OUT/panel/"documents.json"))
        used.update(d["releaseContext"] for d in study.read(select.OUT/panel/"documents.json"))
    docs = {}
    rows = []
    with zipfile.ZipFile(select.ZIP) as archive:
        with archive.open(select.PREFIX + "data/pristine-unseen-tables.tsv") as raw:
            for item in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"), delimiter="\t"):
                name, question = item["context"], item["utterance"]
                if name not in docs:
                    body = archive.read(select.PREFIX + name.removesuffix("csv") + "tsv").decode()
                    doc = prepare.order("source", name)[:16]
                    card = Packet(Source(body), doc, 0).card(0, len(body))
                    docs[name] = tokens(card)
                rows.append((name, bool(select.QUANTITY.search(question))))
    assert len(docs) == 421 and len(rows) == 4344 and len(used) == 176
    stats = {}
    for population, sample in (("all", rows), ("outside 176 study tables", [r for r in rows if r[0] not in used])):
        source_groups = defaultdict(list)
        for doc, worded in sample:
            source_groups[doc].append(worded)
        for cap in (160, 900, 5000):
            per_source = [sum(q and docs[doc] > cap for q in questions) / len(questions)
                          for doc, questions in source_groups.items()]
            stats[f"{population}/{cap}"] = dict(
                n=len(sample), tables=len(source_groups), quantityWorded=sum(q for _, q in sample),
                fittingTables=sum(docs[doc] <= cap for doc in source_groups),
                fittingCases=sum(docs[doc] <= cap for doc, _ in sample),
                wouldRequestOperation=sum(q and docs[doc] > cap for doc, q in sample),
                equalTableWeightPercent=round(100 * mean(per_source), 2),
                tableTokenQuartiles=[float(v) for v in np.quantile([docs[k] for k in source_groups], [.25, .5, .75])])
    root = routing.OUT
    study.write_once(root/"benchmark-reach.json", dict(
        release=select.COMMIT, neutralFields=["context", "utterance"], rule=study.filehash(root/"lock.json"), results=stats))
    lines = ["# How often the rule would request computation on the original human table questions",
             "The complete public test release contains 4,344 original questions about 421 named Wikipedia tables. The calculation uses only the human question and the token length of the complete original source plus a line citation. Its frequency estimates apply to this table-question benchmark. The 5,000-token row gives an additional descriptive serving budget.",
             table(["Population","Cap","All questions","Tables","Tables fitting","Quantity-worded","Would request tool","Share of questions","Mean share per table"],
                   [[group, cap, r["n"], r["tables"], r["fittingTables"],r["quantityWorded"],r["wouldRequestOperation"],
                     f"{100*r['wouldRequestOperation']/r['n']:.1f}%",f"{r['equalTableWeightPercent']:.1f}%"]
                    for k,r in stats.items() for group,cap in [k.split("/")]]),
             "The benchmark is conditioned on a known table. It includes straightforward lookups, calculations, and requests outside the supported operation set. The wording rule can miss genuine comparisons and can call the tool for a value available in a single cell. Tool reach counts neither correct plans nor answer improvements. [Public release](https://github.com/ppasupat/WikiTableQuestions)"]
    (root/"benchmark-reach.md").write_text("\n\n".join(lines)+"\n")


if __name__ == "__main__":
    run()
