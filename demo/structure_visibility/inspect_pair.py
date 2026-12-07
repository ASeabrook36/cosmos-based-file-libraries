"""Inspect paired agent trajectories, verifying original bytes, ranked hits and stated reading sizes."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from contextlib import closing
from html import escape
from pathlib import Path
from statistics import median

import tiktoken
from reader import ARMS, HITS, PASSAGE_TOKENS, READ_TOKENS, Library

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECORD = ROOT / "records/local-structure-visibility-trials-20261204.json"
SCORES = ROOT / "records/local-structure-visibility-scores-20261204.json"
CORPUS = HERE / "fixture/corpus"
GOLD = HERE / "fixture/evaluation/gold.json"
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")


def load(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


class Original:
    """Read source markup directly, independently of the index's stored ranks, parent links and boundaries."""

    def __init__(self, path, encoding):
        raw = path.read_bytes()
        self.name, self.sha = path.name, sha(raw)
        self.lines = raw.decode().splitlines(keepends=True)
        self.enc = encoding
        self.total = len(self.enc.encode_ordinary("".join(self.lines)))
        self.headings = []
        fence = None
        for number, line in enumerate(self.lines, 1):
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
            if fence:
                if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                    fence = None
            elif marker:
                fence = marker[1]
            elif m := HEADING.fullmatch(line.rstrip("\r\n")):
                self.headings.append((number, len(m[1]), re.sub(r"[ \t]+#+[ \t]*$", "", m[2]).strip()))

    def span(self, lo, hi):
        assert 1 <= lo <= hi <= len(self.lines)
        return "".join(self.lines[lo - 1 : hi])

    def heading(self, number):
        stack = []
        for h in self.headings:
            if h[0] > number:
                break
            while stack and h[1] <= stack[-1][1]:
                stack.pop()
            stack.append(h)
        if not stack:
            return "Document body", self.total
        top, depth, _ = stack[-1]
        stop = next((r - 1 for r, d, _ in self.headings if r > top and d <= depth), len(self.lines))
        return " › ".join(h[2] for h in stack), len(self.enc.encode_ordinary(self.span(top, stop)))


def assert_search_view(arm, packet, docs):
    """All visible search bytes consist of original excerpts plus allowed IDs, titles, ranks and token sizes."""
    hits = packet["hits"]
    assert len(hits) <= HITS and len(hits) == len(packet["evidence"])
    view = [f"{len(hits)} ranked passage(s)."]
    last_doc, last_sec = None, None
    for i, (hit, s) in enumerate(zip(hits, packet["evidence"], strict=True), 1):
        assert {k: hit[k] for k in s} == s
        d, lo, hi = docs[s["document"]], s["start_line"], s["end_line"]
        text = d.span(lo, hi)
        size = len(d.enc.encode_ordinary(text))
        assert s["source_sha256"] == d.sha and size <= PASSAGE_TOKENS
        pid, sid, did = hit["passage_id"], hit["section_id"], hit["document_id"]
        if arm == "flat":
            view.append(f"{i}. {pid} | section {sid} | document {did}")
        else:
            if did != last_doc:
                view.append(f"Document {did} | {d.name} | {d.total} tokens")
            if (did, sid) != (last_doc, last_sec):
                title, tokens = d.heading(lo)
                view.append(f"  Section {sid} | {title} | {tokens} tokens")
            view.append(f"    {i}. {pid} | {size} tokens")
        view.append(f"{d.name}:L{lo}-L{hi}\n{text}")
        last_doc, last_sec = did, sid
    assert packet["view"] == "\n".join(view), "Search contains omitted, reordered or unauthorized text"


def run_call(lib, arm, obs):
    try:
        return lib.call(arm, obs["name"], obs["arguments"])
    except ValueError as exc:
        return {"view": f"Request error: {exc}", "evidence": [], "hits": [], "error": True}


def span_lines(spans):
    return {(s["document"], n) for s in spans for n in range(s["start_line"], s["end_line"] + 1)}


def found_claims(claims, seen):
    return sorted(c["id"] for c in claims if any(span_lines(option) <= seen for option in c["alternatives"]))


