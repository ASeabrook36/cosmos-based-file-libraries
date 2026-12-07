import hashlib
import json

from demo.library_transfer.eval.service_parity import client


def test_ranked_range_scope_source_revision_and_fallback(tmp_path):
    root = tmp_path / "corpus"
    root.mkdir()
    catalogue = tmp_path / "catalogue"
    catalogue.mkdir()
    manifest = {}
    records = []
    for doc, day in (("north", "Tuesday"), ("south", "Saturday"), ("archive", "Thursday")):
        path = root / (doc + ".md")
        path.write_text(f"# {doc.title()} Marine Instructions\n## Rescue\n{day} is the muster inspection.\n")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest[path.name] = digest
        if doc != "archive":
            records.append(
                {
                    "document": path.name,
                    "start_line": 3,
                    "end_line": 3,
                    "source_sha256": digest,
                    "text": "Crew inspection day, weekly muster.",
                }
            )
    (catalogue / "design.json").write_text(json.dumps({"sourceSHA256": manifest}))
    (catalogue / "records.json").write_text(json.dumps(records))
    with client(root, "ranked_ranges", tmp_path / "cache.sqlite", catalogue) as call:
        search = "On what day is muster?"
        full = call("search_library", {"query": search})["structuredContent"]
        assert full["readingStrategy"] == "ranked_ranges" and {"Tuesday", "Saturday"} <= set(full["evidence"].split())
        south = call("search_library", {"query": search, "document": "south.md"})["structuredContent"]
        assert south["documents"] == [{"document": "south.md", "revision": manifest["south.md"]}]
        assert "Saturday" in south["evidence"] and "Tuesday" not in south["evidence"]
        assert (
            call("search_library", {"query": "Source: South Marine Instructions. " + search})["structuredContent"]
            == south
        )
        missing = call("search_library", {"query": search, "document": "archive.md"})["structuredContent"]
        assert missing["readingStrategy"] == "passage_fallback" and "Thursday" in missing["evidence"]
        (root / "south.md").write_text("Updated library revision")
        assert call("search_library", {"query": search, "document": "south.md"})["isError"]
