import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from demo.reference_follow.compat import Library

ROOT = Path(__file__).resolve().parents[1]
REEDMARK = ROOT / "demo/structure_visibility/fixture/corpus"


def test_motivating_case_resolves_without_borrowing_another_same_code():
    with closing(Library(REEDMARK)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["carrier-manual.md"].id})
        src = {"id": "carrier-manual.md:L13", "code": "C4"}
        packet = s.call("follow_reference", {**src, "directory": "case-repair directory"})
        assert [(r["document"], r["start_line"], r["end_line"]) for r in packet["evidence"]] == [
            ("service-directory.md", 31, 31),
            ("service-directory.md", 33, 33),
        ]
        assert "Oak Fitter" in packet["view"] and "grey docket" in packet["view"]
        assert "Rush Assessor" not in packet["view"] and "amber docket" not in packet["view"]
        assert not s.call("follow_reference", {**src, "directory": "Loan exchanges"})["evidence"]


def test_alias_collisions_missing_keys_and_paragraph_boundaries(tmp_path):
    (tmp_path / "policy.md").write_text(
        "# Handover\n\nUse Q2 in the wire-repair directory.\n\nUse B6 in the lamp-box register.\n\n"
        "Use Q9 in the lamp-box register.\n\nUse B6 in the box register.\n\nThe northern lamp-box register, code B6.\n"
    )
    (tmp_path / "one.md").write_text(
        "# Workshop Directory\n\n## Wire repairs\n\nQ2 routes the cord to Desk A.\n\n"
        "## Lamp boxes\n\nB6 sends the crate to Desk M.\nKeep its form intact.\nQ3 directs bolts to Desk K.\n"
    )
    (tmp_path / "two.md").write_text("# Shop Directory\n\n## Wire repair\n\nQ2 maps the cord to Desk B.\n")
    with closing(Library(tmp_path)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["policy.md"].id})
        for extra in ({}, {"code": "Q2", "directory": "wire-repair directory"}):
            r = s.call("follow_reference", {"id": "policy.md:L3", **extra})
            assert not r["evidence"] and "Ambiguous" in r["view"]
        r = s.call("follow_reference", {"id": "policy.md:L5"})
        assert "Desk M" in r["view"] and "form intact" in r["view"] and "Desk K" not in r["view"]
        assert not s.call("follow_reference", {"id": "policy.md:L7"})["evidence"]
        assert not s.call("follow_reference", {"id": "policy.md:L9"})["evidence"]
        assert not s.call("follow_reference", {"id": "policy.md:L11"})["evidence"]
    with (tmp_path / "one.md").open("a") as stream:
        stream.write("\nB6 sends the second crate to Desk Y.\n")
    with closing(Library(tmp_path)) as lib:
        s = lib.session("follow")
        s.call("read", {"id": lib.documents["policy.md"].id})
        r = s.call("follow_reference", {"id": "policy.md:L5"})
        assert "Multiple entries" in r["view"] and not r["evidence"]


def test_direct_script_stdio_works_from_an_unrelated_directory(tmp_path):
    requests = [
        {
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {}, "capabilities": {}},
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    ]
    wire = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
    out = subprocess.run(
        [sys.executable, str(ROOT / "demo/reference_follow/__main__.py"), str(REEDMARK)],
        cwd=tmp_path,
        input=wire,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    assert "follow_reference" in [t["name"] for t in json.loads(out.stdout.splitlines()[-1])["result"]["tools"]]