def opening_options(lib, packet, claims):
    seen = span_lines(packet["evidence"])
    found = found_claims(claims, seen)
    handles = sorted({h[k] for h in packet["hits"] for k in ("document_id", "section_id", "passage_id")})
    completing = []
    if len(found) < len(claims):
        for node in handles:
            response = lib.call("flat", "read", {"id": node})
            assert response == lib.call("structure", "read", {"id": node})
            if len(found_claims(claims, seen | span_lines(response["evidence"]))) == len(claims):
                completing.append(node)
    return {"openingComplete": len(found) == len(claims), "completingDefaultReads": completing}


def paired_changes(pairs):
    delta = [p["structure"] - p["flat"] for p in pairs.values()]
    return {
        "pairs": len(delta),
        "structureLower": sum(x < 0 for x in delta),
        "ties": delta.count(0),
        "structureHigher": sum(x > 0 for x in delta),
        "medianStructureMinusFlat": median(delta),
        "minimumStructureMinusFlat": min(delta),
        "maximumStructureMinusFlat": max(delta),
    }


def prompt_report(record, sessions, incidents):
    metrics = (
        "submittedPromptTokens",
        "promptTokensAllAttempts",
        "toolResponseTokens",
        "toolResponseBytes",
        "providerInputTokens",
        "providerCachedInputTokens",
        "providerOutputTokens",
    )
    if incidents:
        metrics += ("providerTotalTokens", "validProviderTotalTokens", "approxSessionMsIncludingRejectedTurn")
    by_arm = {arm: {} for arm in ARMS}
    paired = {}
    for field in metrics:
        vals = defaultdict(dict)
        for s in sessions:
            vals[s["id"], s["repeat"]][s["arm"]] = s[field]
        paired[field] = paired_changes(vals)
        for arm in ARMS:
            v = [p[arm] for p in vals.values()]
            by_arm[arm][field] = {"sum": sum(v), "medianPerSession": median(v)}
    first = {}
    for field in ("submittedPromptTokens", "toolResponseTokens", "providerInputTokens"):
        vals = defaultdict(dict)
        for s in sessions:
            vals[s["id"], s["repeat"]][s["arm"]] = s["observations"][0][field]
        first[field] = paired_changes(vals)
    report = {
        "trialSHA256": digest(record),
        "freezeSHA256": record["freezeSHA256"],
        "tokenizer": "cl100k_base, ordinary text",
        "scope": (
            "submittedPromptTokens counts the full instructions, question, tool descriptions, opening result and "
            "repeated action/result history submitted to Codex on stdin, once per decision. "
            "promptTokensAllAttempts additionally counts identical submissions on transport retries. "
            "Neither includes the separate CLI output-schema argument, service-side messages, or outputs. "
            "Tool responses count each rendered view once. Provider input includes cached input."
        ),
        "byArm": by_arm,
        "pairedSessionChanges": paired,
        "pairedFirstDecisionChanges": first,
        "sessions": sessions,
    }
    if incidents:
        report["interruptionsSHA256"] = digest(incidents)
        report["scope"] += (
            " Physical submissions and provider totals include the rejected turns in the linked interruption ledger. "
            "validProviderTotalTokens counts only protocol-valid decisions. The approximate duration adds the rejected "
            "process's observed file-time window to the last valid source-delivery time."
        )
    return report


