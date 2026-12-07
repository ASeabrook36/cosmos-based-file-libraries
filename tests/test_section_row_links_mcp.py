import json
import subprocess
import sys

import pytest

from fli_demo.section_links_mcp import LinkedLibrary
from fli_demo.section_row_links_mcp import AnchoredLibrary

ASK = "Which Amalthea cobalt spindle pressure signing post and record apply?"


def readers(folder, *, pointer="Send the cobalt spindle pressure change to amber desk T-21.", endpoint=None):
    (folder / "manual.md").write_text("# Sensor handbook\n\n## Amalthea cobalt spindle pressure\n\n" + pointer + "\n")
    (folder / "posts.md").write_text(
        endpoint
        or "# Appointment list\n\n## Amber desk\n| code | signing post | record |\n| --- | --- | --- |\n"
        "| T-21 | Reed keeper | Violet log |\n\n## Jade desk\n| code | signing post | record |\n"
        "| --- | --- | --- |\n| T-21 | Fern keeper | Ivory log |\n"
    )
    for n in range(7):
        (folder / f"notes{n}.md").write_text(
            f"# Service note {n}\n## Cobalt spindle pressure\n"
            "The cobalt spindle pressure log has a signing post and record.\n"
        )
    return LinkedLibrary(folder, "global_evidence"), AnchoredLibrary(folder)


def test_keeps_best_global_and_follows_line_and_table_namespace(tmp_path):
    global_reader, candidate = readers(tmp_path)
    expected = global_reader.extra(ASK)
    actual = candidate.extra(ASK)
    assert len(actual) == len(expected) == 2 and actual[0] == expected[0]
    target, reason = actual[1]
    assert reason["literal"] == "T-21" and reason["source_line"] == "manual.md:L5-L5"
    assert "Amber desk" in target["heading_path"] and "Reed keeper" in target["text"]
    assert reason["target_line"] == "posts.md:L6-L6" and reason["target_context_line_numbers"] == [3, 4, 6]
    assert {"signing", "post", "record"} <= set(reason["target_query_terms"])
    assert "pressure" in reason["source_query_terms"] and target["citation"] == "posts.md:L3-L7"
    assert candidate.search(ASK) == global_reader.search(ASK)
    assert candidate.search(ASK, sections=True)["sections"] == global_reader.search(ASK, sections=True)["sections"]


@pytest.mark.parametrize(
    "pointer,endpoint",
    [
        ("The cobalt spindle pressure gauge must be inspected.\nCanteen aprons: T-21.", None),
        ("The cobalt spindle pressure change names T-21.", "# Stores\n## Food parcels\nT-21 supplies millet flour.\n"),
        ("The cobalt spindle pressure change names [the old label](posts.md#missing).", None),
    ],
)
def test_distant_unrelated_or_unresolved_label_falls_back(tmp_path, pointer, endpoint):
    control, candidate = readers(tmp_path, pointer=pointer, endpoint=endpoint)
    assert candidate.extra(ASK) == control.extra(ASK)
    assert candidate.extra("unfindablezzz") == []


def test_matching_markdown_reference_and_real_stdio(tmp_path):
    _, candidate = readers(
        tmp_path, pointer="Send cobalt spindle pressure changes to [the signing desk](posts.md#amber-desk)."
    )
    result = candidate.extra(ASK)
    assert result[1][1]["kind"] == "markdown_link"
    messages = [
        {
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": 1,
            "params": {
                "protocolVersion": "2025-06-18",
                "clientInfo": {"name": "test", "version": "1"},
                "capabilities": {},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "find_sections", "arguments": {"query": ASK}},
        },
    ]
    cmd = [
        sys.executable,
        "-m",
        "fli_demo.section_row_links_mcp",
        "--arm",
        "anchored_evidence",
        "--corpus",
        str(tmp_path),
    ]
    proc = subprocess.run(
        cmd, input="".join(json.dumps(m) + "\n" for m in messages), text=True, capture_output=True, check=True
    )
    assert json.loads(proc.stdout.splitlines()[-1])["result"]["structuredContent"] == candidate.search(
        ASK, sections=True
    )
    trace = json.loads(subprocess.check_output(cmd + ["--explain", ASK], text=True))
    assert [r["selection"] for r in trace] == [reason for _, reason in result]
