"""Build sample offline evidence reader from two genuinely saved blind-trial answers."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import tempfile
from html import escape
from pathlib import Path

from fli_demo.compact_table_citations_mcp import CompactRowServer
from fli_demo.source_context import table_cells
from fli_demo.table_evidence_archive import TableEvidenceArchive

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "demo/table_citation_lab/fixture"
RECORDS = ROOT / "records/table-citation-lab-20261206"
EXAMPLES = {
    "W02": ("Portland rainfall", ("Month", "Normal precipitation total (in)")),
    "B05": ("Penguin body mass", ("studyName", "Individual ID", "Body Mass (g)", "Comments")),
}

STYLE = """
:root {
  color-scheme:light;
  --paper:#f7f5ee;
  --card:#fffef9;
  --ink:#172b29;
  --muted:#4b625e;
  --green:#125447;
  --tint:#e5efe5;
  --rule:#d7ded4;
  --mono:"IBM Plex Mono",ui-monospace,SFMono-Regular,Consolas,monospace;
  font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  color:var(--ink);
  background:var(--paper);
}
* {
  box-sizing:border-box;
}
body {
  margin:0;
  line-height:1.52;
}
.wrap {
  width:min(1120px,100% - 3rem);
  margin:auto;
}
header {
  padding:2.5rem 0 1.3rem;
}
h1,h2,h3,h4,p {
  margin:0;
}
h1,h2.question {
  font-family:"Source Serif 4",Georgia,serif;
  font-weight:500;
  letter-spacing:-.035em;
}
h1 {
  line-height:1.08;
  font-size:clamp(2.3rem,5vw,3.6rem);
}
header p {
  color:var(--muted);
  margin-top:.6rem;
  font-size:1.04rem;
}
nav {
  display:flex;
  gap:.5rem;
  flex-wrap:wrap;
  padding:0 0 1.1rem;
  border-bottom:1px solid var(--rule);
  margin-bottom:1.3rem;
}
nav a {
  border-radius:99px;
  padding:.37rem .9rem;
  text-decoration:none;
  border:1px solid #aebfb4;
  background:var(--card);
  color:var(--green);
  font-weight:630;
  font-size:.91rem;
}
nav a[aria-current=true] {
  background:var(--green);
  color:white;
  border-color:var(--green);
}
.grid {
  display:grid;
  grid-template-columns:minmax(0,.93fr) minmax(0,1.07fr);
  gap:clamp(1.7rem,5vw,4rem);
  align-items:start;
}
.qa {
  padding:.85rem 0;
}
.label {
  display:block;
  font-size:.79rem;
  font-weight:700;
  letter-spacing:.035em;
  color:var(--muted);
  margin-bottom:.5rem;
}
h2.question {
  font-size:clamp(1.65rem,3.1vw,2.47rem);
  line-height:1.18;
}
.answer {
  border-top:1px solid var(--rule);
  margin-top:1.65rem;
  padding:1.15rem 0;
}
.answer p {
  font-size:1.12rem;
  line-height:1.62;
}
a {
  color:var(--green);
}
a:focus-visible,summary:focus-visible {
  outline:3px solid #a44b00;
  outline-offset:3px;
}
.cite {
  font:650 .88rem var(--mono);
  text-decoration:none;
  padding:.13em .28em;
  background:#e9eee7;
  color:var(--green);
  border:1px solid #a4b8a9;
  border-radius:.32em;
  white-space:nowrap;
  display:inline-block;
  line-height:1.34;
}
.cite[aria-current=true] {
  background:var(--green);
  color:white;
  border-color:var(--green);
}
.sources {
  min-width:0;
}
.evidence {
  border:1px solid var(--rule);
  border-top:4px solid var(--green);
  border-radius:.5rem;
  background:var(--card);
  overflow:hidden;
}
.evidence-head,.fields,.metadata {
  padding:1rem 1.25rem;
}
.evidence-head {
  border-bottom:1px solid var(--rule);
}
.evidence-head h3 {
  font-size:1.17rem;
  color:var(--green);
  margin-bottom:.45rem;
}
.filename {
  font:600 .9rem/1.4 var(--mono);
  overflow-wrap:anywhere;
}
.place {
  color:var(--muted);
  font-size:.9rem;
  margin:.4rem 0 .2rem;
}
.lines {
  font-size:.81rem;
  color:var(--muted);
}
table {
  border-collapse:collapse;
  width:100%;
  text-align:left;
  font-size:.95rem;
  line-height:1.35;
}
th,td {
  padding:.6rem .45rem;
  border-bottom:1px solid var(--rule);
  overflow-wrap:anywhere;
  vertical-align:top;
}
thead th {
  font-size:.78rem;
  color:var(--muted);
  border-bottom:1px solid #b5c2b7;
}
tbody th {
  font-weight:500;
  width:66%;
}
tbody td {
  font-weight:650;
  font-variant-numeric:tabular-nums;
}
.fields > table tbody tr:last-child {
  background:var(--tint);
}
details {
  font-size:.87rem;
  color:var(--muted);
}
summary {
  cursor:pointer;
  color:var(--green);
  font-weight:650;
  padding:.48rem 0;
}
details details {
  margin:0;
}
.fields details {
  margin-top:.55rem;
}
details table {
  margin-top:.4rem;
}
.metadata {
  padding-top:.2rem;
  padding-bottom:.85rem;
}
.metadata details {
  border-top:1px solid var(--rule);
}
dl {
  margin:.45rem 0;
}
dt {
  font-weight:650;
  color:var(--ink);
  margin:.5rem 0 .12rem;
}
dd {
  margin:0;
}
pre,code {
  font-family:var(--mono);
  font-size:.77rem;
  overflow-wrap:anywhere;
  white-space:pre-wrap;
  margin:.24rem 0 .8rem;
  line-height:1.4;
}
footer {
  margin:1.8rem 0 2rem;
  padding-top:.7rem;
  border-top:1px solid var(--rule);
  color:var(--muted);
  font-size:.85rem;
}
footer p {
  max-width:80ch;
  margin:.45rem 0;
}
.visually-hidden {
  position:absolute;
  width:1px;
  height:1px;
  padding:0;
  margin:-1px;
  overflow:hidden;
  clip-path:inset(50%);
  white-space:nowrap;
  border:0;
}
[hidden] {
  display:none!important;
}
@media(max-width:740px) {
  .wrap {
    width:min(100% - 2rem,38rem);
  }
  header {
    padding-top:1.45rem;
  }
  .grid {
    grid-template-columns:minmax(0,1fr);
    gap:.6rem;
  }
  .qa {
    padding:.4rem 0;
  }
  .answer {
    margin-top:1rem;
    padding:.8rem 0;
  }
  .evidence-head,.fields,.metadata {
    padding-left:.9rem;
    padding-right:.9rem;
  }
  footer {
    margin-top:1.25rem;
  }
}
@media print {
  nav,.visually-hidden {
    display:none;
  }
  .grid {
    display:block;
  }
  .evidence {
    margin:.6rem 0;
    break-inside:avoid;
  }
  .sources [hidden] {
    display:block!important;
  }
  .wrap {
    width:100%;
  }
  header {
    padding-top:0;
  }
}
"""

SCRIPT = """
(() => {
 const pages = Array.from(document.querySelectorAll('[data-case]'));
 const links = Array.from(document.querySelectorAll('a[data-route]'));
 function show() {
   const route = location.hash.slice(1);
   const chosen = links.find(link => link.dataset.route === route) || links[0];
   const active = chosen.dataset.route;
   const id = active.split('-')[0];
   for (const page of pages) page.hidden = page.dataset.case !== id;
   for (const panel of document.querySelectorAll('[data-opening]')) panel.hidden = panel.dataset.opening !== active;
   for (const link of links) {
     const current = link.closest('nav') ? link.dataset.route.startsWith(id+'-') : link.dataset.route === active;
     if (current) link.setAttribute('aria-current','true'); else link.removeAttribute('aria-current');
   }
   const panel = document.querySelector('[data-opening="'+active+'"]');
   const label = panel.querySelector('h3').textContent + ', ' + panel.querySelector('.filename').textContent;
   document.querySelector('[role="status"]').textContent = label;
 }
 for (const link of links) {
   link.addEventListener('click', event => {
     if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
     event.preventDefault();
     if (location.hash !== link.hash) history.pushState(null, '', link.hash);
     show();
   });
 }
 addEventListener('popstate', show);
 addEventListener('hashchange', show);
 show();
})();
"""


def checked_examples():
    with gzip.open(RECORDS / "luna/traces.json.gz", "rt") as f:
        traces = {x["id"]: x for x in json.load(f) if x["arm"] == "compact"}
    examples = []
    with tempfile.TemporaryDirectory(prefix="table-evidence-page-") as tmp:
        for key, (title, focus) in EXAMPLES.items():
            record = traces[key]
            family = record["family"]
            folder = CORPUS / family / "originals"
            library_id = "transfer-" + family
            binding = record["binding"]["saved"]
            assert binding["answer"] == record["answer"] and not binding["unresolved"]
            if key == "W02":
                db = RECORDS / "storage/example.sqlite"
                answer_id = json.loads((RECORDS / "storage/example.json").read_bytes())["answerId"]
            else:
                db = Path(tmp) / (family + ".sqlite")
                reader = CompactRowServer(folder, library_id=library_id)
                try:
                    with TableEvidenceArchive(db, library_id) as archive:
                        answer_id = archive.save(reader, binding)
                finally:
                    reader.library.db.close()
                    if reader.grid:
                        reader.grid.db.close()
            # The read side runs on a separate connection with only the partition, answer ID and alias.
            with TableEvidenceArchive(db, library_id) as archive:
                assert archive.open_answer(answer_id) == binding
                openings = {a: archive.open(answer_id=answer_id, citation=a) for a in binding["citations"]}
            for alias, receipt in openings.items():
                assert receipt["citation"] == binding["citations"][alias]
                for evidence in receipt["sources"]:
                    body = (folder / evidence["document"]).read_bytes()
                    assert hashlib.sha256(body).hexdigest() == evidence["source_sha256"]
                    assert evidence["start_line"] == evidence["end_line"]
                    assert body.splitlines(keepends=True)[evidence["start_line"] - 1].decode() == evidence["text"]
            examples.append(
                dict(
                    key=key,
                    title=title,
                    focus=focus,
                    record=record,
                    binding=binding,
                    openings=openings,
                    library_id=library_id,
                    aid=answer_id,
                    provenance=json.loads((folder.parent / "provenance.json").read_bytes()),
                )
            )
    return examples


def table(fields):
    return (
        '<table><thead><tr><th scope="col">Column header</th><th scope="col">Printed value</th></tr></thead><tbody>'
        + "".join(f'<tr><th scope="row">{escape(k)}</th><td>{escape(v)}</td></tr>' for k, v in fields)
        + "</tbody></table>"
    )


def evidence(x, alias, receipt):
    h, r = receipt["sources"]
    key = x["key"]
    cols = table_cells(h["text"])
    vals = table_cells(r["text"])
    fields = list(zip(cols, vals, strict=True))
    focused = [(k, dict(fields)[k]) for k in x["focus"]]
    route = f"{key}-{alias}"
    return f"""
