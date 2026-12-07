"""Build a self-contained, offline comparison from a recorded pair of worksheet answers."""

import argparse
import hashlib
import json
import os
import re
from html import escape
from pathlib import Path
from urllib.parse import quote

from fli_demo.worksheet_cell_receipts import anchors

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "demo/source_context/cell_citation_transfer"
OUTPUT = ROOT / "output/worksheet-citation-example.html"
PERIOD_OUTPUT = ROOT / "output/worksheet-citation-period-example.html"
RECORD = ROOT / "records/local-context-cell-citation-transfer-20261204.json"
COVERAGE = ROOT / "records/local-context-cell-citation-coverage-20261204.json"
SPELLING = ROOT / "records/local-context-cell-citation-coverage-spelling-20261204.json"
LINE = re.compile(r"(.+\.md):L(\d+)(?:[-–]L?(\d+))?")
SHORT = re.compile(r"(\s*[,;]\s*)(L\d+(?:[-–]L?\d+)?)")
CSS = """
:root{color-scheme:light;--ink:#1a302c;--muted:#49615b;--edge:#cfdbd5;--moss:#275c49;--paper:#f4f6f1}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);font:16px/1.55 Inter,system-ui,sans-serif;color:var(--ink)}
main{max-width:78rem;margin:0 auto;padding:clamp(1rem,4vw,3.2rem)}
h1,h2,h3,p{margin:0}h1{font:500 clamp(2.3rem,5.5vw,4.6rem)/1.05 "PT Serif",Georgia,serif;letter-spacing:-.04em}
header{max-width:57rem}header p{color:var(--muted);margin:.9rem 0}
h2{font:500 clamp(1.55rem,2.5vw,2.25rem)/1.23 "PT Serif",Georgia,serif}
h3{font-size:1.15rem}.question{margin:2rem 0 1.3rem;padding-top:1.3rem;border-top:1px solid var(--edge)}
.compare{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}
article{background:#fff;border:1px solid var(--edge);border-radius:.65rem;padding:clamp(.95rem,2vw,1.5rem);min-width:0}
.outcome{font-size:.88rem;margin:.2rem 0 .8rem;font-weight:650;color:#73602b}.pass{color:var(--moss)}
.answer{white-space:pre-wrap;overflow-wrap:anywhere;padding-bottom:1.15rem}
a,summary{color:#1e584b}a{ text-underline-offset:.18em }a:hover,summary:hover{color:#12392d}
details{border-top:1px solid var(--edge);padding:.75rem 0}details:target{background:#f3f8f2}
summary{cursor:pointer;font-size:.88rem;overflow-wrap:anywhere}details p{margin:.6rem 0}
table{width:100%;border-collapse:collapse;font-size:.85rem;margin:.75rem 0}
.results{max-width:42rem;margin-top:1.4rem}.results caption{font-size:1rem;font-weight:650;color:var(--ink)}
caption{text-align:left;color:var(--muted);padding-bottom:.3rem}
th,td{padding:.35rem .45rem;text-align:left;vertical-align:top;border-bottom:1px solid var(--edge)}
th{font-weight:600}td,code{overflow-wrap:anywhere}code{font-size:.82rem}
.lines{padding:0;list-style:none}
.lines li{display:grid;grid-template-columns:2.6rem minmax(0,1fr);gap:.3rem;margin:.55rem 0}
.lines li span,.note{color:var(--muted);font-size:.87rem}.note{margin-top:1.1rem}
a:focus-visible,summary:focus-visible{outline:2px solid var(--moss);outline-offset:3px}
@media(max-width:760px){.compare{grid-template-columns:1fr}}
"""


def link_to(target, out):
    return escape(quote(os.path.relpath(target, out.parent), safe="/"), quote=True)


def participants(record, scores, question, model):
    pairs = {}
    for trial in record["trials"]:
        if (question and trial["id"] != question) or (model and trial["model"] != model):
            continue
        score = scores[trial["id"], trial["model"], trial["method"]]
        pairs.setdefault((trial["id"], trial["model"]), {})[trial["method"]] = {**trial, "score": score}
    eligible = []
    for q in record["questions"]:
        for (key, name), row in sorted(pairs.items()):
            if key != q["id"] or set(row) != {"current", "combined"}:
                continue
            a, b = row["current"], row["combined"]
            before, after = a["score"], b["score"]
            gain = not before["fullySupported"] and after["fullySupported"]
            copied = len(after["usedTokens"])
            rank = (not gain, copied == 0, len(after["claims"]) != 1, copied != 1, not before["allFactsCorrect"])
            eligible.append((rank, q, name, a, b))
    if not eligible:
        raise ValueError("No paired answer for this question and model")
    _, q, name, a, b = min(eligible, key=lambda x: x[0])
    return q, name, a, b


