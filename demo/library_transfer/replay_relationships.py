"""Reopen a row's headings and linked source, then summarize the published paired measurements."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .linked_tables.html_ingest import HTMLLibrary, StaleSourceError

RECORDS = Path(__file__).resolve().parents[2] / "records/library-transfer-20261206"


def demonstrate(directory):
    events = directory / "events.html"
    venue = directory / "venue.html"
    events.write_text('<table><tr><th scope="col">Event year</th><th scope="col">Host</th></tr>'
                      '<tr><td>2013</td><td><a href="venue.html#history">North Pier</a></td></tr></table>',
                      encoding="utf-8")
    venue.write_text('<h2 id="history">History</h2><p>North Pier opened in 1907.</p>'
                     '<h2>Facilities</h2><p>The ticket desk is at the east gate.</p>', encoding="utf-8")
    library = HTMLLibrary(directory)
    edge, = library.links
    row = library.open(edge.row_id)
    headers = [library.open(key)["text"] for key in row["headers"]]
    linked = library.open_link(edge.id)
    fact, = [unit for unit in linked["targets"] if unit["text"].startswith("North Pier")]
    print("Illustrative question: When did the venue that hosted the 2013 event open?")
    print("Within events.html:", " | ".join(headers), "→", row["text"])
    print("Authored reference:", edge.href)
    print("From the cited destination:", fact["text"])
    for source in (row, fact):
        print(f"  {source['document']} · bytes {source['start_byte']}–{source['end_byte']} · revision {source['revision'][:12]}")
    venue.write_text("<p>Revised entry.</p>", encoding="utf-8")
    try:
        library.open_link(edge.id)
    except StaleSourceError:
        print("After the destination changed, the old citation was rejected.")
    else:
        raise RuntimeError("The old source revision was accepted")


def recorded_scores():
    def read(filename):
        return json.loads((RECORDS / filename).read_text(encoding="utf-8"))

    tables = read("native-financial-rows/paired-financial-results.json")["cohorts"]["all"]["arms"]
    links = read("linked-tables/library-supported.json")["groups"]["all"]["methods"]
    work = read("workspace-offline/strict/all-results.json")["groups"]["all"]
    versions = read("versioned-library/supported-answers.json")["groups"]["all"]["stats"]
    print("\nPublished supported-answer counts (read from saved aggregates):")
    for title, arms, methods, metric in [
        ("Known financial table, 160 source tokens", tables,
         [("ordinary reader", "table_first160"), ("rows with headers", "ranked_rows160")], "supported"),
        ("Linked tables", links,
         [("passages", "flat"), ("passages with neighbors", "nearby"), ("linked sources", "linked")], "fullySupported"),
        ("Edition questions", versions,
         [("passages", "flat"), ("edition inventory", "inventory"), ("changes", "differences")], "fullySupported"),
        ("Mixed workspaces", work,
         [("passages", "flat190"), ("passages with neighbors", "near190"), ("selective operation", "agent")],
         "fullySupported"),
    ]:
        scores = [f"{name} {arms[key][metric]}/{arms[key]['n']}" for name, key in methods]
        print(title + ": " + ", ".join(scores))


if __name__ == "__main__":
    with TemporaryDirectory() as temporary:
        demonstrate(Path(temporary))
    recorded_scores()
