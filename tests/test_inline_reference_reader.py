import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from demo.inline_reference.reader import ENTRY_TOKENS, SEARCH_EXTRA_TOKENS, Library, tools_for
from demo.reference_follow.compat import Library as OnDemand
from demo.reference_follow.reader import tools_for as on_demand_tools

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def corpus(tmp_path):
    (tmp_path / "rules.md").write_text(
        "# Yard instructions\n\n"
        "Flaking enamel requires X5 in the Gauge Repairs Directory.\n\n"
        "Cracked enamel also requires X5 in the Gauge Repairs Directory.\n\n"
        "Wind-up reels require B8 in the Parts Register.\n\n"
        "Duplicatecheck requires J7 in the Gauge Repairs Directory.\n\n"
        "Jointcheck needs X5 in the Gauge Repairs Directory or X5 in the Parts Register.\n\n"
        "Unknowncheck needs X5 in the Gauge Repairs Directory or X5 in the Lost Register.\n\n"
        "Linkcheck needs [this original record](repairs.md#x5).\n\n"
        "Brokenlinkcheck needs X5 in the Gauge Repairs Directory and [another](missing.md#x5).\n\n"
        "Lostcodecheck needs X5 or F9 in the Gauge Repairs Directory.\n\n"
        "Unknownfirstcheck needs X5 in the Lost Register or X5 in the Gauge Repairs Directory.\n"
    )
    (tmp_path / "repairs.md").write_text(
        "# Gauge Repairs Directory\n\n## X5\n\nUse a white sheet and a cork lid.\n"
        "For requisitions use B8 in the Parts Register.\n\n"
        "## J7\n\nBlue desk.\n\n## J7\n\nAmber desk.\n"
    )
    (tmp_path / "parts.md").write_text(
        "# Parts Register\n\n## X5\n\nThe red desk keeps a carbon copy.\n\n## B8\n\nPost the ticket to Station Nine.\n"
    )
    return tmp_path


def scoped(session, query):
    return session.call("search", {"scope": session.library.documents["rules.md"].id, "query": query})


def test_rank_parity_exact_origin_scope_one_hop_and_history(corpus):
    with closing(Library(corpus)) as lib, closing(OnDemand(corpus)) as old:
        base, inline = lib.session("follow"), lib.session("inline")
        for arm in ("inline", "follow"):
            assert tools_for(arm) == on_demand_tools("follow")
        initial = scoped(base, "flaking")
        assert initial == scoped(old.session("follow"), "flaking")
        enriched = scoped(inline, "flaking")
        assert enriched["hits"] == initial["hits"] and enriched["evidence"][:1] == initial["evidence"]
        pid = initial["hits"][0]["passage_id"]
        assert f"Referenced entry for {pid} (rules.md:L3-L3)" in enriched["view"]
        assert "white sheet" in enriched["view"] and "red desk" not in enriched["view"]
        assert "Station Nine" not in enriched["view"]
        followed = base.call("follow_reference", {"id": pid})
        assert enriched["evidence"][1:] == followed["evidence"]
        assert scoped(inline, "flaking") == initial
        assert "Station Nine" in inline.call("follow_reference", {"id": "repairs.md:L6"})["view"]
        with pytest.raises(ValueError, match="not delivered"):
            lib.session("inline").call("follow_reference", {"id": "repairs.md:L6"})
        assert base.call("outline", {}) == inline.call("outline", {})


def test_ranked_repetition_link_and_collisions(corpus):
    with closing(Library(corpus)) as lib:
        data = scoped(lib.session("inline"), "enamel")
        assert len(data["hits"]) == 2
        assert data["view"].count("white sheet") == 1
        assert data["view"].index("white sheet") < data["view"].index("    2. ")
        assert "white sheet" in scoped(lib.session("inline"), "linkcheck")["view"]
        for query in (
            "duplicatecheck",
            "jointcheck",
            "unknowncheck",
            "brokenlinkcheck",
            "lostcodecheck",
            "unknownfirstcheck",
        ):
            assert scoped(lib.session("inline"), query) == scoped(lib.session("follow"), query)
        both = lib.session("inline").call("search", {"query": "flaking cork"})
        assert {h["document"] for h in both["hits"]} == {"rules.md", "repairs.md"}
        assert not any(s["document"] == "repairs.md" for s in both["evidence"][len(both["hits"]) :])


