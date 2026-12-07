"""Check row-operation coverage on the eight motivating database questions against original values."""

from demo.library_transfer.eval import study
from demo.library_transfer.mixed_operations.reader import OUT, sources

from .service import LibraryServer


def where(column, operator, value):
    return dict(column=column, operator=operator, value=value)


PLANS = {
    "8d5083714143": None,
    "b421ec18ee57": dict(select=[1], filters=[where(4, "gt", 10000000)]),
    "00207ff3a57c": dict(select=[3], distinct=True),
    "faa7c776442f": dict(select=[3], filters=[where(3, "contains", "Is")]),
    "945a5945dda4": dict(
        select=[1],
        filters=[where(4, "gt", 200)],
        order=[dict(column=4, descending=True), dict(column=5, descending=True)],
    ),
    "6cfb84dc39f1": dict(select=[0, 1, 2], filters=[where(1, "lte", 2001), where(2, "gt", 3000)]),
    "2bddb5b29ea8": dict(select=[1], order=[dict(column=2, descending=True)], limit=1),
    "83f8ed35973f": dict(select=[0, 4], anyFilters=[where(4, "lt", 7), where(4, "gt", 9)]),
}


def run():
    audit = {r["id"]: r for r in study.read(OUT / "table-opportunity.json")["rows"]}
    docs = sources("B")
    server = LibraryServer("B", docs, None, None)
    keys = study.read(OUT / "B/table/gold.json")
    rows = []
    for q in study.read(OUT / "B/table/neutral.json"):
        uid = q["id"]
        group = uid.rsplit("-", 1)[1]
        doc = server.docs[keys[uid]["source"]]
        plan = PLANS[group]
        status = "requires grouping by a field" if plan is None else None
        result = {}
        agrees = False
        if plan is not None:
            result = server.call("select_rows", dict(source=doc["id"], revision=doc["revision"], plan=plan))
            assert result.get("citation"), (uid, result)
            if group in {"6cfb84dc39f1", "83f8ed35973f"}:
                actual = [result["matched"]]
            else:
                actual = [r[0] for r in result["values"]]
            desired = keys[uid]["answers"]
            agrees = actual == desired if group == "945a5945dda4" else sorted(actual) == sorted(desired)
            if group == "945a5945dda4":
                assert actual == audit[uid]["naturalOrder"] and not agrees
                status = "verified natural descending order; publisher SQL sorts sales ascending"
            elif group == "faa7c776442f":
                assert not agrees
                status = "literal case-sensitive substring; published LIKE also matches different capitalization"
            else:
                assert agrees
                status = "matches the published result on the original table"
        rows.append(
            dict(
                id=uid,
                question=q["question"],
                source=doc["title"],
                plan=plan,
                status=status,
                publishedResultMatch=agrees,
                frozenScalarDirect=audit[uid]["demonstrated"],
                result=result,
            )
        )
    study.write_once(
        OUT / "row-selection-development.json",
        dict(
            n=len(rows),
            directReleasedMatches=sum(r["publishedResultMatch"] for r in rows),
            plusVerifiedNaturalOrder=sum(r["publishedResultMatch"] or r["id"].endswith("945a5945dda4") for r in rows),
            method=(
                "Known-source developer-specified expressions on the motivating eight questions. "
                "Ranking, planning and answer accuracy are separate."
            ),
            rows=rows,
        ),
    )


if __name__ == "__main__":
    run()