<article class="evidence" id="{route}" data-opening="{route}" aria-labelledby="heading-{route}">
  <div class="evidence-head">
    <h3 id="heading-{route}">Evidence for [{alias}]</h3>
    <div class="filename">{escape(h["document"])}</div>
    <div class="place">{escape(h["heading_path"][-1])}</div>
    <div class="lines">Header on line {h["start_line"]} · Row on line {r["start_line"]}</div>
  </div>
  <div class="fields">
    {table(focused)}
    <details><summary>All {len(fields)} source fields</summary>{table(fields)}</details>
  </div>
  <div class="metadata">
    <details><summary>Original lines</summary>
      <dl><dt>Header · line {h["start_line"]}</dt><dd><pre>{escape(h["text"])}</pre></dd>
      <dt>Row · line {r["start_line"]}</dt><dd><pre>{escape(r["text"])}</pre></dd></dl>
    </details>
    <details><summary>Library and source revision</summary><dl>
      <dt>Library</dt><dd><code>{escape(x["library_id"])}</code></dd>
      <dt>Source file SHA-256</dt><dd><code>{escape(h["source_sha256"])}</code></dd>
      <dt>Canonical citation</dt><dd><code>{escape(receipt["citation"])}</code></dd>
      <dt>Saved answer</dt><dd><code>{escape(x["aid"])}</code></dd>
      <dt>Publisher</dt><dd>{escape(x["provenance"]["publisher"])}.
      <a href="{escape(x["provenance"]["source"], quote=True)}">Dataset information</a></dd>
    </dl></details>
  </div>
