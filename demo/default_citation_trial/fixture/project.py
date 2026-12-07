"""Rebuild the mixed holdout directly from the preserved original Markdown and ZIP, without retrieval."""

import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "upstream"
SPEC = "gtfs-reference.md"


def packed(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def table_line(cells):
    assert all("|" not in cell and "\n" not in cell for cell in cells)
    return "| " + " | ".join(cells) + " |"


def project():
    artifacts = {f"originals/{SPEC}": (SOURCE / "reference.md").read_bytes()}
    positions = {}
    manifest = {}
    with ZipFile(SOURCE / "sample-feed.zip") as bundle:
        for name in sorted(bundle.namelist()):
            raw = bundle.read(name)
            rows = list(csv.reader(io.StringIO(raw.decode(), newline="")))
            header, records = rows[0], rows[1:]
            doc = "sample-" + Path(name).stem.replace("_", "-") + ".md"
            title = "# Example GTFS Feed — " + name
            lines = [title, "", table_line(header), table_line(["---"] * len(header))]
            for record in records:
                assert len(record) <= len(header)
                lines.append(table_line(record + [""] * (len(header) - len(record))))
            artifacts["originals/" + doc] = ("\n".join(lines) + "\n").encode()
            positions[name] = doc, lines[2], list(zip(records, lines[4:], strict=True))
            manifest[name] = dict(
                sourceSHA256=digest(raw),
                document=doc,
                fields=len(header),
                records=len(records),
                shortRowsPadded=sum(len(row) < len(header) for row in records),
            )
    spec = artifacts["originals/" + SPEC].decode().splitlines()

    def prose(prefix):
        found = [s for s in spec if s.lstrip().startswith(prefix)]
        assert len(found) == 1, (prefix, len(found))
        return [{"document": SPEC, "quote": found[0]}]

    def row(table, *prefix):
        doc, header, pairs = positions[table + ".txt"]
        found = [line for record, line in pairs if record[: len(prefix)] == list(prefix)]
        assert len(found) == 1, (table, prefix, len(found))
        return [{"document": doc, "quote": header}, {"document": doc, "quote": found[0]}]

    def fact(claim, evidence):
        return {"text": claim, "evidence": evidence}

    def q(qid, kind, question, *facts):
        return dict(
            id=qid,
            kind=kind,
            category=kind,
            expectedAbsence=False,
            question=question,
            answer=" ".join(f["text"] for f in facts),
            facts=facts,
        )

    gold = [
        q(
            "T01",
            "table",
            "In the example stop times, when does CITY1 arrive at and depart NADAV?",
            fact("CITY1 arrives at NADAV at 6:12 and departs at 6:14.", row("stop_times", "CITY1", "6:12:00")),
        ),
        q(
            "T02",
            "table",
            "What latitude and longitude does the sample give for Nye County Airport?",
            fact("Latitude 36.868446 and longitude -116.784582.", row("stops", "BEATTY_AIRPORT")),
        ),
        q(
            "T03",
            "table",
            "How does CITY2's example headway at 08:30 compare with its headway at 11:30?",
            fact("At 08:30 its headway is 600 seconds (10 minutes).", row("frequencies", "CITY2", "8:00:00")),
            fact(
                "At 11:30 it is 1,800 seconds (30 minutes), three times as long.",
                row("frequencies", "CITY2", "10:00:00") + row("frequencies", "CITY2", "8:00:00"),
            ),
        ),
        q(
            "T04",
            "table",
            "For the sample trip AB2, what are its headsign and direction ID?",
            fact('The headsign is "to Airport" and the direction ID is 1.', row("trips", "AB", "FULLW", "AB2")),
        ),
        q(
            "T05",
            "table",
            "What currency and price does the example use for the fare on route AAMV?",
            fact(
                "Route AAMV uses fare a, priced at 5.25 USD.",
                row("fare_rules", "a", "AAMV") + row("fare_attributes", "a"),
            ),
        ),
        q(
            "T06",
            "table",
            "On which days of the week does the sample calendar schedule service WE, and what are its start and end dates?",
            fact("WE runs Saturdays and Sundays only, from 2007-01-01 through 2010-12-31.", row("calendar", "WE")),
        ),
        q(
            "T07",
            "table",
            "What short route number and long route name are listed for STBA in the example?",
            fact('Its short name is 30 and its long name is "Stagecoach - Airport Shuttle".', row("routes", "STBA")),
        ),
        q(
            "P01",
            "prose",
            "A trip starts at 08:00 Friday and ends at 02:00 Saturday. How can the reference express the end time on Friday’s service day, and why?",
            fact(
                "26:00:00. A service day can extend past 24:00:00 into the following calendar day.",
                prose("* **Service day**"),
            ),
        ),
        q(
            "P02",
            "prose",
            "How does the specification recommend restricting feed downloads for licensing reasons while still letting software download automatically?",
            fact("Use API keys for access control.", prose("* Datasets should be published at a public")),
        ),
        q(
            "P03",
            "prose",
            "When a GTFS comma-delimited field contains quotation marks and a comma, how must the publisher encode it?",
            fact(
                "Enclose the entire field in quotation marks and double each embedded quotation mark.",
                prose("* Field values that contain quotation"),
            ),
        ),
        q(
            "P04",
            "prose",
            "What minimum period of future validity does the publishing guidance ask for at any time, and how many future days should the feed cover if possible?",
            fact(
                "A published feed should be valid for at least the next 7 days.",
                prose("* At any time, the published GTFS dataset"),
            ),
            fact("If possible it should cover at least the next 30 days.", prose("* If possible, the GTFS dataset")),
        ),
        q(
            "P05",
            "prose",
            "Which channel does the reference recommend for a service modification taking effect in seven days or fewer?",
            fact(
                "Use a GTFS-realtime feed, such as a service advisory or trip update.",
                prose("* If a service modification will go into effect"),
            ),
        ),
        q(
            "P06",
            "prose",
            "What is the rule for case in GTFS file and field names, and why should extra spaces around fields be removed?",
            fact("File and field names are case-sensitive.", prose("* All file and field names")),
            fact(
                "Parsers may treat extra spaces as part of the value, causing errors.",
                prose("* Extra spaces between fields"),
            ),
        ),
        q(
            "P07",
            "prose",
            "What does the reference ask a publisher to consider before omitting a field marked Recommended?",
            fact(
                "Evaluate the best practice carefully and understand the implications of omission.",
                prose("* **Recommended**"),
            ),
        ),
        q(
            "M01",
            "mixed",
            "What timezone does the example agency publish, and how does the reference define the clock origin for service-day times?",
            fact("The agency timezone is America/Los_Angeles.", row("agency", "DTA")),
            fact(
                "Times are measured from local “noon minus 12h” of the service day, effectively midnight except on daylight-saving transitions.",
                prose("- **Time**"),
            ),
        ),
        q(
            "M02",
            "mixed",
            "For fare p in the example, what amount and currency would an app ingest, and why does the reference discourage floating-point processing for fare amounts?",
            fact("Fare p is 1.25 USD.", row("fare_attributes", "p")),
            fact(
                "Floating-point calculations can lose or gain money. The recommendation is decimal or an equivalent currency type.",
                prose("- **Currency amount**"),
            ),
        ),
        q(
            "M03",
            "mixed",
            "What headway is printed for the example STBA shuttle, and in frequency-based service what is the administrator supposed to keep regular?",
            fact("STBA's headway is 1,800 seconds (30 minutes).", row("frequencies", "STBA")),
            fact(
                "the administrator tries to maintain predetermined headways, with no fixed schedule throughout the day.",
                prose("* Frequency-based service"),
            ),
        ),
        q(
            "M04",
            "mixed",
            "Which service ID and date appear in the example's calendar exception, and how does the reference recommend representing exceptions to a generally regular weekly calendar?",
            fact("The entry is FULLW on June 4, 2007.", row("calendar_dates", "FULLW")),
            fact(
                "Use calendar_dates.txt alongside calendar.txt to record specific exceptions to the regular service pattern.",
                prose("* Recommended: Use [calendar_dates.txt]"),
            ),
        ),
        q(
            "M05",
            "mixed",
            "What is the example stop ID for Furnace Creek Resort, and does the specification intend an ID field to be displayed to riders?",
            fact("The ID is FUR_CREEK_RES.", row("stops", "FUR_CREEK_RES")),
            fact("An ID is an internal value and is not intended for display to riders.", prose("- **ID**")),
        ),
        q(
            "M06",
            "mixed",
            "What coordinates are presently recorded for Amargosa Valley in the example, and if a publisher corrects those coordinates what happens to the dataset version under the reference's definition?",
            fact("Its latitude is 36.641496 and longitude is -116.40094.", row("stops", "AMV")),
            fact("Altering the dataset creates a new version of it.", prose("* **Dataset**")),
        ),
    ]
    for question in gold:
        for item in question["facts"]:
            found = {(e["document"], e["quote"]) for e in item["evidence"]}
            item["evidence"] = [{"document": d, "quote": s} for d, s in sorted(found)]
            assert all(
                x["quote"] in artifacts["originals/" + x["document"]].decode().splitlines() for x in item["evidence"]
            )
    artifacts["gold.json"] = packed(gold)
    artifacts["provenance.json"] = packed(
        {
            "specification": {
                "url": "https://raw.githubusercontent.com/google/transit/9e5344c220525ede6815d941ce0f14d64810fb7d/gtfs/spec/en/reference.md",
                "publisherPage": "https://gtfs.org/documentation/schedule/reference/",
                "revision": "2026-04-27",
                "document": SPEC,
                "sourceSHA256": digest(artifacts["originals/" + SPEC]),
            },
            "example": {
                "url": "https://developers.google.com/transit/gtfs/examples/sample-feed.zip",
                "publisherPage": "https://developers.google.com/transit/gtfs/examples/gtfs-feed",
                "sourceSHA256": digest((SOURCE / "sample-feed.zip").read_bytes()),
                "files": manifest,
            },
            "projection": "Complete unmodified reference and all CSV members of the publisher's demo feed. Each CSV becomes one Markdown table with exact header names and cell values in original order. Ragged trailing absent cells become empty cells. Filenames and a file-title heading identify the sample. No other labels, summaries, prose or numbers were added. The historical publisher example is illustrative, not an operational schedule. Its original spellings and discrepancies remain.",
            "questions": dict(Counter(q["kind"] for q in gold)),
        }
    )
    return artifacts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    artifacts = project()
    lock = {name: digest(data) for name, data in artifacts.items()}
    for p in [Path(__file__), *sorted(SOURCE.iterdir())]:
        lock[str(p.relative_to(ROOT))] = digest(p.read_bytes())
    artifacts["lock.json"] = packed(lock)
    for name, data in artifacts.items():
        file = ROOT / name
        if args.verify:
            assert file.read_bytes() == data, name
        else:
            file.write_bytes(data)
    assert set((ROOT / "originals").glob("*")) == {ROOT / n for n in artifacts if n.startswith("originals/")}
    print("Verified" if args.verify else "Prepared", len(lock), "files; lock SHA256", digest(artifacts["lock.json"]))


if __name__ == "__main__":
    main()
