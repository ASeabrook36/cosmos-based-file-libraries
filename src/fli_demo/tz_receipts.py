"""Bind each release-specific time conversion to the original source rows used for that timestamp."""

import argparse
import json
import re
from pathlib import Path

from .section_mcp import encoded, serve
from .tz_mcp import DEFAULT, TimeServer
from .tz_source import require, sha

TAG = re.compile(r"\[(tzr-[a-f0-9]{16})\]")
TAG_LIKE = re.compile(r"(?i)\btzr-[a-z0-9]+")


def handle_for(body):
    material = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "tzr-" + sha(material)[:16]


def receipt_body(packet, item, source_rows):
    calculation = packet["calculation"]
    return {
        "release": calculation["release"],
        "zone": calculation["zone"],
        "canonicalZone": calculation["canonicalZone"],
        "direction": calculation["direction"],
        "result": item,
        "publisherArchiveSHA256": packet["receipt"]["publisherArchiveSHA256"],
        "compilerInputSHA256": packet["receipt"]["compilerInputSHA256"],
        "zoneObjectSHA256": packet["receipt"]["zoneObjectSHA256"],
        "sourceRows": source_rows,
    }


def bind_results(packet, compiled):
    """Reevaluate one input at a time to isolate active rows from the outer batch's union."""
    calculation = packet["calculation"]
    release = compiled.release
    records = {(rec.file, rec.line): rec for rec in release.records}
    delivered = {(s["document"], n) for s in packet["sources"] for n in range(s["start_line"], s["end_line"] + 1)}
    result_rows, bundles = [], {}
    for item in calculation["results"]:
        one = compiled.convert(calculation["zone"], calculation["direction"], [item["input"]])
        require(one["calculation"]["results"] == [item], "Batched and individual conversions differ")
        coordinates = {(s["document"], n) for s in one["sources"] for n in range(s["start_line"], s["end_line"] + 1)}
        require(coordinates <= delivered, "Result evidence absent from the delivered calculation")
        source_rows = []
        for coordinate in sorted(coordinates & records.keys()):
            r = records[coordinate]
            source_rows.append(
                {
                    "citation": f"{r.file}:L{r.line}-L{r.line}",
                    "kind": r.kind,
                    "member": release.members[r.file],
                    "upstreamLine": r.original,
                    "sourceSHA256": release.files[r.file],
                }
            )
        require(any(r["kind"] == "Zone" for r in source_rows), "Conversion has no active zone evidence")
        body = receipt_body(packet, item, source_rows)
        handle = handle_for(body)
        require(handle not in bundles or bundles[handle] == body, "Result receipt identifier collision")
        bundles[handle] = body
        result_rows.append({**item, "citeResult": "[" + handle + "]"})
    # Each entry gives original rows; result fields and release hashes already occur in the same packet.
    public = {k: v["sourceRows"] for k, v in bundles.items()}
    return {**packet, "calculation": {**calculation, "results": result_rows}, "resultSources": public}


def resolve_answer(answer, packets):
    """Expand only a citation the reader explicitly placed. Claims and their original position remain intact."""
    mapping = {}
    for p in packets:
        bundles = p.get("resultSources")
        if bundles is None:
            continue
        seen = set()
        for result in p["calculation"]["results"]:
            match = TAG.fullmatch(result.get("citeResult", ""))
            require(match and match[1] in bundles, "A result references an undelivered source receipt")
            handle = match[1]
            rows = bundles[handle]
            body = receipt_body(p, {k: v for k, v in result.items() if k != "citeResult"}, rows)
            require(handle_for(body) == handle, "Result values or source rows differ from receipt")
            references = tuple(x["citation"] for x in rows)
            require(handle not in mapping or mapping[handle] == references, "Conflicting delivered receipts")
            mapping[handle] = references
            seen.add(handle)
        require(seen == bundles.keys(), "A source receipt does not belong to a delivered result")
    used = []

    def replace(match):
        handle = match[1]
        if handle not in mapping:
            return match[0]
        used.append(handle)
        return " ".join("[" + ref + "]" for ref in mapping[handle])

    rendered = TAG.sub(replace, answer)
    issue = "Unknown or malformed conversion receipt" if TAG_LIKE.search(rendered) else None
    return rendered, used, issue


class ReceiptServer(TimeServer):
    def __init__(self, study, enabled, zic="zic", limit=4):
        super().__init__(study, True, zic, limit)
        self.enabled = enabled
        desc, props, required = self.tools["convert_time"]
        self.tools["convert_time"] = (
            desc + " When an individual result supplies citeResult, copy that citation next to the claim it supports.",
            props,
            required,
        )

    def call(self, name, args):
        packet = super().call(name, args)
        if name == "convert_time" and self.enabled:
            return bind_results(packet, self.releases[args["release"]])
        return packet


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, default=DEFAULT)
    p.add_argument("--zic", default="zic")
    p.add_argument("--ordinary-citations", action="store_true")
    p.add_argument("--request", type=json.loads)
    a = p.parse_args()
    server = ReceiptServer(a.study, not a.ordinary_citations, a.zic)
    if a.request is None:
        serve(server)
    else:
        print(encoded(server.call("convert_time", a.request)))


if __name__ == "__main__":
    main()
