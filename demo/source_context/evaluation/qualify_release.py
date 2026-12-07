"""Verify and bind the offline demonstration, source audit, private evidence and final regression results."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from archive_local_evidence import verify as verify_private

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from bundle_demo import COMPARISON, OUTPUT, PACK, verify_zip  # noqa: E402


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def passed_tests(log):
    result = log.read_text().splitlines()[-1]
    m = re.fullmatch(r"(\d+) passed(?:, (\d+) warnings?)? in ([\d.]+)s(?: \([^)]*\))?", result)
    if not m:
        raise ValueError("Missing clean pytest summary in " + log.name)
    return {"passed": int(m[1]), "warnings": int(m[2] or 0), "seconds": float(m[3]), "logSHA256": sha(log)}


def command(args):
    execution = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, check=True)
    return execution.stdout.strip()


def portable_lookup(run, store):
    server = store / "mcp_reader.py"
    assert sha(server) == sha(HERE / "standalone_store" / server.name)
    config = json.loads(run([sys.executable, "-I", "-S", server, "--client-config"]))["mcpServers"]["worksheet-cells"]
    assert Path(config["command"]).resolve() == Path(sys.executable).resolve()
    assert config["args"] == ["-I", "-S", str(server.resolve())]
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "relocated-demo", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "read_worksheet_cells",
                "arguments": {"workbook": "census25-chg.xlsx", "row": "South Dakota", "columns": ["P", "R"]},
            },
        },
    ]
    stdin = "".join(json.dumps({"jsonrpc": "2.0", **x}) + "\n" for x in messages)
    replies = [json.loads(s) for s in run([config["command"], *config["args"]], stdin).splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3]
    assert "read_worksheet_cells" in {t["name"] for t in replies[1]["result"]["tools"]}
    result = replies[2]["result"]
    assert not result.get("isError") and result["structuredContent"] == json.loads(result["content"][0]["text"])
    return result["structuredContent"]


def relocated_examples(path):
    """Use only the ZIP's data files, from a working directory unrelated to the repository."""
    with tempfile.TemporaryDirectory() as tmp, ZipFile(path) as archive:
        work = Path(tmp)
        delivered = work / "sample file library"
        for member in archive.namelist():
            if member.startswith(("storage/", "originals/")):
                archive.extract(member, delivered)
        store = delivered / "storage"
        sql = store / "south-dakota.sql"
        database = store / "worksheet-cells.sqlite"
        originals = delivered / "originals"
        # Authenticate executable inputs against the checked-out code before running the example.
        source = HERE / "standalone_store"
        assert sha(sql) == sha(source / sql.name)
        assert sha(store / "verify_store.py") == sha(source / "verify_store.py")

        def run(args, stdin=None):
            return subprocess.run(args, input=stdin, cwd=work, text=True, capture_output=True, check=True).stdout

        check = run(
            [
                sys.executable,
                "-I",
                "-S",
                store / "verify_store.py",
                "--verify",
                "--originals",
                originals / "census",
                originals / "earlier-census",
            ]
        )
        assert "Original XML cells checked." in check
        values = json.loads(run(["sqlite3", "-readonly", "-json", database], sql.read_text()))
        ask = [sys.executable, HERE / "ask.py"]
        args = {"row": "South Dakota", "workbooks": ["census25-chg.xlsx.md"], "columns": ["P", "R"]}
        cells = json.loads(
            run([*ask, originals / "census", "--worksheet-store", database, "--cells", json.dumps(args), "--json"])
        )
        for native, stored in zip(values, cells["cells"], strict=True):
            assert (native["cell"], native["value"], native["full_header_path"]) == (
                stored["cell"],
                stored["value"],
                " > ".join(stored["headers"]),
            )
        assert [(row["cell"], row["value"]) for row in values] == [("P52", "7984"), ("R52", "48438")]
        question = (
            "The FY2022 master has more than one destination named Rochester. "
            "Which state and January lodging amount does each entry give?"
        )
        rates = json.loads(run([*ask, originals / "historical-editions", question, "--json"]))
        hits = rates["structured"]["indexedRows"]["rows"]
        rows = {r["nativeRange"]: rates["matchingSourceText"][r["rowCitation"]] for r in hits}
        assert set(rows) == {"A369:H369", "A467:H467"}
        assert "| MN | Rochester |" in rows["A369:H369"] and "| 133 |" in rows["A369:H369"]
        assert "| NY | Rochester |" in rows["A467:H467"] and "| 114 |" in rows["A467:H467"]
        result = {"sqlAndStoredCells": values, "physicalGsaRows": rows, "worksheetVerifier": check.splitlines()}
        packet = portable_lookup(run, store)
        assert packet["cells"] == cells["cells"]
        assert packet["context"] == cells["worksheetStore"]["context"]
        result["standaloneMcpResponse"] = packet
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("browser", "tests-log", "demo-tests-log", "private", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    opts = parser.parse_args()
    pack = verify_zip(PACK)
    private = verify_private(opts.private)
    browser = json.loads(opts.browser.read_bytes())
    assert browser["htmlSHA256"] == sha(OUTPUT)
    assert (browser["clientErrors"], browser["externalRequests"], browser["mobileWidth"]) == (0, 0, 390)
    assert (browser["responses"], browser["panels"]) == (pack["answers"], pack["panels"])
    assert browser["questionEntries"] == pack["questionEntries"] and browser["exampleLinks"] >= 4
    checks = ROOT / "records"
    audit_file = checks / "local-context-prose-integrity-20261203.json"
    audit = json.loads(audit_file.read_bytes())
    report = ROOT / "docs/automatic-source-context-20261203.md"
    assert audit["documents"][report.name]["documentSHA256"] == sha(report)
    tradeoffs = checks / "local-context-tradeoffs-20261203.json"
    assert json.loads(tradeoffs.read_bytes())["viewerSummarySHA256"] == sha(COMPARISON)
    timing_file = checks / "local-census-portable-mcp-timing-20261203.json"
    portable_timing = json.loads(timing_file.read_bytes())
    assert portable_timing["zipSHA256"] == pack["sha256"]
    soak = checks / "local-context-lifecycle-soak-20261203.json"
    stability = json.loads(soak.read_bytes())
    assert stability["state"] == "completed"
    assert stability["elapsedSeconds"] + 0.05 >= stability["requestedSeconds"]
    assert all(stability["counts"][k] > 0 for k in ("publication", "warmSearch", "exactRead", "retiredHandleFences"))
    lint = command(["sh", "scripts/dev", "lint"])
    privacy = json.loads(command(["sh", "scripts/dev", "privacy"]))
    assert privacy["passed"] and not privacy["findings"] and not command(["git", "diff", "--check"])
    studies = json.loads(COMPARISON.read_bytes())["studies"]
    scores = {}
    featured = ["earlier-census", "editions", "edition-agents", "census", "cell-citation-choice", "indexed-live"]
    if "period-answers" in studies:
        featured.append("period-answers")
    for key in featured:
        s = studies[key]
        record = checks / s["record"]
        assert sha(record) == s["sha"]
        scores[key] = {
            "record": record.name,
            "sha256": s["sha"],
            "fullySupported": {
                m: {k: [v["pass"], v["n"]] for k, v in methods.items()} for m, methods in s["scores"].items()
            },
        }
    result = {
        "shareableBundle": pack,
        "relocatedBundleExamples": relocated_examples(PACK),
        "privateArchive": private,
        "offlineBrowser": browser,
        "repositoryTests": passed_tests(opts.tests_log),
        "demoEntryPointTests": passed_tests(opts.demo_tests_log),
        "lint": lint.splitlines(),
        "privacy": privacy,
        "diffWhitespaceCheck": "passed",
        "lifecycleSoak": {
            "record": soak.name,
            "sha256": sha(soak),
            "completedSeconds": stability["elapsedSeconds"],
            "checkCounts": stability["counts"],
        },
        "selectedScorecards": scores,
        "independentSourceAudit": {"file": audit_file.name, "sha256": sha(audit_file)},
        "portableToolTiming": {"file": timing_file.name, "sha256": sha(timing_file)},
        "reportSHA256": sha(report),
        "azureRequests": 0,
        "azureSpendUSD": 0,
    }
    opts.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("shareableBundle", "repositoryTests", "demoEntryPointTests")}, indent=2))


if __name__ == "__main__":
    main()
