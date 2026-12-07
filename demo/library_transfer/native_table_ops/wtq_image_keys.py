"""Independent DOM occupancy check for the five explicitly worded presence questions."""

import csv
import io
import json
import re
import zipfile
from html.parser import HTMLParser

from .wtq_images import ARCHIVE, OUT, PREFIX, PHOTO, SYMBOL


class Rows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in {"td", "th"}:
            self.cell = {"words": [], "images": []}
            self.rows[-1].append(self.cell)
        elif tag == "img" and self.cell is not None:
            src = dict(attrs).get("src", "")
            if re.match(r"^(?:https?:)?//", src, re.I):
                self.cell["images"].append(src)

    def handle_endtag(self, tag):
        if tag in {"td", "th"}:
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["words"].append(data)


CATEGORY = {
    "presence-count": ["nu-63", "nu-996", "nu-1788", "nu-3092"],
    "presence-list": ["nu-2424"],
    "award-name": ["nu-1056", "nu-1263", "nu-2433"],
    "depiction-described-by-ordinary-text": ["nu-1238", "nu-3090"],
    "flag-identity-from-authored-image-filename": ["nu-382", "nu-3272"],
    "requires-inspecting-depicted-object": ["nu-458"],
    "ordinary-text-symbol-or-title": ["nu-1262", "nu-2219", "nu-2979"],
}


def run():
    verified = json.loads((OUT / "source-census.json").read_bytes())["documents"]
    ids = {qid: k for k, group in CATEGORY.items() for qid in group}
    counts_for = {"nu-63": "present", "nu-996": "absent", "nu-1788": "present", "nu-3092": "absent"}
    report = []
    with zipfile.ZipFile(ARCHIVE) as archive:
        raw = archive.read(PREFIX + "data/pristine-unseen-tables.tsv").decode()
        for row in csv.DictReader(io.StringIO(raw), delimiter="\t"):
            q = row["id"]
            if not (PHOTO.search(row["utterance"]) or SYMBOL.search(row["utterance"])):
                continue
            result = {"id": q, "classification": ids[q], "context": row["context"]}
            if ids[q].startswith("presence") or q in {"nu-382", "nu-3272"}:
                parser = Rows()
                parser.feed(archive.read(PREFIX + row["context"][:-3] + "html").decode())
                if ids[q].startswith("presence"):
                    doc = verified[row["context"]]
                    assert doc["status"] == "verified"
                    image_col, = [i for i, col in enumerate(parser.rows[0])
                                  if "".join(col["words"]).strip().lower() in {"photo", "image"}]
                    data = parser.rows[1:]
                    missing = [i for i, cells in enumerate(data) if not cells[image_col]["images"]]
                    corroboration, = [d for d in doc["droppedColumns"] if d["htmlColumnOneBased"] == image_col + 1]
                    assert corroboration["rowsContainingImages"] == len(data) - len(missing)
                    result["originalDataRows"] = len(data)
                    result["originalRowsWithoutImageOneBased"] = [i + 1 for i in missing]
                    if q in counts_for:
                        answer = len(missing) if counts_for[q] == "absent" else len(data) - len(missing)
                        values = [str(answer)]
                    else:
                        name_col, = [i for i, col in enumerate(parser.rows[0]) if "Name on the Register" in "".join(col["words"])]
                        values = ["".join(data[i][name_col]["words"]).strip() for i in missing]
                else:
                    filename = "flag_of_" + ("germany" if q == "nu-382" else "scotland") + ".svg"
                    values = [str(sum(filename in url.lower() for cells in parser.rows[1:]
                                      for cell in cells for url in cell["images"]))]
                gold = row["targetValue"].split("|")
                result.update(reconstructedValues=values, publisherValues=gold, exactSetMatch=set(values) == set(gold))
            report.append(result)
    assert len(report) == len(ids)
    (OUT / "question-audit.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print({r["id"]: r.get("exactSetMatch") for r in report if "exactSetMatch" in r})


if __name__ == "__main__":
    run()