</article>"""


def linked_answer(x):
    def cite(match):
        alias = match[1]
        assert alias in x["openings"]
        route = f"{x['key']}-{alias}"
        return (
            f'<a class="cite" href="#{route}" data-route="{route}" aria-controls="{route}" '
            f'aria-label="Open evidence for {alias}">[{alias}]</a>'
        )

    return re.sub(r"\[(R\d+)\]", cite, escape(x["binding"]["answer"]))


def build():
    examples = checked_examples()
    nav, sections = [], []
    for x in examples:
        route = x["key"] + "-" + next(iter(x["openings"]))
        nav.append(f'<a href="#{route}" data-route="{route}" aria-controls="case-{x["key"]}">{escape(x["title"])}</a>')
        panels = "".join(evidence(x, a, r) for a, r in x["openings"].items())
        sections.append(f"""
<section class="grid" id="case-{x["key"]}" data-case="{x["key"]}" aria-labelledby="question-{x["key"]}">
  <div class="qa"><span class="label">Question</span>
  <h2 class="question" id="question-{x["key"]}">{escape(x["record"]["question"])}</h2>
  <div class="answer"><span class="label">Saved answer · {escape(x["record"]["model"])}</span>
  <p>{linked_answer(x)}</p></div></div>
  <div class="sources">{panels}</div>