def answer_text(raw, citations, prefix):
    """Preserve raw characters, including same-file shorthand, while making each citation clickable."""
    ids = {c["locator"]: f"{prefix}-{escape(k)}" for k, c in citations.items()}
    if not ids:
        return escape(raw)
    literals = re.compile("|".join(re.escape(k) for k in sorted(ids, key=len, reverse=True) if k))

    def anchor(locator, printed):
        return f'<a href="#{ids[locator]}">{escape(printed)}</a>'

    items = []
    end = 0
    for ref in literals.finditer(raw):
        if ref.start() < end:
            continue
        token = ref.group()
        items.extend([escape(raw[end : ref.start()]), anchor(token, token)])
        end = ref.end()
        full = LINE.fullmatch(token)
        while full and (short := SHORT.match(raw, end)):
            expanded = full[1] + ":" + short[2]
            if expanded not in ids:
                break
            items.extend([escape(short[1]), anchor(expanded, short[2])])
            end = short.end()
    return "".join(items) + escape(raw[end:])


def original(name, expected, study):
    if Path(name).name != name:
        raise ValueError("Invalid workbook name")
    path = study / "originals" / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Workbook bytes differ from the study record")
    return path


def citation_details(item, tag, prefix, proofs, signatures, study, out):
    locator, evidence = item["locator"], item["evidence"]
    if not evidence:
        content = "<p>The recorded reader could not resolve this citation.</p>"
    elif locator in proofs:
        p = proofs[locator]
        if p["citation"] != locator or p["document"] != evidence["document"]:
            raise ValueError("Citation does not match its recorded resolution")
        path = original(p["workbook"], p["workbookSHA256"], study)
        values = [
            ("Value", p["cell"]),
            ("Row label", p["row"]),
            *(("Column header", x) for x in p["headers"]),
            *(("Row header", x) for x in p["rowHeaders"]),
            *(("Title", x) for x in p["title"]),
            *(("Release", x) for x in p["release"]),
        ]
        actual = {tuple(x) for x in evidence["coordinates"]}
        if {tuple(cell) for _, cell in values} != actual:
            raise ValueError("Recorded proof and answer citation quote different coordinates")
        rows = "".join(
            f"<tr><td>{role}</td><td><code>{escape(coord)}</code></td><td>{escape(text)}</td></tr>"
            for role, (coord, text) in values
        )
        content = (
            f"<table><caption>{escape(p['worksheet'])} worksheet</caption>"
            "<thead><tr><th>Source</th><th>Cell</th><th>Printed text</th></tr></thead>"
            f'<tbody>{rows}</tbody></table><a href="{link_to(path, out)}">Open {escape(path.name)}</a>'
        )
    else:
        spec = LINE.fullmatch(locator)
        if not spec or spec[1] != evidence["document"] or Path(spec[1]).name != spec[1]:
            raise ValueError("Invalid recorded line citation")
        first, last = int(spec[2]), int(spec[3] or spec[2])
        doc = spec[1]
        source = (study / "corpus" / doc).read_text().splitlines()
        if first < 1 or last < first or last > len(source):
            raise ValueError("Recorded citation is out of range")
        lines = source[first - 1 : last]
        coords = sorted([ref, val] for line in lines for ref, val in anchors(line))
        if sorted(evidence["coordinates"]) != coords:
            raise ValueError("Recorded citation differs from the worksheet lines")
        name = doc.removesuffix(".md")
        key = str((study / "originals" / name).relative_to(ROOT))
        path = original(name, signatures[key], study)
        rows = "".join(f"<li><span>L{i}</span><code>{escape(t)}</code></li>" for i, t in enumerate(lines, first))
        content = f'<ul class="lines">{rows}</ul><a href="{link_to(path, out)}">Open {escape(name)}</a>'
    return f'<details id="{prefix}-{escape(tag)}"><summary>{escape(locator)}</summary>{content}</details>'


def panel(title, trial, proofs, signatures, study, out):
    arm = trial["method"]
    score = trial["score"]
    if score["fullySupported"]:
        status = "Fully supported answer"
    elif score["allFactsCorrect"] and not score["materialExtra"]:
        status = "Correct answer with incomplete support"
    else:
        status = "Did not pass all checks"
    details = "".join(
        citation_details(v, k, arm, proofs, signatures, study, out) for k, v in trial["citations"].items()
    )
    raw = answer_text(trial["answer"], trial["citations"], arm)
    return (
        f'<article><h3>{title}</h3><p class="outcome {"pass" if score["fullySupported"] else ""}">{status}</p>'
        f'<div class="answer">{raw}</div>{details}</article>'
    )


