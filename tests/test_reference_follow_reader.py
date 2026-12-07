from contextlib import closing

import pytest

from demo.reference_follow.reader import Library, tools_for
from demo.reference_follow.server import ReferenceServer
from demo.structure_visibility.reader import Library as Current


@pytest.fixture
def corpus(tmp_path):
    texts = {
        "plan.md": (
            "# Instrument plan\n\nFor a flaking scale use route X5 in the Gauge Repairs Directory.\n\n"
            "Use X5 in the Gauge Repairs Directory and X5 in the Gauge Returns Register for a double inspection.\n\n"
            "A fragment says X5 with no named route.\n\nUse X6 in the Gauge Repairs Directory.\n\n"
            "Open [the routing entry](returns.md#x5).\n\nUse Z6 in the Gauge Repairs Directory.\n\n"
            "For enamel use T8 in the Gauge Repairs Directory.\n"
        ),
        "repairs.md": (
            "# Gauge Repairs Directory\n\n## X5\n\nThe enamel desk keeps the white sheet.\n\n"
            "Keep a loose pointer with the instrument.\n\n## B4\n\nThe spare seat is amber.\n\n"
            "## Table of alternates\n\n| Code | Desk | Paper |\n| --- | --- | --- |\n| T8 | Quartz | Plum |\n\n"
            "X6 — first recorded entry.\n\nX6 — other recorded entry.\n"
        ),
        "returns.md": "# Gauge Returns Register\n\n## X5\n\nThe invoice desk retains the blue copy.\n",
    }
    for name, content in texts.items():
        (tmp_path / name).write_text(content)
    return tmp_path


def test_shared_calls_and_isolation(corpus):
    with closing(Library(corpus)) as new, closing(Current(corpus)) as old:
        current, follow = new.session("current"), new.session("follow")
        for name, args in [("search", {"query": "flaking scale"}), ("outline", {})]:
            expected = old.call("structure", name, args)
            assert current.call(name, args) == follow.call(name, args) == expected
        results = follow.call("search", {"query": "flaking scale"})
        source = next(h for h in results["hits"] if h["document"] == "plan.md" and h["start_line"] == 3)
        packet = follow.call("follow_reference", {"id": source["passage_id"]})
        assert "white sheet" in packet["view"] and "loose pointer" in packet["view"]
        assert "spare seat" not in packet["view"] and "blue copy" not in packet["view"]
        for span in packet["evidence"]:
            text = (corpus / span["document"]).read_text().splitlines()
            assert "\n".join(text[span["start_line"] - 1 : span["end_line"]]) in packet["view"]
        assert [i["name"] for i in tools_for("current")] == ["search", "outline", "read"]
        with pytest.raises(ValueError, match="Unknown tool"):
            current.call("follow_reference", {"id": source["passage_id"]})
        with pytest.raises(ValueError, match="delivered"):
            new.session("follow").call("follow_reference", {"id": source["passage_id"]})


def test_choices_missing_duplicate_table_and_links(corpus):
    with closing(Library(corpus)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["plan.md"].id})

        def follow(line, **kw):
            return s.call("follow_reference", {"id": f"plan.md:L{line}", **kw})

        assert "Ambiguous" in follow(5)["view"]
        assert "blue copy" in follow(5, directory="Gauge Returns Register")["view"]
        assert follow(5, code="T9")["evidence"] == []
        assert follow(7)["evidence"] == []
        assert "Multiple entries" in follow(9)["view"]
        assert "blue copy" in follow(11)["view"]
        assert follow(13)["evidence"] == []
        packet = follow(15)
        assert "| T8 | Quartz | Plum |" in packet["view"] and "| Code | Desk | Paper |" in packet["view"]
        assert "white sheet" not in packet["view"]
        with pytest.raises(ValueError, match="delivered"):
            s.call("follow_reference", {"id": "repairs.md:L10"})
        with pytest.raises(ValueError):
            s.call("follow_reference", {"id": "plan.md:L3", "directory": 14})


