"""Offline image-column census on the original WikiTableQuestions pristine unseen split."""

import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from lxml import html


COMMIT = "7d455a5a707b96341ef72aff9428749d443d8aa9"
PREFIX = f"WikiTableQuestions-{COMMIT}/"
ARCHIVE = Path("/private/tmp/library-public-bench/wtq-original.zip")
OUT = Path("records/library-transfer-20261206/wtq-native-images")
PHOTO = re.compile(r"\b(?:photos?|photographs?|photographed|pictures?|pictured|images?|imagery)\b", re.I)
SYMBOL = re.compile(r"\b(?:flags?|portraits?|logos?|icons?|illustrations?|drawings?|symbols?)\b", re.I)
MEDIA_HEADER = re.compile(r"\b(?:photos?|photographs?|pictures?|images?|portraits?|illustrations?)\b", re.I)
PLACEHOLDER = re.compile(r"no[ _-]?(?:photo|image|picture)|image[ _-]?missing|placeholder|replace[ _-]?this", re.I)
SOURCE = re.compile(r"^(?:https?:)?//", re.I)


def norm(s):
    return " ".join(unicodedata.normalize("NFC", s).replace("\ufeff", "").split())


def original_text(element, clean):
    tag = element.tag
    if not isinstance(tag, str) or tag in {"script", "style", "noscript", "img"}:
        return ""
    if clean and ("reference" in element.get("class", "").split()
                  or "display:none" in element.get("style", "").lower().replace(" ", "")):
        return ""
    text = element.text or ""
    for child in element:
        text += original_text(child, clean) + (child.tail or "")
    return " " + text + " " if tag in {"br", "p", "div", "li"} else text


def variants(cell):
    return {norm(original_text(cell, clean)) for clean in (False, True)}


def media(cell):
    return [image for image in cell.iter("img") if SOURCE.match(image.get("src", ""))]


def inspect_table(original, text_export):
    table = html.fromstring(original.decode("utf-8"), parser=html.HTMLParser(no_network=True))
    if table.tag != "table" or table.xpath(".//table"):
        return {"status": "nestedOrNonTable"}
    trs = table.xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr")
    cells = [r.xpath("./td|./th") for r in trs]
    tsv = [[norm(x.replace(r"\n", "\n").replace(r"\p", "|")) for x in row]
           for row in csv.reader(io.StringIO(text_export.decode()), delimiter="\t", quoting=csv.QUOTE_NONE)]
    if not cells or not tsv or not cells[0] or not tsv[0]:
        return {"status": "empty"}
    if not all(c.tag == "th" for c in cells[0]):
        return {"status": "firstRowNotNativeHeaders"}
    if any(c.get(attr, "1").strip() not in {"1", ""} for row in cells for c in row for attr in ("colspan", "rowspan")):
        return {"status": "mergedCellsOrHeaders"}
    if len(cells) != len(tsv) or len(cells) < 2:
        return {"status": "physicalRowCountDifferent"}
    if any(len(row) != len(cells[0]) for row in cells) or any(len(row) != len(tsv[0]) for row in tsv):
        return {"status": "raggedRows"}
    if any(all(c.tag == "th" for c in row) for row in cells[1:]):
        return {"status": "multipleHeaderRows"}
    names = [variants(c) for c in cells[0]]
    # Require a unique order-preserving mapping even when some native headers are repeated.
    earliest, latest = [], []
    pos = -1
    for value in tsv[0]:
        pos = next((i for i in range(pos + 1, len(names)) if value in names[i]), len(names))
        if pos == len(names):
            return {"status": "headerMismatch"}
        earliest.append(pos)
    pos = len(names)
    for value in reversed(tsv[0]):
        pos = next(i for i in range(pos - 1, -1, -1) if value in names[i])
        latest.append(pos)
    if earliest != latest[::-1]:
        return {"status": "ambiguousHeaderAlignment"}
    # Only use columns whose TSV values agree in *every* original row to identify rows.
    anchors = [i for i, col in enumerate(earliest)
               if all(record[i] in variants(row[col]) for record, row in zip(tsv[1:], cells[1:]))]
    keys = [tuple(r[i] for i in anchors) for r in tsv[1:]]
    if len(set(keys)) != len(keys) or not all(any(k) for k in keys):
        return {"status": "noUniqueFullColumnRowIdentity"}
    dropped = []
    for col, header in enumerate(cells[0]):
        if col in earliest:
            continue
        images = [media(row[col]) for row in cells[1:]]
        header_text = norm(original_text(header, clean=True))
        dropped.append({
            "htmlColumnOneBased": col + 1, "header": header_text,
            "imageNamedHeader": bool(MEDIA_HEADER.search(header_text)),
            "rowsContainingImages": sum(bool(im) for im in images),
            "imageElements": sum(map(len, images)),
            "suspectedPlaceholderRows": sum(any(PLACEHOLDER.search((im.get("alt") or "") + " " + im.get("src"))
                                                for im in row) for row in images),
        })
    return {"status": "verified", "dataRows": len(keys), "htmlColumns": len(names), "tsvColumns": len(earliest),
            "rowIdentityTSVColumnsOneBased": [i + 1 for i in anchors], "droppedColumns": dropped}


