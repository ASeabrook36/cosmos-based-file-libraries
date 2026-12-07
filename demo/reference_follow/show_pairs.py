"""Build an offline, side-by-side view of every recorded agent action and its evidence."""

from html import escape
from pathlib import Path

from demo.reference_follow.evaluate import ANSWERS, ARMS, ROOT, SCORES, TRIAL, load

OUTPUT = ROOT / "output/reference-follow-traces.html"
ARM_LABEL = {"current": "Current reader", "follow": "Reader with follow_reference"}


def panel(trace, score, grade, arm_labels=ARM_LABEL):
    first = score["firstComplete"]
    if first:
        completion = (
            f"All evidence at {first['elapsedMs'] / 1000:.2f} s · {first['providerTokensToIssue']:,} tokens to request"
        )
    else:
        completion = f"Retrieved {score['finalClaimCoverage']} of {score['requiredClaims']} required facts"
    steps = []
    for i, (o, h) in enumerate(zip(trace["observations"], score["history"], strict=True)):
        req = ", ".join(f"{k}={v}" for k, v in o["arguments"].items())
        name = "Opening search" if i == 0 else o["name"]
        steps.append(
            f"<details><summary>{escape(name)} · {len(h['covered'])}/{score['requiredClaims']} facts · "
            f"{o['elapsedMs'] / 1000:.2f} s</summary><code>{escape(req)}</code>"
            f"<pre>{escape(o['packet']['view'])}</pre></details>"
        )
    answer = escape(trace["answer"]) or "No accepted final answer."
    passed = "Fully correct" if grade["pass"] else "Incomplete or incorrect"
    return (
        f"<article><h3>{escape(arm_labels[trace['arm']])}</h3><strong>{completion}</strong>"
        f"<p>{score['followups']} follow-ups · {score['sessionMs'] / 1000:.2f} s to finish · "
        f"{score['sessionTokens']:,} full-session tokens</p>{''.join(steps)}"
        f"<h4>Final answer · {passed}</h4><pre>{answer}</pre></article>"
    )


def build(
    trial_file=TRIAL,
    score_file=SCORES,
    grade_file=ANSWERS,
    arms=ARMS,
    arm_labels=ARM_LABEL,
    title="Following a library reference",
    introduction="Compare the same question, opening hits and action budget.",
):
    traces = load(trial_file)["trials"]
    scores = load(score_file)["rows"]
    grades = load(grade_file)["rows"]
    unique = {(r["id"], r["repeat"]) for r in traces}
    panels = {}
    questions = {}
    for t, s, g in zip(traces, scores, grades, strict=True):
        key = (t["id"], t["repeat"], t["arm"])
        assert all(key == (r["id"], r["repeat"], r["arm"]) for r in (s, g))
        panels[key] = panel(t, s, g, arm_labels)
        questions[t["id"]] = t["question"]
    options, sections = [], []
    for qid, repeat in sorted(unique):
        target = f"{qid}-{repeat}"
        label = f"{qid} · repeat {repeat}"
        options.append(f'<option value="{escape(target)}">{escape(label)}</option>')
        blocks = "".join(panels.get((qid, repeat, a), "<article>Session unavailable.</article>") for a in arms)
        sections.append(
            f'<section id="{escape(target)}"><h2>{escape(questions[qid])}</h2>'
            f'<div class="pair">{blocks}</div></section>'
        )
    css = """
:root{color-scheme:light;font:16px system-ui,sans-serif;color:#1b302e;background:#f7faf9}
body{max-width:84rem;margin:0 auto;padding:2rem clamp(1rem,4vw,4rem)}
header,.pair article{border-bottom:1px solid #abc5bf}header{padding-bottom:1rem}
h1,h2,h3,h4{line-height:1.25}h1{margin-bottom:.5rem}h2{font-size:1.35rem}
label,select{font:inherit}select{padding:.35rem;margin-left:.5rem}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:1rem}.pair article{min-width:0;background:white;padding:1rem}
summary{cursor:pointer;color:#165f51;padding:.55rem 0}code,pre{white-space:pre-wrap;overflow-wrap:anywhere}
pre{font: .88rem/1.5 ui-monospace,monospace;background:#eff5f3;padding:.75rem}p{line-height:1.5}
@media(max-width:48rem){.pair{grid-template-columns:1fr}body{padding:1rem}.pair article{padding:.8rem}}
"""
    js = """
const menu = document.querySelector('select');
function show() {
  const sections = [...document.querySelectorAll('main section')];
  const id = sections.find(s => s.id === location.hash.slice(1))?.id || sections[0].id;
  sections.forEach(s => s.hidden = s.id !== id);
  menu.value = id;
}
menu.addEventListener('change', () => location.hash = menu.value);
addEventListener('hashchange', show); show();
"""
    doc = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title><style>{css}</style>"
        f"<header><h1>{escape(title)}</h1><p>{escape(introduction)} "
        "Open a tool call to see the exact source text the agent received.</p>"
        f"<label>Question and repeat<select>{''.join(options)}</select></label></header>"
        f"<main>{''.join(sections)}</main><script>{js}</script></html>"
    )
    return doc


if __name__ == "__main__":
    Path(OUTPUT).parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(build())
    print(OUTPUT)