def audit(record, scores, corpus, gold, incidents=None):
    incidents = incidents or {}
    assert scores["trialSHA256"] == digest(record) and scores["goldSHA256"] == sha(gold.read_bytes())
    enc = tiktoken.get_encoding("cl100k_base")
    docs = {p.name: Original(p, enc) for p in corpus.glob("*.md")}
    key = {q["id"]: q["claims"] for q in load(gold)}
    rows = {(r["id"], r["repeat"], r["arm"]): r for r in scores["rows"]}
    counts = Counter()
    sessions = []
    used_incidents = set()
    with closing(Library(corpus)) as lib:
        options = {q: opening_options(lib, p, key[q]) for q, p in record["freeze"]["openings"]["flat"].items()}
        for t, job in zip(record["trials"], record["freeze"]["schedule"], strict=True):
            assert all(t[k] == v for k, v in job.items())
            arm = t["arm"]
            scored = rows[t["id"], t["repeat"], arm]
            seen = set()
            operations = []
            prompts = []
            incident = None
            claims = key[t["id"]]
            assert len(t["observations"]) <= record["freeze"]["protocol"]["maxFollowups"] + 1
            for i, (obs, step) in enumerate(zip(t["observations"], scored["history"], strict=True)):
                packet = obs["packet"]
                pair = {a: run_call(lib, a, obs) for a in ARMS}
                assert packet == pair[arm]
                assert pair["flat"]["evidence"] == pair["structure"]["evidence"]
                assert pair["flat"]["hits"] == pair["structure"]["hits"]
                if obs["name"] == "search" and not packet.get("error"):
                    for a, candidate in pair.items():
                        assert_search_view(a, candidate, docs)
                    counts["rankedHits"] += len(packet["hits"])
                else:
                    assert pair["flat"] == pair["structure"]
                    if obs["name"] == "read" and not packet.get("error"):
                        (span,) = packet["evidence"]
                        d = docs[span["document"]]
                        lo, hi = span["start_line"], span["end_line"]
                        raw = d.span(lo, hi)
                        assert span["source_sha256"] == d.sha
                        assert len(enc.encode_ordinary(raw)) <= obs["arguments"].get("max_tokens", READ_TOKENS)
                        prefix = f"{d.name}:L{lo}-L{hi}\n{raw}"
                        assert packet["view"] in (prefix, prefix + f"\nnext_start_line={hi + 1}")
                    else:
                        assert not packet["evidence"]
                counts["observations"] += 1
                if packet.get("error"):
                    counts["toolErrors"] += 1
                if i:
                    operations.append(
                        {"action": {"name": obs["name"], "arguments": obs["arguments"]}, "result": packet["view"]}
                    )
                payload = {
                    "question": t["question"],
                    "tools": record["freeze"]["tools"],
                    "remainingToolRequests": record["freeze"]["protocol"]["maxFollowups"] - i,
                    "initialSearchResult": t["observations"][0]["packet"]["view"],
                    "history": operations,
                }
                submitted = (
                    record["freeze"]["protocol"]["instructions"]
                    + "\n"
                    + json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                )
                if i < len(t["decisions"]):
                    decision = t["decisions"][i]
                    attempts = len(decision["attempts"])
                else:
                    assert i + 1 == len(t["observations"]) and t["status"] == "interrupted"
                    slot = f"{t['repeat']}-{arm}-{t['id']}"
                    incident = incidents[slot]
                    assert incident["freezeSHA256"] == record["freezeSHA256"]
                    assert all(incident[k] == v for k, v in job.items())
                    assert incident["decisionNumber"] == i + 1
                    used_incidents.add(slot)
                    decision = {"inputSHA256": incident["files"]["input.txt"]["sha256"], "usage": incident["usage"]}
                    attempts = 1
                assert sha(submitted.encode()) == decision["inputSHA256"]
                tokens = len(enc.encode_ordinary(submitted))
                counts[f"{arm}SubmittedPromptTokens"] += tokens
                prompts.append(
                    {
                        "step": i,
                        "tool": obs["name"],
                        "submittedSHA256": decision["inputSHA256"],
                        "viewSHA256": sha(packet["view"].encode()),
                        "submittedPromptTokens": tokens,
                        "submittedPromptBytes": len(submitted.encode()),
                        "attempts": attempts,
                        "promptTokensAllAttempts": tokens * attempts,
                        "toolResponseTokens": len(enc.encode_ordinary(packet["view"])),
                        "toolResponseBytes": len(packet["view"].encode()),
                        "providerInputTokens": decision["usage"].get("input_tokens", 0),
                        "providerCachedInputTokens": decision["usage"].get("cached_input_tokens", 0),
                        "providerOutputTokens": decision["usage"].get("output_tokens", 0),
                    }
                )
                if incident:
                    prompts[-1]["status"] = "protocol-invalid; included in physical usage totals"
                seen.update(span_lines(packet["evidence"]))
                assert found_claims(claims, seen) == step["covered"]
                assert i == step["step"] and len(seen) == step["sourceLines"]
            counts["trials"] += 1
            metrics = {k: sum(p[k] for p in prompts) for k in prompts[0] if k.endswith(("Tokens", "Bytes", "Attempts"))}
            rejected = incident["usage"] if incident else {}
            assert metrics["providerInputTokens"] == t["totalUsage"].get("input_tokens", 0) + rejected.get(
                "input_tokens", 0
            )
            if incidents:
                metrics["providerTotalTokens"] = metrics["providerInputTokens"] + metrics["providerOutputTokens"]
                metrics["validProviderTotalTokens"] = sum(
                    t["totalUsage"].get(k, 0) for k in ("input_tokens", "output_tokens")
                )
                assert metrics["providerTotalTokens"] - metrics["validProviderTotalTokens"] == sum(
                    rejected.get(k, 0) for k in ("input_tokens", "output_tokens")
                )
                metrics["approxSessionMsIncludingRejectedTurn"] = t["totalElapsedMs"] + (
                    incident["approxProcessWindowMs"] if incident else 0
                )
            sessions.append({**job, **metrics, "observations": prompts})
    assert used_incidents == incidents.keys()
    return rows, key, dict(counts), options, prompt_report(record, sessions, incidents)


