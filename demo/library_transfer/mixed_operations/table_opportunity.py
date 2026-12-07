"""Audit whether a single offered calculation can deliver each reserved table answer."""

import hashlib
from collections import Counter
from zipfile import ZipFile

from lxml import html

from demo.library_transfer.eval import study
from demo.library_transfer.verified_table_ops import select

from . import calculate
from .reader import OUT


def condition(column, operator, value):
    return dict(column=column, operator=operator, value=value)


# Selected from the natural question, menu and original rows during the independent capability audit.
# These expressions and annotations are never served to a searcher, planner, respondent or primary grader.
AUDIT = {
    "90ca81b3601d": (dict(op="last", column=1), "The eight original rows are in date order."),
    "1cb42af41a53": (
        None,
        "The two named people are in the lieutenant-governor Name column. The Governor column names different people.",
    ),
    "034739b585aa": (
        None,
        "The answer needs the union of two named regions. The available filters on a sum are conjunctive.",
    ),
    "a6e90bf28514": (dict(op="argmin", column=0, orderBy=6), "Return the year in the row with fewest laps."),
    "c4e30ee25007": (
        dict(op="countRows", filters=[condition(3, "eq", "Battlecat")]),
        "All matching producer cells credit Battlecat alone.",
    ),
    "c5ee223ab9d7": (
        None,
        "The original HTML includes a photo column whose entries were removed during conversion to TSV.",
    ),
    "6bd24528d40e": (dict(op="countDistinct", column=2), "Count distinct entries in the original label column."),
    "313c173b7218": (
        dict(op="countRows", filters=[condition(5, "contains", "W")]),
        "Every score starts W or L. Only winning scores in this table contain W.",
    ),
    "8d5083714143": (None, "The result requires counting each state and returning the state with the greatest count."),
    "b421ec18ee57": (None, "The result requires returning multiple city names selected by a population predicate."),
    "00207ff3a57c": (None, "Count distinct can give the number of names. The question asks to list the names."),
    "faa7c776442f": (None, "The result requires substring filtering and returning a list of matching song names."),
    "945a5945dda4": (
        None,
        "The natural question requests a list sorted by descending sales and profits. "
        "The reference SQL orders sales ascending.",
    ),
    "6cfb84dc39f1": (
        dict(op="countRows", filters=[condition(1, "lte", "2001"), condition(2, "gt", "3000")]),
        "Both predicates and the row count are available.",
    ),
    "2bddb5b29ea8": (
        None,
        "The SQLite reader can give the maximum area. The requested value is the name attached to that row.",
    ),
    "83f8ed35973f": (
        None,
        "The count spans two disjoint ranges. This SQLite reader supports only an AND of predicates.",
    ),
}


def photo_check(source):
    member = select.PREFIX + source["origin"]["member"].removesuffix(".tsv") + ".html"
    with ZipFile(select.ZIP) as archive:
        raw = archive.read(member)
    root = html.fromstring(raw.decode("utf-8"))
    tables = [t for t in root.xpath("//table") if "Kikkawa Motoharu" in t.text_content()]
    assert len(tables) == 1
    rows = tables[0].xpath("./tr|./tbody/tr|./thead/tr")
    columns = [" ".join(c.text_content().split()) for c in rows[0].xpath("./td|./th")]
    image_col = next(i for i, c in enumerate(columns) if c.casefold() in {"image", "images"})
    originals = []
    for row in rows[1:]:
        cells = row.xpath("./td|./th")
        originals.append(
            dict(site=" ".join(cells[0].text_content().split()), images=len(cells[image_col].xpath(".//img")))
        )
    assert len(originals) == len(source["rows"]) and sum(r["images"] == 0 for r in originals) == 3
    assert columns[image_col] not in source["columns"]
    return dict(member=member, sha256=hashlib.sha256(raw).hexdigest(), header=columns[image_col], rows=originals)


def run():
    hit = {r["id"]: r for r in study.read(OUT / "hybrid-reach.json")["rows"]}
    rows = []
    for panel in "AB":
        base = OUT / panel / "table"
        key = study.read(base / "gold.json")
        docs = {t["id"]: t for t in study.read(base / "sources.json")}
        for q in study.read(base / "neutral.json"):
            uid = q["id"]
            suffix = uid.rsplit("-", 1)[1]
            plan, note = AUDIT[suffix]
            orig = docs[key[uid]["source"]]
            receipt = {}
            if plan is not None:
                displayed, proof = calculate.execute(orig, plan)
                assert calculate.verify(orig, proof) and list(map(str, proof["answer"])) == list(
                    map(str, key[uid]["answers"])
                )
                receipt = dict(expression=plan, result=proof["answer"], sourceProof=proof["id"], text=displayed)
            if suffix == "c5ee223ab9d7":
                receipt["originalHTML"] = photo_check(orig)
            if suffix == "945a5945dda4":
                selected = [r for r in orig["rows"] if r[4] > 200]
                sorted_names = [r[1] for r in sorted(selected, key=lambda r: (r[4], r[5]), reverse=True)]
                assert sorted_names != key[uid]["answers"]
                receipt.update(
                    naturalOrder=sorted_names, releasedOrder=key[uid]["answers"], releasedSQL=key[uid]["sql"]
                )
            rows.append(
                dict(
                    id=uid,
                    question=q["question"],
                    source=orig["id"],
                    sourceRevision=orig["revision"],
                    panel=panel,
                    targetReachable=hit[uid]["targetTopThree"],
                    wholeTargetOffered=hit[uid]["wholeTargetAffordable"],
                    demonstrated=plan is not None,
                    note=note,
                    **receipt,
                )
            )
    assert len(rows) == len(AUDIT) == len({r["id"] for r in rows})
    counts = Counter((r["targetReachable"], r["demonstrated"]) for r in rows)
    study.write_once(
        OUT / "table-opportunity.json",
        dict(
            method=(
                "Manual question-to-single-operation assessment; every positive expression executed twice against "
                "original files. No model answers or primary grades used."
            ),
            n=len(rows),
            reachable=sum(r["targetReachable"] for r in rows),
            demonstrated=sum(r["demonstrated"] for r in rows),
            reachableAndDemonstrated=counts[True, True],
            rows=rows,
        ),
    )


if __name__ == "__main__":
    run()
