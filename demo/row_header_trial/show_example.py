"""Generate the standalone clickable example from Luna's recorded P02 answer."""

from __future__ import annotations

import hashlib
import json
import re
from html import escape
from pathlib import Path

from fli_demo.source_context import table_cells

ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT / "records/row-header-trial-20261206"
FIXTURE = ROOT / "demo/row_header_trial/fixture"
OUTPUT = ROOT / "output/row-header-citation-example.html"
REFERENCE = re.compile(r"\[(row-[0-9a-f]{12}-[1-9]\d*)\]")


def load(path):
    return json.loads(path.read_bytes())


def excerpt(doc, line, packet, family):
    source = family["snapshots"][doc]
    path = FIXTURE / packet["family"] / "originals" / source["source"]
    data = path.read_bytes()
    assert source["sha256"] == hashlib.sha256(data).hexdigest() == family["originals"][source["source"]]["sha256"]
    text = data.decode().splitlines()[line - 1]
    assert any(
        s["document"] == doc
        and s["start_line"] <= line <= s["end_line"]
        and s["text"].splitlines()[line - s["start_line"]] == text
        for s in packet["sources"]
    )
    return text


def citation(token, packet, family):
    head, row = packet["resolutions"][token]
    doc, head_num = head.rsplit(":L", 1)
    row_doc, row_num = row.rsplit(":L", 1)
    assert doc == row_doc and int(row_num) == int(token.rsplit("-", 1)[1])
    headers = table_cells(excerpt(doc, int(head_num), packet, family))
    values = table_cells(excerpt(doc, int(row_num), packet, family))
    assert headers and len(headers) == len(values)
    labels = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    cells = "".join(f"<td>{escape(v)}</td>" for v in values)
    return (
        f'<details><summary>[{escape(token)}]</summary><div class="source"><table>'
        f"<caption>{escape(doc)} · header line {int(head_num)}, row line {int(row_num)}</caption>"
        f"<thead><tr>{labels}</tr></thead><tbody><tr>{cells}</tr></tbody></table></div></details>"
    )


def main():
    answer = next(a for a in load(RECORDS / "luna/answers.json") if a["id"] == "P02" and a["arm"] == "linked")
    packet = next(p for p in load(RECORDS / "packets.json") if p["id"] == answer["id"] and p["arm"] == answer["arm"])
    assert answer["question"] == packet["question"]
    assert answer["answer"] == answer["receipt"]["decision"]["answer"]
    assert hashlib.sha256(packet["packet"].encode()).hexdigest() == answer["packetSHA256"]
    audit = load(RECORDS / "packet-audit.json")
    assert any(q["id"] == packet["id"] and q["checkedIssued"] == len(packet["resolutions"]) for q in audit["queries"])
    family = audit["families"][packet["family"]]
    parts = []
    end = 0
    for match in REFERENCE.finditer(answer["answer"]):
        parts.extend([escape(answer["answer"][end : match.start()]), citation(match[1], packet, family)])
        end = match.end()
    assert end > 0, "The selected answer must contain an issued citation"
    parts.append(escape(answer["answer"][end:]))
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Row and header citation example</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f8f8f4;color:#1a292a;font:18px/1.55 system-ui,sans-serif}}
main{{max-width:48rem;margin:7vh auto;padding:1.5rem}}
h1{{font:600 clamp(1.8rem,5vw,2.8rem)/1.16 Georgia,serif;margin:0 0 2.25rem}}
article{{padding:1.4rem 1.6rem;background:white;border:1px solid #ccd6cf;border-radius:10px}}
h2{{font-size:.9rem;margin:0 0 .75rem;color:#445852}} section{{white-space:pre-wrap}}
details{{display:block;width:100%;margin-top:.5rem;white-space:normal}}
summary{{cursor:pointer;width:fit-content;color:#155c50;font:500 .95rem/1.6 ui-monospace,monospace;
text-decoration:underline;text-underline-offset:.2em}}
summary:focus-visible{{outline:2px solid currentColor;outline-offset:3px}}
.source{{overflow:auto;margin:.35rem 0 .8rem}} table{{border-collapse:collapse;width:100%;font-size:.95rem}}
caption{{text-align:left;font-size:.82rem;padding:.5rem 0;color:#405751}}
th,td{{text-align:left;padding:.4rem .65rem;border:1px solid #c9d5cd}} th{{background:#edf3ef}}
</style></head><body><main><h1>{escape(answer["question"])}</h1><article>
<h2>{escape(answer["model"])} answer · Select a citation to see its source.</h2>
<section>{"".join(parts)}</section></article></main></body></html>
"""
    OUTPUT.write_text(document, encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