def explain_opportunity(row):
    if row["openingComplete"]:
        return "The opening already delivered every required source."
    options = ", ".join(row["completingDefaultReads"])
    if options:
        return f"A default read of any of these opening IDs could have completed the evidence in one call: {options}."
    return "No single default read of an ID in the opening could supply all the missing source lines."


def seconds(ms):
    return f"{ms:.2f} ms" if ms < 10 else f"{ms / 1000:,.2f} s"


def label(action):
    args = json.dumps(action["arguments"], sort_keys=True, ensure_ascii=False)
    return f"{action['name']} {args}"


def badge(r):
    first = r["firstComplete"]
    if first is None:
        return f"{r['finalClaimCoverage']}/{r['requiredClaims']} claims found at finish"
    if not first["step"]:
        return "All evidence in opening hits"
    return f"All evidence after follow-up {first['step']} · {seconds(first['elapsedMs'])}"


def panel(t, r):
    steps = []
    for obs, step in zip(t["observations"], r["history"], strict=True):
        name = "Opening search" if not step["step"] else f"Follow-up {step['step']}"
        meta = (
            f"{len(step['covered'])}/{r['requiredClaims']} claims · {seconds(obs['elapsedMs'])} elapsed · "
            f"{step['providerTokensToIssue']:,} model tokens used to reach this response"
        )
        covered = ", ".join(step["covered"]) or "none"
        steps.append(
            f"<details><summary><strong>{name}</strong> · {escape(meta)}</summary>"
            f"<p><code>{escape(label(obs))}</code></p><p>All source lines received for {escape(covered)}.</p>"
            f"<pre>{escape(obs['packet']['view'])}</pre></details>"
        )
    title = "Flat results" if t["arm"] == "flat" else "Sections and reading costs"
    completion = "Full session" if t["status"] == "completed" else "Interrupted trial, through last valid response"
    outcome = "Agent answer" if t["status"] == "completed" else "No accepted answer"
    return (
        f"<article><h3>{title}</h3><p><b>{escape(badge(r))}</b><br>"
        f"{completion} · {seconds(r['sessionMs'])} · {r['sessionTokens']:,} model tokens</p>"
        + "".join(steps)
        + f"<h4>{outcome}</h4><p class='answer'>{escape(t['answer'])}</p></article>"
    )


def write_html(path, record, scores, rows, key, opportunities):
    jobs = defaultdict(dict)
    for t in record["trials"]:
        jobs[t["id"], t["repeat"]][t["arm"]] = t
    all_rows = []
    options = []
    for index, ((qid, repeat), pair) in enumerate(sorted(jobs.items())):
        anchor = f"{qid}-{repeat}"
        choice = f"{qid} · repeat {repeat}"
        options.append(f"<option value='{escape(anchor)}'>{escape(choice)}</option>")
        intro = f"<h2>{escape(pair['flat']['question'])}</h2>"
        demands = []
        for c in key[qid]:
            alternatives = []
            for spans in c["alternatives"]:
                alternatives.append(
                    "".join(
                        f"<p><b>{escape(s['document'])}:L{s['start_line']}-L{s['end_line']}</b><br>"
                        f"{escape(s['quote'])}</p>"
                        for s in spans
                    )
                )
            demands.append(f"<li><b>{escape(c['id'])}</b>{'<p>or</p>'.join(alternatives)}</li>")
        opportunity = (
            "Offline diagnostic using the frozen source key. "
            + explain_opportunity(opportunities[qid])
            + " Both agents had the same available actions."
        )
        controls = (
            f"<details><summary>Required original sources</summary><ol>{''.join(demands)}</ol>"
            f"<p>{escape(opportunity)}</p></details>"
        )
        panels = "".join(panel(pair[a], rows[qid, repeat, a]) for a in ARMS)
        all_rows.append(
            f"<section class='pair' id='{escape(anchor)}' {'hidden' if index else ''}>"
            f"{intro}{controls}<div class='cols'>{panels}</div></section>"
        )
    overall = scores["summary"]["arms"]
    counts = (
        f"Flat results retrieved all required evidence in {overall['flat']['complete']}/{overall['flat']['n']} "
        f"sessions. Sections and reading costs did so in "
        f"{overall['structure']['complete']}/{overall['structure']['n']}."
    )
    doc = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Paired library searches</title>
