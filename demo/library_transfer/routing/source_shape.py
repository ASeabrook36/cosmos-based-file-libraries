"""Freeze a per-file reader choice without accessing questions, answer keys or grades."""

from itertools import groupby
from pathlib import Path
from time import perf_counter

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import HEADING, tokens

HERE = Path(__file__).resolve().parent
OUT = study.RECORDS / "source-shape-choice"


def describe(text):
    sections = []
    body = 0
    rows = []
    heading_count = 0
    for line in text.splitlines():
        if HEADING.match(line):
            if heading_count:
                sections.append(body)
            heading_count += 1
            body = 0
            rows.append((False, 0))
            continue
        n = tokens(line) if line.strip() else 0
        body += n
        cells = line.strip().split("|")
        tabular = len(cells) >= 4 and not cells[0] and not cells[-1]
        rows.append((tabular, n))
    if heading_count:
        sections.append(body)
    # Treat the first heading as the document title. Its own body is still in the denominator.
    internal = [s for s in sections[1:] if s]
    total = sum(n for _, n in rows)
    table = 0
    for tabular, parts in groupby(rows, key=lambda item: item[0]):
        if tabular:
            lengths = [n for _, n in parts]
            if len(lengths) >= 3:
                table += sum(lengths)
    affordable = sum(n for n in internal if 85 <= n <= 900)
    structured = total > 0 and (4 * table >= total or (len(internal) >= 2 and 2 * affordable >= total))
    return dict(
        bodyTokens=total,
        tableTokens=table,
        sectionBodyTokens=internal,
        affordableTokens=affordable,
        primary="structure" if structured else "flat",
    )


def run():
    source_lock = {p.name: study.filehash(p) for p in (Path(__file__), HERE / "source_shape.md")}
    result = {}
    for panel in "BC":
        stage = study.root_for("interactive-" + panel.lower())
        design = study.read(stage / "design.json")
        fixture = study.ROOT / design["fixture"]
        provenance = study.read(fixture / "provenance.json")["files"]
        files, duration = {}, {}
        for name, meta in provenance.items():
            p = fixture / "corpus" / name
            assert study.filehash(p) == meta["sha256"]
            start = perf_counter()
            profile = describe(p.read_bytes().decode())
            duration[name] = (perf_counter() - start) * 1000
            files[name] = dict(**profile, sha256=meta["sha256"])
        packet_hash = study.filehash(stage / "packets.json")
        assert packet_hash == study.read(stage / "freeze.json")["packetsSHA256"]
        decisions = {}
        for row in study.read(stage / "packets.json"):
            opening = row["flat"]["sources"]
            document = opening[0]["document"] if opening else None
            if document:
                assert opening[0]["source_sha256"] == files[document]["sha256"]
            decisions[row["id"]] = dict(firstFile=document, arm=files[document]["primary"] if document else "flat")
        result[panel] = dict(files=files, decisions=decisions, packets=packet_hash)
        timing = OUT / (panel + "-profile-timing.json")
        if not timing.exists():
            study.write_once(timing, duration)
    study.write_once(OUT / "choices.json", dict(implementation=source_lock, panels=result))


if __name__ == "__main__":
    run()