def test_partial_overlap_emits_unseen_text_with_matching_spans(corpus):
    with closing(Library(corpus)) as lib:
        session = lib.session("inline")
        document = lib.documents["repairs.md"]
        budget = lib._size(document.doc.read(5, 5))
        session.call("read", {"id": document.id, "start_line": 5, "max_tokens": budget})
        enriched = scoped(session, "flaking")
        assert "white sheet" not in enriched["view"] and "For requisitions" in enriched["view"]
        for span in enriched["evidence"]:
            doc = lib.documents[span["document"]].doc
            assert (
                doc.sha256 == span["source_sha256"]
                and doc.read(span["start_line"], span["end_line"]) in enriched["view"]
            )


def test_per_entry_total_budget_and_no_partial_giant(tmp_path):
    (tmp_path / "rules.md").write_text(
        "# Policies\n\nWhichbox smallsmall: use A1 in the Packing Directory.\n\n"
        "Whichbox medium: use A2 in the Packing Directory.\n\n"
        "Whichbox largebox: use A3 in the Packing Directory.\n\n"
        "Giantbox: use A4 in the Packing Directory.\n"
    )
    words = "fruit " * 95
    (tmp_path / "packing.md").write_text(
        "# Packing Directory\n\n"
        + "".join(f"## A{k}\n\nUnique{k} {words}\n\n" for k in range(1, 4))
        + "## A4\n\n"
        + "\n".join([words] * 10)
    )
    with closing(Library(tmp_path)) as lib:
        packet = scoped(lib.session("inline"), "whichbox")
        assert len(packet["hits"]) == 3
        assert packet["view"].count("Referenced entry for") == 2
        assert ["Unique" + str(i) in packet["view"] for i in range(1, 4)] == [True, True, False]
        added = packet["evidence"][3:]
        assert (
            sum(lib._size(lib.documents[s["document"]].doc.read(s["start_line"], s["end_line"])) for s in added)
            <= SEARCH_EXTRA_TOKENS
        )
        assert scoped(lib.session("inline"), "giantbox") == scoped(lib.session("follow"), "giantbox")
        assert lib._size(lib.documents["packing.md"].doc.read(3, 5)) <= ENTRY_TOKENS


def test_mcp_from_unrelated_cwd(corpus):
    with closing(Library(corpus)) as lib:
        scope = lib.documents["rules.md"].id
        args = {"query": "flaking", "scope": scope}
        session = lib.session("inline")
        expected = session.call("search", args)
        continued = session.call("follow_reference", {"id": "repairs.md:L6"})
    calls = [
        {
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}},
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list", "params": {}},
        {"id": 3, "method": "tools/call", "params": {"name": "search", "arguments": args}},
        {"id": 4, "method": "tools/call", "params": {"name": "follow_reference", "arguments": {"id": "repairs.md:L6"}}},
    ]
    wire = "\n".join(json.dumps({"jsonrpc": "2.0", **item}) for item in calls) + "\n"
    process = subprocess.run(
        [sys.executable, str(ROOT / "demo/inline_reference/__main__.py"), str(corpus)],
        input=wire,
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
        cwd=corpus,
    )
    messages = [json.loads(line)["result"] for line in process.stdout.splitlines()]
    assert [t["name"] for t in messages[1]["tools"]] == [t["name"] for t in on_demand_tools("follow")]
    for result, packet in zip(messages[2:], (expected, continued), strict=True):
        assert result["content"] == [{"type": "text", "text": packet["view"]}]
        assert result["_meta"] == {"hits": packet["hits"], "evidence": packet["evidence"]}


def test_short_limit_on_complete_entry_and_table_headers(tmp_path):
    (tmp_path / "rules.md").write_text(
        "# Transfers\n\nBordercheck requires J6 in the Label Register.\n\nTabcheck requires J5 in the Label Register.\n"
    )
    (tmp_path / "table.md").write_text(
        "# Label Register\n\n| Key | Portal |\n| --- | --- |\n| J5 | Window Six |\n\n"
        "## J6\n\n" + ("part " * 86) + "\n" + ("cork " * 86) + "\n"
    )
    with closing(Library(tmp_path)) as lib:
        base, inline = lib.session("follow"), lib.session("inline")
        b = scoped(base, "bordercheck")
        assert b == scoped(inline, "bordercheck")
        on_demand = base.call("follow_reference", {"id": b["hits"][0]["passage_id"]})
        assert "Continue with read" not in on_demand["view"] and "cork " * 86 in on_demand["view"]
        table = scoped(inline, "tabcheck")
        assert "| Key | Portal |" in table["view"] and "| J5 | Window Six |" in table["view"]