def tally(documents, counts):
    statuses = Counter(doc["status"] for doc in documents.values())
    def summary(predicate):
        contexts = [name for name, doc in documents.items() if predicate(doc)]
        return {"tables": len(contexts), "questions": sum(counts[name] for name in contexts)}
    def lost(doc):
        return [c for c in doc.get("droppedColumns", []) if c["imageElements"]]
    return {
        "status": dict(sorted(statuses.items())),
        "verified": summary(lambda d: d["status"] == "verified"),
        "anyNativeColumnDropped": summary(lambda d: bool(d.get("droppedColumns"))),
        "droppedColumnWithImageElements": summary(lambda d: bool(lost(d))),
        "droppedImageNamedColumnWithImageElements": summary(lambda d: any(c["imageNamedHeader"] for c in lost(d))),
        "droppedImageNamedColumnWithVaryingPresence": summary(
            lambda d: any(c["imageNamedHeader"] and 0 < c["rowsContainingImages"] < d["dataRows"] for c in lost(d))),
        "droppedColumnsWithImages": sum(len(lost(d)) for d in documents.values()),
        "suspectedPlaceholderRowsAcrossDroppedColumns": sum(c["suspectedPlaceholderRows"] for d in documents.values()
                                                           for c in lost(d)),
    }


def run():
    with zipfile.ZipFile(ARCHIVE) as z:
        raw = z.read(PREFIX + "data/pristine-unseen-tables.tsv")
        qs = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
        counts = Counter(q["context"] for q in qs)
        assert (len(qs), len(counts)) == (4344, 421)
        documents = {}
        for name in sorted(counts):
            stem = PREFIX + name.removesuffix(".csv")
            original, tsv = z.read(stem + ".html"), z.read(stem + ".tsv")
            doc = inspect_table(original, tsv)
            doc.update(htmlSHA256=hashlib.sha256(original).hexdigest(), tsvSHA256=hashlib.sha256(tsv).hexdigest())
            documents[name] = doc
    wordings = [{"id": q["id"], "context": q["context"], "question": q["utterance"],
                 "rule": "photo" if PHOTO.search(q["utterance"]) else "symbol"}
                for q in qs if PHOTO.search(q["utterance"]) or SYMBOL.search(q["utterance"])]
    result = {"release": COMMIT, "questions": len(qs), "contexts": len(counts), "summary": tally(documents, counts),
              "questionSplitSHA256": hashlib.sha256(raw).hexdigest(), "wordings": wordings, "documents": documents}
    OUT.mkdir(exist_ok=True)
    (OUT / "source-census.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    run()
