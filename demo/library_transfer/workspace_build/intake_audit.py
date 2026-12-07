"""Independently reopen atom locations against the sealed native file; never inspect a query."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import tempfile
import zipfile
from collections import Counter
from datetime import date, time
from pathlib import Path

import openpyxl
from lxml import etree

from . import intake


def verify_file(raw_path, payload):
    orig = raw_path.read_bytes()
    assert hashlib.sha256(orig).hexdigest() == payload["revision"]
    native = orig
    if payload["method"].startswith("libreoffice-to-"):
        with tempfile.TemporaryDirectory() as tmp:
            native = intake.converted(raw_path, payload["method"].split("-")[-1], Path(tmp))
    kinds = Counter()
    text = rows = archive = cache = formula = None
    parts = {}
    seen = set()
    witnesses = []
    for atom in payload["atoms"]:
        a = atom["location"]
        kind = a["type"]
        assert set(atom["context"]) <= seen and atom["id"] not in seen
        seen.add(atom["id"])
        if kind in ("text", "json", "csv") and text is None:
            text = intake.decode(native)
        if kind == "text":
            actual = text[a["start"] : a["end"]]
            assert a["line"] == text.count("\n", 0, a["start"]) + 1
        elif kind == "json":
            raw_token = text[a["start"] : a["end"]]
            actual = json.loads(raw_token) if raw_token.startswith('"') else raw_token
        elif kind == "csv":
            if rows is None:
                rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=a["delimiter"]))
            actual = rows[a["row"] - 1][a["column"] - 1]
        elif kind in ("sheet", "cell"):
            if formula is None:
                formula = openpyxl.load_workbook(io.BytesIO(native), data_only=False)
                cache = openpyxl.load_workbook(io.BytesIO(native), data_only=True)
            if kind == "sheet":
                actual = formula[a["sheet"]].title
            else:
                w = cache if a["cached"] else formula
                cell = w[a["sheet"]].cell(a["row"], a["column"])
                assert cell.coordinate == a["cell"] and cell.number_format == a["numberFormat"]
                val = cell.value
                actual = (
                    val.isoformat() if isinstance(val, (date, time)) else str(val.text if hasattr(val, "text") else val)
                )
        elif kind in ("word", "graphicText", "slide"):
            if not archive:
                archive = zipfile.ZipFile(io.BytesIO(native))
            part = a["part"]
            if part not in parts:
                root = etree.fromstring(
                    archive.read(part), parser=etree.XMLParser(no_network=True, resolve_entities=False)
                )
                if kind == "word":
                    parts[part] = root.xpath("//w:p", namespaces={"w": intake.WORD})
                elif kind == "slide":
                    parts[part] = root.xpath("//a:p", namespaces={"a": intake.DRAW})
                else:
                    parts[part] = list(root.iter())
            if kind == "word":
                p = parts[part][a["paragraph"]]
                ns = {"w": intake.WORD}
                chunks = p.xpath(".//w:t[not(ancestor::w:del)] | .//w:tab | .//w:br | .//w:cr", namespaces=ns)
                actual = "".join(
                    node.text or "" if node.tag.endswith("}t") else "\t" if node.tag.endswith("}tab") else "\n"
                    for node in chunks
                )
            elif kind == "slide":
                p = parts[part][a["paragraph"]]
                actual = "".join(p.xpath(".//a:t/text()", namespaces={"a": intake.DRAW}))
            else:
                actual = parts[part][a["element"]].text
        else:
            raise ValueError(kind)
        assert actual == atom["text"], (raw_path.name, atom["id"], kind)
        witnesses.append((payload["id"], atom["id"], hashlib.sha256(actual.encode()).hexdigest()))
        kinds[kind] += 1
    if formula is not None:
        formula.close()
        cache.close()
    if archive is not None:
        archive.close()
    return dict(
        id=payload["id"],
        status=payload["status"],
        kinds=dict(kinds),
        atoms=sum(kinds.values()),
        contextual=sum(bool(a["context"]) for a in payload["atoms"]),
        edges=sum(len(a["context"]) for a in payload["atoms"]),
        witnessSHA256=intake.digest(intake.wire(witnesses)),
    )


def run(profile):
    root = intake.RECORDS / "workspace-build" / profile / "intake"
    lock = json.loads((root / "complete.json").read_bytes())
    reviewed = []
    for row in lock["files"]:
        blob = (root / row["filename"]).read_bytes()
        assert intake.digest(blob) == row["gzipSHA256"]
        raw = gzip.decompress(blob)
        assert intake.digest(raw) == row["payloadSHA256"]
        reviewed.append(verify_file(intake.RAW / profile / row["path"], json.loads(raw)))
    result = dict(
        profile=profile,
        files=reviewed,
        totals={k: sum(a[k] for a in reviewed) for k in ["atoms", "contextual", "edges"]},
        manifestSHA256=intake.digest((root / "complete.json").read_bytes()),
        readerSHA256=intake.digest(Path(__file__).read_bytes()),
    )
    (root.parent / "intake-source-replay.json").write_bytes(intake.wire(result))
    print(profile, result["totals"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["product_manager", "backend_developer"])
    run(parser.parse_args().profile)