<style>body{font:16px/1.45 system-ui,sans-serif;color:#152e38;background:#f7f9f9;margin:auto;max-width:1300px;
padding:1.5rem}h1,h2,h3{line-height:1.2}h1{font-size:2.2rem}select{font:inherit;padding:.35rem}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin:1rem 0}article{background:white;padding:1rem;
border:1px solid #b9cbce;border-radius:.35rem;min-width:0}details{margin:1rem 0}summary{cursor:pointer;color:#12485a}
pre,code{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.88rem}.answer{white-space:pre-wrap;overflow-wrap:anywhere}
pre{background:#f4f6f6;padding:.7rem}h3{margin:.1rem 0}.pair[hidden]{display:none}
@media(max-width:760px){.cols{grid-template-columns:1fr}body{padding:.65rem}}</style><main>
<h1>Paired library searches</h1>"""
    doc += (
        f"<p>{counts} Expand a step to see the exact response the agent received. "
        "Opening hits arrive before the first model decision. Session totals include the answer. "
        "Provider token counts include cached input.</p><label>Question and repeat "
        f"<select id='case'>{''.join(options)}</select></label>{''.join(all_rows)}</main>"
    )
    doc += """<script>
const chooser=document.getElementById('case');
function show(){const requested=location.hash.slice(1);if(document.getElementById(requested)?.className==='pair')
chooser.value=requested;document.querySelectorAll('.pair').forEach(x=>x.hidden=x.id!==chooser.value);}
chooser.addEventListener('change',()=>{location.hash=chooser.value;show()});
addEventListener('hashchange',show);show();
</script></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record", type=Path, default=RECORD)
    p.add_argument("--scores", type=Path, default=SCORES)
    p.add_argument("--corpus", type=Path, default=CORPUS)
    p.add_argument("--gold", type=Path, default=GOLD)
    p.add_argument("--html", type=Path)
    p.add_argument("--prompt-audit", type=Path, help="Write or verify the per-observation prompt/usage ledger")
    p.add_argument("--interruptions", type=Path, help="Verified physical usage of any guard-rejected completed turns")
    p.add_argument("--case", help="A question ID from the panel")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--views", action="store_true", help="Print the exact model-visible search results and followups")
    args = p.parse_args()
    record, scores = load(args.record), load(args.scores)
    incidents = load(args.interruptions) if args.interruptions else {}
    rows, key, counts, opportunities, prompts = audit(record, scores, args.corpus, args.gold, incidents)
    print("Verified", json.dumps(counts, sort_keys=True))
    if args.prompt_audit:
        if args.prompt_audit.exists():
            assert load(args.prompt_audit) == prompts
        else:
            args.prompt_audit.parent.mkdir(parents=True, exist_ok=True)
            args.prompt_audit.write_text(json.dumps(prompts, ensure_ascii=False, indent=2) + "\n")
        print(args.prompt_audit)
    if args.html:
        write_html(args.html, record, scores, rows, key, opportunities)
        print(args.html)
    if args.case:
        selected = [t for t in record["trials"] if t["id"] == args.case and t["repeat"] == args.repeat]
        if len(selected) != 2:
            p.error("Missing case or repeat")
        print("Offline opening diagnostic.", explain_opportunity(opportunities[args.case]))
        for t in sorted(selected, key=lambda trial: trial["arm"]):
            r = rows[t["id"], t["repeat"], t["arm"]]
            print(f"\n{t['arm']} | {t['question']}\n{badge(r)}")
            for obs, step in zip(t["observations"], r["history"], strict=True):
                print(
                    f"  {step['step']}. {label(obs)} | {seconds(obs['elapsedMs'])} | "
                    f"{step['providerTokensToIssue']} model tokens | {', '.join(step['covered']) or 'no claims'}"
                )
                if args.views:
                    print(obs["packet"]["view"])
            print(t["answer"])


if __name__ == "__main__":
    main()