def render(record_path, coverage_path, out, question=None, model=None, study=STUDY, spelling_path=SPELLING):
    record = json.loads(record_path.read_bytes())
    coverage = json.loads(coverage_path.read_bytes())
    if record["freezeSHA256"] != coverage["freezeSHA256"]:
        raise ValueError("The answer record and the coverage audit must share the same frozen trial")
    spelling = json.loads(spelling_path.read_bytes()) if spelling_path and spelling_path.is_file() else None
    if spelling and record["freezeSHA256"] != spelling["freezeSHA256"]:
        raise ValueError("The punctuation audit must use the same frozen trial")
    scores = {(s["id"], s["model"], s["method"]): s for s in coverage["answers"]}
    q, model, current, combined = participants(record, scores, question, model)
    proofs = record["resolutions"][q["id"]]
    a = panel("Current date reader", current, {}, record["files"], study, out)
    b = panel("Date reader with cell citations", combined, proofs, record["files"], study, out)
    totals = []
    for name, group in coverage["summary"].items():
        cells = "".join(
            f"<td>{group[arm]['fullySupported']} / {group[arm]['n']}</td>" for arm in ("current", "combined")
        )
        if spelling:
            extra = spelling["summary"][name]["combined"]
            if extra["n"] != group["combined"]["n"]:
                raise ValueError("The punctuation audit covers different answers")
            cells += f"<td>{extra['fullySupported']} / {extra['n']}</td>"
        totals.append(f'<tr><th scope="row">{escape(name)}</th>{cells}</tr>')
    extra_header = "<th>After punctuation repair</th>" if spelling else ""
    extra_note = (
        f'<p class="note">The <a href="{link_to(spelling_path, out)}">separate punctuation review</a> '
        "rescored the same answers after allowing an exact issued cell ID in other citation brackets. "
        "The example below shows the original trial.</p>"
        if spelling
        else ""
    )
    before, after = current["score"]["fullySupported"], combined["score"]["fullySupported"]
    selection = "Selected as a worked example of the two readers."
    if after and not before:
        selection = "Selected to illustrate one paired gain in citation support."
    elif before and not after:
        selection = "Selected to illustrate one paired loss in citation support."
    sibling = ""
    if q["id"] == "S05" and out == OUTPUT and PERIOD_OUTPUT.is_file():
        sibling = f'<a href="{link_to(PERIOD_OUTPUT, out)}">Compare the interval-change counterexample.</a>'
    elif q["id"] == "H03" and out == PERIOD_OUTPUT and OUTPUT.is_file():
        sibling = f'<a href="{link_to(OUTPUT, out)}">Compare the year-by-year counts example.</a>'
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Worksheet citations | Recorded answer comparison</title><style>{CSS}</style><main>
<header><h1>Worksheet citations</h1><p>Two recorded answers from {escape(model)} received the same
worksheet passages and dated values.
The second reader also supplied a citation linking each selected value to its printed headers.</p></header>
<table class="results"><caption>Fully supported answers across the trial</caption>
<thead><tr><th>Model</th><th>Current reader</th><th>With cell citations</th>{extra_header}</tr></thead>
<tbody>{"".join(totals)}</tbody></table>{extra_note}
<section class="question" aria-labelledby="question"><h2 id="question">{escape(q["question"])}</h2></section>
<div class="compare">{a}{b}</div><p class="note">Select a citation to inspect its original evidence.
{selection} See the <a href="{link_to(coverage_path, out)}">scores for every answer</a> or view the
<a href="{link_to(record_path, out)}">recorded trial</a> (question {escape(q["id"])}). {sibling}</p>
</main><script>
function openCitation(){{
  const item=document.getElementById(location.hash.slice(1));
  if(item instanceof HTMLDetailsElement)item.open=true;
}}
addEventListener('hashchange',openCitation);openCitation();
document.addEventListener('click',e=>{{
  const link=e.target.closest('a[href^="#"]');
  if(link){{const d=document.getElementById(link.hash.slice(1));if(d)d.open=true;}}
}});
</script></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"{q['id']} | {model} | {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, default=RECORD)
    p.add_argument("--coverage", type=Path, default=COVERAGE)
    p.add_argument("--spelling-coverage", type=Path, default=SPELLING)
    p.add_argument("--output", type=Path, default=OUTPUT)
    p.add_argument("--question")
    p.add_argument("--model")
    args = p.parse_args()
    render(
        args.record.resolve(),
        args.coverage.resolve(),
        args.output.resolve(),
        args.question,
        args.model,
        spelling_path=args.spelling_coverage.resolve(),
    )
