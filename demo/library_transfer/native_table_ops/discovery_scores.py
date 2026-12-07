"""Separate table discovery from access to the right original and answer generation."""
from collections import defaultdict
from statistics import mean, median
import time

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table
from demo.library_transfer.table_discovery import score as original
from . import discovery, planning, prepare, report


def score_ranks():
    dest = discovery.OUTPUT / discovery.PANEL
    packet = study.read(dest/"ranks.json")
    library = study.read(discovery.INPUT/discovery.PANEL/"documents.json")
    available = {r["document"] for r in library}
    assert len(available) == packet["sourceTables"] == 421
    qs = planning.inventory()
    rows = []
    for ranked in packet["rows"]:
        q = qs[ranked["id"]]
        ranks = {}
        for name, order in ranked["orders"].items():
            assert len(order) == len(available) and set(order) == available
            ranks[name] = order.index(q["document"])+1
        rows.append(dict(id=q["id"], document=q["document"], ranks=ranks, ms=ranked["ms"],
                         panel=q["panel"], cohort=q["cohort"]))
    assert len(rows) == len({r["document"] for r in rows}) == 32
    metrics = {}
    for panel in ("both", "A", "B"):
        for cohort in ("all", "natural", "quantity_wording"):
            sample = [r for r in rows if panel in ("both",r["panel"]) and cohort in ("all",r["cohort"])]
            stats = {}
            for arm in rows[0]["ranks"]:
                values = [r["ranks"][arm] for r in sample]
                stats[arm] = dict(n=len(sample), top1=values.count(1),
                                  top3=sum(v<=3 for v in values), top5=sum(v<=5 for v in values),
                                  medianRank=median(values), medianMs=median(r["ms"][arm] for r in sample)
                                  if arm in sample[0]["ms"] else None, reciprocalRank=mean(1/v for v in values),
                                  pairedVsFlat190=original.compare(sample,arm,"flat190"))
            metrics[f"{panel}/{cohort}"] = stats
    result = dict(questions=32, sourceTables=421, rankings=study.filehash(dest/"ranks.json"), metrics=metrics,
                  rows=rows, resources={k:v for k,v in packet.items() if k != "rows"})
    study.write_once(discovery.OUT/"discovery-scores.json", result)
    summary = ["# Finding the table among all 421 original test tables",
               "The 32 original human questions came from a benchmark that supplies the active table. For this separate search we removed that selection. Each unchanged search method received only the literal question and all 421 original table bodies and titles. The intended source was scored after ranking. File identities remain distinct even when the article names overlap.",
               table(["Locator","Top 1 / 32","Top 3","Top 5","Natural first / 16","Quantity-worded first / 16","Median search ms"],[
                   [arm,m["top1"],m["top3"],m["top5"],metrics["both/natural"][arm]["top1"],
                    metrics["both/quantity_wording"][arm]["top1"],round(m["medianMs"],2) if m["medianMs"] is not None else "unmeasured"]
                   for arm,m in metrics["both/all"].items()]),
               table(["Index","Entries","Vector bytes","Lexical bytes"],[
                   [k,m["windows"],m["vectors"],m["lexicalBytes"]] for k,m in packet["storage"].items()]),
               f"The field index occupied {packet['compressedFieldCoordinates']:,} compressed bytes. The local measurement includes native question embedding and ranking time. All 32 intended tables were distinct, and their byte hashes matched the originals used by the answer models. First-three and first-five counts describe options a person could inspect. No model selected among them.",
               "[Complete ranked source receipts](rankings/421/ranks.json) · [Locked input and algorithm hashes](input/selection-lock.json)"]
    (discovery.OUT/"discovery.md").write_text("\n\n".join(summary)+"\n")
    return result


def join(ranks):
    lookup = {r["id"]:r["ranks"] for r in ranks["rows"]}
    by = defaultdict(list)
    for r in report.load():
        for method, position in lookup[r["id"]].items():
            for tier in ("both", r["tier"]):
                for panel in ("both",r["panel"]):
                    by[method,panel,tier,r["cap"],r["arm"]].append((position,r))
    groups = {}
    for key, values in by.items():
        correct_source = [r for pos,r in values if pos == 1]
        groups["/".join(map(str,key))] = dict(
            n=len(values), rightTable=len(correct_source), wrongTableUnobserved=len(values)-len(correct_source),
            matchedKeyOnRightTable=sum(r["exact"] for r in correct_source),
            supportedOnRightTable=sum(r["supported"] for r in correct_source),
            knownTableExact=sum(r["exact"] for _,r in values), knownTableSupported=sum(r["supported"] for _,r in values))
    output = dict(discovery=study.filehash(discovery.OUT/"discovery-scores.json"), groups=groups,
                  native=study.filehash(prepare.OUT/"final-grades.json"))
    study.write_once(discovery.OUT/"joint.json",output)
    lines = ["# A correct table first, then a supported answer",
             "The source-identity endpoint requires the locator to return the publisher's intended table first and the same native answering tier to give a supported answer from that table. A wrong first table is a failed source-identity match. The native model's hypothetical answer on that wrong table remains unobserved. This pairs an actual ranked file with a separately graded answer on the correct file. It is not a fresh native run on wrong documents. Both tiers and all 32 questions remain in each pooled denominator.",
             table(["Source locator","Cap","Answer path","Right file / 64","Exact on right file","Supported on right file","Supported with file supplied","Wrong-file answers unobserved"],[
                 [method,cap,arm,r["rightTable"],r["matchedKeyOnRightTable"],r["supportedOnRightTable"],r["knownTableSupported"],r["wrongTableUnobserved"]]
                 for method in ("flat190","flat425","linkedFields","schema") for cap in (160,900) for arm in report.ARMS
                 for r in [groups[f"{method}/both/both/{cap}/{arm}"]]]),
             "[All seven locators, both tiers and source panels](joint.json) · [Discovery accuracy across all tables](discovery.md) · [Complete known-table answer evaluation](../reports/32-supported.md)"]
    (discovery.OUT/"joint.md").write_text("\n\n".join(lines)+"\n")


if __name__ == "__main__":
    while not (discovery.OUTPUT/discovery.PANEL/"ranks.json").exists():
        time.sleep(15)
    ranking = score_ranks()
    while not (prepare.OUT/"final-grades.json").exists():
        time.sleep(20)
    join(ranking)
