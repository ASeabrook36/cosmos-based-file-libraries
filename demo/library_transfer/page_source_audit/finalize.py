"""Combine blinded OCR-only decisions and the independently selected primary-image checks."""

from collections import Counter

from .audit import HERE, OUT, read, records, save, sha


def main():
    source = records()
    literal = {r["id"]: r for r in read(OUT / "literal-source-check.json")["rows"]}
    visual = {r["id"]: r for r in read(OUT / "visual-prospective.json")["rows"]}
    extra = read(HERE / "image-observations.json")
    all_rows = []
    family = {}
    for p in ["A", "B"]:
        formats = {r["id"]: r for r in read(OUT / (p + "-layouts.json"))["rows"]}
        assessed = {r["id"]: r for r in read(OUT / (p + "-ocr.json"))["rows"]}
        rows = []
        for (panel, qid), q in source.items():
            if p != panel:
                continue
            ocr = assessed[qid]
            review = extra.get(qid, visual.get(qid))
            if not literal[qid]["anyNormalizedOccurrence"] or ocr["classification"] != "explicit":
                assert review is not None, qid
            item = dict(
                panel=p,
                id=qid,
                document=q["page"],
                layout=formats[qid]["classification"],
                ocrOnly=ocr["classification"],
                anyLiteral=literal[qid]["anyNormalizedOccurrence"],
                finalSourceStatus=ocr["classification"],
                visualSelection=None,
            )
            if review is not None:
                im = read(OUT / "images" / (qid + ".json"))
                assert sha((OUT / "images" / (qid + ".png")).read_bytes()) == im["sha256"]
                item.update(
                    visualSelection="prospective" if qid in visual else "targeted",
                    finalSourceStatus=review.get("classification", review.get("sourceSupport")),
                    visualLayout=review.get("visualLayout"),
                    visualSHA256=im["sha256"],
                    originalImage=im["originalImage"],
                    ocrLineIDs=review["ocrLineIDs"],
                    rationale=review.get("rationale", review.get("visualRationale")),
                )
            rows.append(item)
        family[p] = dict(
            n=len(rows),
            layout=Counter(x["layout"] for x in rows),
            final=Counter(x["finalSourceStatus"] for x in rows),
            visualSelections=Counter(x["visualSelection"] or "uninspected" for x in rows),
        )
        all_rows.extend(rows)
    assert len(all_rows) == 96 and set(extra) <= set(r["id"] for r in all_rows)
    save(
        OUT / "audit.json",
        dict(
            denominator=96,
            summary=family,
            protocolSHA256=sha((HERE / "protocol.md").read_bytes()),
            decisionCodeSHA256=sha((HERE / "audit.py").read_bytes()),
            visualNotesSHA256=sha((HERE / "image-observations.json").read_bytes()),
            guide="The status for visually unexamined pages is the full-OCR review. "
            "The 10 preselected images and every remaining questionable or missing literal were inspected separately. "
            "The 96-item denominator is fixed; these are source evidence checks, not recall or answer outcomes.",
            rows=all_rows,
        ),
    )
    print(family)


if __name__ == "__main__":
    main()
