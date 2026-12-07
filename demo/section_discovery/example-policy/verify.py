"""Verify the two recorded native MCP answers and exercise their exact source queries locally."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "evaluation"))
from mcp_client import LibraryClient  # noqa: E402

ROLES = {"v1": "East Dock Controller", "v2": "Works Assurance Lead"}
REGISTER = "delegation-register.md"
RULES = "purchasing-rules.md"
CITATION = re.compile(r"([\w.-]+\.md):L(\d+)(?:-L?(\d+))?")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def payload_hash(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def source_hashes(version):
    return {p.name: digest(p.read_bytes()) for p in sorted((HERE / version).glob("*.md"))}


def capture(traces):
    question = (HERE / "question.txt").read_text(encoding="utf-8").strip()
    versions = {}
    for version in ROLES:
        raw_path = traces / (version + ".json")
        raw = json.loads(raw_path.read_bytes())
        assert raw["question"] == question and raw["arm"] == "headings"
        calls = []
        for c in raw["calls"]:
            assert c["status"] == "completed" and c["result"] and not c["error"]
            payload = json.loads(c["result"]["content"][0]["text"])
            structured = c["result"].get("structured_content") or c["result"].get("structuredContent")
            if structured is not None:
                assert payload == structured
            calls.append(
                {
                    "tool": c["tool"],
                    "arguments": c["arguments"],
                    "responseSHA256": payload_hash(payload),
                    "deliveredCitations": [s["citation"] for s in payload.get("sources", [])],
                }
            )
        versions[version] = {
            "corpusSHA256": source_hashes(version),
            "traceSHA256": digest(raw_path.read_bytes()),
            "answer": raw["answer"],
            "usage": raw["usage"],
            "calls": calls,
        }
    return {
        "example": "Fictional Port Juniper Works policy. Demonstration only.",
        "question": question,
        "interface": "Codex native MCP client, headings arm",
        "model": "gpt-6.2-sol",
        "authentication": "ChatGPT quota",
        "azureSpendUSD": 0,
        "versions": versions,
    }


def validate(record):
    assert record["question"] == (HERE / "question.txt").read_text(encoding="utf-8").strip()
    assert set(record["versions"]) == set(ROLES)
    a, b = (source_hashes(v) for v in ROLES)
    assert a.keys() == b.keys() and {key for key in a if a[key] != b[key]} == {REGISTER}
    previous = (HERE / "v1" / REGISTER).read_bytes()
    assert previous.count(ROLES["v1"].encode()) == 1
    assert previous.replace(ROLES["v1"].encode(), ROLES["v2"].encode()) == (HERE / "v2" / REGISTER).read_bytes()
    clients = {}
    handles = {}
    calls = 0
    try:
        for version, role in ROLES.items():
            snap = record["versions"][version]
            assert snap["corpusSHA256"] == source_hashes(version)
            client = LibraryClient(HERE / version, "headings", None)
            clients[version] = client
            original = {}
            for step in snap["calls"]:
                response = client.call(step["tool"], step["arguments"])
                calls += 1
                assert payload_hash(response) == step["responseSHA256"]
                rows = response.get("sources", [])
                assert step["deliveredCitations"] == [r["citation"] for r in rows]
                for row in rows:
                    name, start, end = row["document"], row["start_line"], row["end_line"]
                    assert row["source_sha256"] == snap["corpusSHA256"][name]
                    lines = (HERE / version / name).read_bytes().decode("utf-8").splitlines(keepends=True)
                    assert row["text"] == "".join(lines[start - 1 : end])
                    original.setdefault(name, []).append((start, end))
                    if name == REGISTER and start <= 9 <= end:
                        handles[version] = row["reference"]
            answer = snap["answer"]
            assert role in answer and all(other not in answer for other in ROLES.values() if other != role)
            for term in ("yes", "compatib", "time", "stopped", "note", "written", "r-17"):
                assert term in answer.lower()
            cited = {}
            for filename, lo, hi in CITATION.findall(answer):
                start, end = int(lo), int(hi or lo)
                assert any(s <= start <= end <= e for s, e in original.get(filename, []))
                cited.setdefault(filename, set()).update(range(start, end + 1))
            assert 9 in cited[REGISTER] and {11, 13} <= cited[RULES]
        assert handles["v1"] != handles["v2"]
        for current, old in (("v1", "v2"), ("v2", "v1")):
            failure = clients[current].call("read_source", {"reference": handles[old]})
            assert "stale" in failure["error"] and not failure.get("sources")
    finally:
        for client in clients.values():
            client.close()
    print(f"Verified 2 approving roles, source citations, {calls} MCP calls and 2 stale-reference refusals.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--capture", type=Path, help="Directory with native --trace outputs named v1.json and v2.json")
    ap.add_argument("--out", type=Path, help="Write a new compact verified receipt when capturing")
    options = ap.parse_args()
    fixture = HERE / "receipt.json"
    if bool(options.capture) != bool(options.out):
        ap.error("--capture and --out must be used together")
    saved = capture(options.capture) if options.capture else json.loads(fixture.read_bytes())
    validate(saved)
    if options.out:
        with options.out.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(saved, ensure_ascii=False, indent=2) + "\n")
