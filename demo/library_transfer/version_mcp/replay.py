"""Run two independent MCP processes over the eight bundled original statutory snapshots."""

import argparse
import json
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

from .example_files import EXAMPLE


def session(calls, flags=()):
    init = dict(protocolVersion="2025-06-18", clientInfo=dict(name="edition-replay", version="1"), capabilities={})
    reqs = [
        dict(id=1, method="initialize", params=init),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/list"),
    ]
    reqs.extend(
        dict(id=i, method="tools/call", params=dict(name=name, arguments=args))
        for i, (name, args) in enumerate(calls, 3)
    )
    wire = "".join(json.dumps(dict(jsonrpc="2.0", **r)) + "\n" for r in reqs)
    proc = subprocess.run(
        [sys.executable, "-m", "demo.library_transfer.version_mcp.service", *flags],
        input=wire,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
        timeout=180,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [r["id"] for r in replies] == [r["id"] for r in reqs if "id" in r]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    tools = [t["name"] for t in replies[1]["result"]["tools"]]
    out = []
    for item in replies[2:]:
        result = item["result"]
        assert not result["isError"], result
        data = result["structuredContent"]
        assert json.loads(result["content"][0]["text"]) == data
        out.append(data)
    return tools, out


def run(with_search=False):
    titles = ["Finance Act 2003 - Part 1", "Finance Act 2003 - Schedule 10 Part 1"]
    dates = [
        ["2003-04-09", "2003-07-10", "2003-10-01", "2026-04-01"],
        ["2003-07-10", "2007-07-19", "2009-04-01", "2019-02-12"],
    ]
    plans = [("list_versions", {"title": title}) for title in titles]
    plans.extend(
        [
            ("list_versions", {"document": "reading-note.txt"}),
            ("list_versions", {"title": "Part 1"}),
            ("list_versions", {"title": titles[0], "limit": 2}),
        ]
    )
    with tempfile.TemporaryDirectory(prefix="library-edition-") as temp:
        flags = ["--with-search", "--cache", str(Path(temp) / "vecs.sqlite")] if with_search else []
        if with_search:
            plans.extend(
                [
                    (
                        "search_library",
                        dict(query="standalone ordinary passage search", document="reading-note.txt", max_tokens=160),
                    ),
                    (
                        "search_library",
                        dict(
                            query="Excise duties",
                            document="corpus/finance_act_2003/part_1/part_1_2003-04-09.md",
                            max_tokens=160,
                        ),
                    ),
                ]
            )
        tools, first = session(plans, flags)
        ordinary = first[2]
        assert ordinary["status"] == first[3]["status"] == "no_verified_series"
        assert first[4]["nextOffset"] == 2
        if with_search:
            note, hit = first[5:7]
            assert "standalone" in note["evidence"] and "versionSeriesId" not in note["documents"][0]
            assert len(hit["documents"]) == 1 and hit["documents"][0]["versionSeriesId"] == first[0]["seriesId"]
        inventories = first[:2]
        for group, expected in zip(inventories, dates, strict=True):
            assert group["indexedRevisions"] == len(expected) and group["order"] == "sourceEditionDate ascending"
            assert [r["sourceEditionDate"] for r in group["revisions"]] == expected
            assert all(r["observedAt"] is None for r in group["revisions"])
        assert len({g["canonicalSource"] for g in inventories}) == 2
        assert len({g["seriesId"] for g in inventories}) == 2
        head = inventories[0]["revisions"][0]
        document = "corpus/finance_act_2003/part_1/part_1_2003-04-09.md"
        next_calls = [
            (
                "list_versions",
                {
                    "series_id": inventories[0]["seriesId"],
                    "offset": 2,
                    "limit": 2,
                    "inventory_revision": first[4]["inventoryRevision"],
                },
            ),
            ("list_versions", {"document": document}),
            ("open_version", {"address": head["address"], "start_char": 150, "max_chars": 160}),
        ]
        for group in inventories:
            next_calls.extend(("open_version", {"address": r["address"]}) for r in group["revisions"])
        _, second = session(next_calls)
        assert first[4]["revisions"] + second[0]["revisions"] == inventories[0]["revisions"]
        assert second[1] == inventories[0]
        body = (EXAMPLE / "originals" / document).read_bytes().decode()
        assert second[2]["text"] == body[150:310]
        verified_headers = []
        for opening in second[3:]:
            r = opening["revision"]
            data = (EXAMPLE / "originals" / r["document"]).read_bytes()
            assert sha256(data).hexdigest() == r["sha256"]
            original = data.decode()
            assert original[opening["startChar"] : opening["endChar"]] == opening["text"]
            assert opening["text"] == "".join(original.splitlines(keepends=True)[:4])
            assert "Source: " + r["source"] in opening["text"] and "Version: " + r["versionLabel"] in opening["text"]
            verified_headers.append(
                dict(
                    address=r["address"],
                    source=r["source"],
                    file=r["document"],
                    sha256=r["sha256"],
                    header=opening["text"],
                    startChar=opening["startChar"],
                    endChar=opening["endChar"],
                )
            )
        assert len(set(r["address"] for r in verified_headers)) == 8
    return dict(
        tools=tools,
        manifestSHA256=first[0]["inventoryRevision"],
        series=[
            dict(title=g["title"], id=g["seriesId"], canonicalSource=g["canonicalSource"], indexedEditionDates=ds)
            for g, ds in zip(inventories, dates, strict=True)
        ],
        ordinaryDocument=ordinary,
        shortTitle=first[3],
        restartedHeaderReads=verified_headers,
        bodySliceReopened=True,
        resultSpansVerified=9,
        pagingVerified=True,
        ordinaryHybridSearchVerified=with_search,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-search", action="store_true")
    parser.add_argument("--save", type=Path)
    flags = parser.parse_args()
    result = run(flags.with_search)
    if flags.save:
        raw = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        if flags.save.exists() and flags.save.read_text() != raw:
            raise ValueError("Different existing replay receipt")
        flags.save.parent.mkdir(exist_ok=True, parents=True)
        flags.save.write_text(raw, encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "restartedHeaderReads"}, indent=2))