def test_duplicate_directory_titles_and_clipped_reads(corpus):
    (corpus / "old.md").write_text("# Gauge Repairs Directory\n\n## X5\n\nRetired edition.\n")
    with closing(Library(corpus)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["plan.md"].id})
        packet = s.call("follow_reference", {"id": "plan.md:L3", "directory": "Gauge Repairs Directory"})
        assert "Ambiguous" in packet["view"] and packet["evidence"] == []
    (corpus / "old.md").write_text("# Different notes\n\nNo entries here.\n")
    (corpus / "repairs.md").write_text(
        "# Gauge Repairs Directory\n\n## X5\n\n" + ("A drawer with a dark shutter.\n" * 100) + "\n## X8\n\nOther.\n"
    )
    with closing(Library(corpus)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["plan.md"].id})
        packet = s.call("follow_reference", {"id": "plan.md:L3"})
        assert "Continue with read id=" in packet["view"] and "Other." not in packet["view"]
        delivered = sum(
            lib._size(lib.documents[p["document"]].doc.read(p["start_line"], p["end_line"])) for p in packet["evidence"]
        )
        assert delivered <= 420


def test_mcp_lists_and_calls_exact_session(corpus):
    with closing(Library(corpus)) as lib:
        server = ReferenceServer(lib)

        def rpc(method, params):
            return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})["result"]

        rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}})
        server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert [v["name"] for v in rpc("tools/list", {})["tools"]][-1] == "follow_reference"

        def call(name, **args):
            return rpc("tools/call", {"name": name, "arguments": args})

        denied = call("follow_reference", id="plan.md:L3")
        assert denied["isError"] and denied["content"][0]["text"].startswith("Request error: ")
        assert denied["_meta"] == {"hits": [], "evidence": []}
        call("read", id=lib.documents["plan.md"].id)
        followed = call("follow_reference", id="plan.md:L3")
        expected = server.session.call("follow_reference", {"id": "plan.md:L3"})
        assert not followed["isError"] and "white sheet" in expected["view"]
        assert followed["content"] == [{"type": "text", "text": expected["view"]}]
        assert followed["_meta"] == {"hits": expected["hits"], "evidence": expected["evidence"]}
        assert "structuredContent" not in followed


def test_coordinated_names_keys_unknowns_and_section_boundaries(corpus):
    (corpus / "joint.md").write_text(
        "# Group instructions\n\nUse X5 in the Gauge Repairs Directory or the Gauge Returns Register.\n\n"
        "Use X5 or T8 in the Gauge Repairs Directory.\n\n"
        "Use X5 in the Gauge Repairs Directory or the Unknown Directory.\n\n"
        "Use X5 in the Gauge Repairs Directory or the Gauge Returns Register, code U8.\n"
    )
    with (corpus / "returns.md").open("a") as f:
        f.write("\n### U8\n\nA nested dispatch entry must stay with its own label.\n")
    with closing(Library(corpus)) as lib:
        session = lib.session("follow")
        session.call("read", {"id": lib.documents["joint.md"].id})

        def follow(line, **kw):
            return session.call("follow_reference", {"id": f"joint.md:L{line}", **kw})

        for line in [3, 5]:
            packet = follow(line)
            assert "Ambiguous" in packet["view"] and not packet["evidence"]
        packet = follow(3, directory="Gauge Returns Register")
        assert "blue copy" in packet["view"] and "nested dispatch" not in packet["view"]
        assert "Plum" in follow(5, code="T8")["view"]
        assert not follow(7)["evidence"]
        assert not follow(9, code="U8", directory="Gauge Repairs Directory")["evidence"]
        assert "nested dispatch" in follow(9, code="U8", directory="Gauge Returns Register")["view"]


def test_revision_is_pinned_and_handles_require_a_new_session_observation(corpus):
    with closing(Library(corpus)) as original:
        session = original.session("follow")
        source = session.call("search", {"query": "flaking scale"})["hits"][0]
        args = {"id": source["passage_id"]}
        before = session.call("follow_reference", args)
        path = corpus / "repairs.md"
        path.write_text(path.read_text().replace("white sheet", "green sheet"))
        assert before == session.call("follow_reference", args)
        with closing(Library(corpus)) as replaced:
            fresh = replaced.session("follow")
            with pytest.raises(ValueError, match="delivered"):
                fresh.call("follow_reference", args)
            fresh.call("search", {"query": "flaking scale"})
            after = fresh.call("follow_reference", args)
            assert "green sheet" in after["view"] and "white sheet" not in after["view"]
            assert before["evidence"][0]["source_sha256"] != after["evidence"][0]["source_sha256"]
