"""Classify scanned-page question relationships separately from the distance between OCR lines."""

from collections import Counter

from .census import BASE, OUT, Documents, read, save
from .core import Geometry

GROUPS = {
    "table_row_or_column": {
        "A": "V10292 V3204 V365 V52289 V56399 V59564 V59975 V62504 V63241 V63858 V64405 V64490 V65199",
        "B": "V29764 V37463 V53964 V55248 V64916",
    },
    "form_field_or_letter_metadata": {
        "A": "V18964 V19069 V25729 V30798 V45422 V47797 V60739 V63147 V6781 V6866 V8125",
        "B": "V16609 V30361 V31025 V4746 V4932 V4957 V50261 V5412 V55466 V56446 V5648 V59996 V61244 V62995",
    },
    "list_entry_or_order": {"A": "V18521 V3847 V62649", "B": "V37356 V57260 V58835 V61269 V65398"},
    "heading_footer_or_position": {
        "A": "V16450 V2193 V24492 V50319 V50517 V54916 V56615 V56619 V58570 V5960 V64331 V64705 V64897",
        "B": "V15189 V43064 V47373 V476 V49146 V5439 V59636 V62091 V63133",
    },
    "graphic_or_diagram_relationship": {"A": "V58893 V63203", "B": "V47815 V50844 V5392 V56359 V56410"},
    "ordinary_prose": {
        "A": "V16981 V22080 V53842 V55084 V60073 V826",
        "B": "V2006 V46274 V47633 V51233 V55190 V59603 V60047 V6064 V8560 V887",
    },
}


def run():
    audit = BASE / "scan-source-audit"
    source = {r["id"]: r for r in read(audit / "audit.json")["rows"]}
    res = []
    for p in ("A", "B"):
        raw = {r["id"]: r for r in read(audit / (p + "-ocr.json"))["rows"]}
        root = BASE / "scans" / p
        docs = Documents(root / "corpus")
        g = Geometry(docs.texts)
        schema = {qid: k for k, ps in GROUPS.items() for qid in ps[p].split()}
        assert set(raw) == set(schema) and sum(len(ps[p].split()) for ps in GROUPS.values()) == 48
        for qid, r in raw.items():
            checked = source[qid]
            physical = schema[qid]
            ns = checked.get("ocrLineIDs", r["lines"])
            ls = [docs.span(dict(document=r["document"], start_line=i + 1, end_line=i + 1)) for i in sorted(set(ns))]
            result = g.analyze([[ls]]) if ls else dict(geometry="unknown")
            usable = checked["finalSourceStatus"] in {"explicit", "recoverable_ocr"}
            res.append(
                dict(
                    panel="Scan-" + p,
                    id=qid,
                    relationship=physical,
                    fullPageLayout=checked["layout"],
                    sourceStatus=checked["finalSourceStatus"],
                    visualSelection=checked["visualSelection"],
                    representativeOCRLines=ns,
                    reviewedLineWidth=result.get("shortestKnownSingleWindow"),
                    remainingOCRGeometry=result["geometry"] if usable else "untrustworthy_ocr",
                    sourceDocument=r["document"],
                    rationaleSource="scan-source-audit/" + p + "-ocr.json",
                )
            )
    save(OUT / "scan-rows.json", res)
    print(Counter(r["relationship"] for r in res), Counter(r["remainingOCRGeometry"] for r in res))


if __name__ == "__main__":
    run()
