"""Replay every actual agent lookup against the same original records with explicit named table scopes."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from fli_demo.named_table_scopes import NamedTableScopes
from fli_demo.tabular_library_mcp import TabularServer

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "demo/section_discovery/evaluation"))
from quota_cli import digest, encode  # noqa: E402


def lookup(server, args):
    try:
        return server.call("lookup_rows", args), None
    except ValueError as e:
        return None, str(e)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("library", "record", "output"):
        p.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()
    data = json.loads(a.record.read_bytes())
    assert data["freeze"]["manifest"]["documents"] == {
        f.name: digest(f.read_bytes()) for f in (a.library / "corpus").glob("*.md")
    }
    backend = TabularServer(a.library / "corpus")
    named = NamedTableScopes(backend)
    counts = Counter()
    events = []
    for t in data["trials"]:
        for i, c in enumerate(t["calls"]):
            if c["tool"] != "lookup_rows":
                continue
            args = c["arguments"]
            original, issue = lookup(backend, args)
            actual, updated_issue = lookup(named, args)
            counts["actualLookupCalls"] += 1
            if original is not None:
                assert digest(encode(original).encode()) == c["packetSHA256"]
                assert original == actual and not updated_issue
                counts["originalSuccessIdentical"] += 1
            else:
                assert c["localRejection"] == issue
                counts["originalRejections"] += 1
            if "table" not in args:
                continue
            result = {"case": t["id"], "model": t["model"], "config": t["config"], "call": i + 1, "arguments": args}
            if actual is not None and not original:
                counts["namedScopesNowResolve"] += 1
                expected = [s["citation"] for s in actual["sources"]]
                matches = [
                    j + 1
                    for j, future in enumerate(t["calls"])
                    if j > i
                    and future["tool"] == c["tool"]
                    and {k: v for k, v in future["arguments"].items() if k != "table"}
                    == {k: v for k, v in args.items() if k != "table"}
                    and future.get("sources", []) == expected
                ]
                result.update(
                    matchedRows=actual["match"]["matchedRows"],
                    originalCitations=expected,
                    sameAsLaterActualCall=matches,
                )
                if matches:
                    counts["previousRejectionNowReturnsLaterCitations"] += 1
            elif updated_issue:
                result["explicitRejection"] = updated_issue
                counts["invalidOrAmbiguousScopeStillRejected"] += 1
            else:
                result["originalSuccessPreserved"] = True
            events.append(result)
    report = {
        "sourceRecordSHA256": digest(a.record.read_bytes()),
        "resolverSHA256": hashlib.sha256((ROOT / "src/fli_demo/named_table_scopes.py").read_bytes()).hexdigest(),
        "counts": dict(counts),
        "scopedCalls": events,
        "scope": "Offline replay of actual lookup arguments from the 72 native sessions. A matching later citation "
        "list shows what the earlier call could return. The updated tool description was never presented to these "
        "agents. This replay measures tool results only. A new model trial would measure decisions, time and tokens.",
    }
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    print(dict(counts))


if __name__ == "__main__":
    main()