</section>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Open the evidence · Table citation reader</title><style>{STYLE}</style></head><body>
<main class="wrap"><header><h1>Open the evidence</h1>
<p>Select a citation in the answer to see the exact table row and its column headers.</p></header>
<nav aria-label="Choose an example">{"".join(nav)}</nav>
{"".join(sections)}
<span class="visually-hidden" role="status" aria-live="polite"></span>
<footer><details><summary>About this offline demo</summary>
<p>These two answers came from the blind NOAA and Palmer table trial. Each short label belongs to its saved answer.
Its permanent citation identifies the library, file revision and source row.</p>
<p>The page builder reopened the saved citations through the local archive and checked the header and row
against the original Markdown file bytes. This snapshot embeds those verified excerpts and works offline.
Copies retain the embedded evidence after live access changes.</p>
</details></footer></main><script>{SCRIPT}</script></body></html>
"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "docs/assets/table-citation-demo.html")
    cli.add_argument(
        "--verify", action="store_true", help="Check source evidence and reproduce the published page byte for byte"
    )
    opts = cli.parse_args()
    html = build()
    if opts.verify:
        if opts.output.read_bytes() != html.encode():
            cli.exit(1, "The published page differs from its verified sources.\n")
        print("Both answers and all three source openings reproduce the published page.")
    else:
        opts.output.parent.mkdir(parents=True, exist_ok=True)
        opts.output.write_text(html, encoding="utf-8")
        print(opts.output)


if __name__ == "__main__":
    main()
