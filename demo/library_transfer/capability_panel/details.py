"""Explain actual use of specialized reads and links from a supported answer to newly opened lines."""

import hashlib
import re
from collections import Counter, defaultdict

from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row

from . import prepare


def overlaps(r, lo, hi):
    return r["start_line"] <= hi and lo <= r["end_line"]


def run():
    out = prepare.OUT
    _, openings = study.verify_seal(out)
    score = {(r["tier"], r["id"], r["arm"]): r for r in study.read(out / "reviews.json")["rows"]}
    artifact = study.read(out / "results-3-arms.json")
    profile = {(r["tier"], r["id"], r["arm"]): r for r in artifact["rows"]}
    docs = {r["document"] for r in openings.values()}
    citation = re.compile(r"(" + "|".join(map(re.escape, docs)) + r"):L?(\d+)(?:[-–]L?(\d+))?")
    pairs = defaultdict(dict)
    counts = defaultdict(Counter)
    for a in study.read(out / "answers.json"):
        tier, q, arm = a["tier"], a["id"], a["arm"]
        g = score[tier, q, arm]
        row = profile[tier, q, arm]
        start = openings[q][arm]["sources"]
        opened = [
            {
                "kind": v["packet"]["kind"],
                "hit": v["packet"]["hit"],
                "tokens": v["packet"]["tokens"],
                "ranges": [(s["document"], s["start_line"], s["end_line"]) for s in v["packet"]["sources"]],
            }
            for v in a["followups"]
        ]
        cite_new = []
        for doc, first, last in citation.findall(a["answer"]):
            lo, hi = int(first), int(last or first)
            if any(s["document"] == doc and overlaps(s, lo, hi) for s in start):
                continue
            kinds = sorted({v["kind"] for v in opened for d, x, y in v["ranges"] if d == doc and x <= hi and lo <= y})
            if kinds:
                cite_new.append({"document": doc, "start": lo, "end": hi, "suppliedBy": kinds})
        specialized = any(v["kind"] in ("table", "section") for v in opened)
        c = counts[tier, arm]
        c["trials"] += 1
        c["supported"] += g["supported"]
        c["consultedSpecialized"] += specialized
        c["supportedConsultedSpecialized"] += specialized and g["supported"]
        c["supportedCitingNew"] += bool(cite_new) and g["supported"]
        c["supportedCitingNewSpecialized"] += g["supported"] and any(
            any(k in ("table", "section") for k in u["suppliedBy"]) for u in cite_new
        )
        for e in row["errors"]:
            reason = str(e["reason"]).lower()
            label = next(
                (
                    name
                    for fragment, name in (
                        ("unavailable", "unavailableAtHit"),
                        ("two read", "attemptLimit"),
                        ("already", "duplicate"),
                        ("unknown", "unknown"),
                        ("arguments", "invalidArguments"),
                    )
                    if fragment in reason
                ),
                "otherError",
            )
            c[label] += 1
        pairs[tier, q][arm] = {
            "supported": g["supported"],
            "correct": g["correct"],
            "reason": g["reason"],
            "sourceTokens": row["evidenceTokens"],
            "opened": opened,
            "errors": row["errors"],
            "citedNewLines": cite_new,
            "answer": a["answer"],
        }
    selected = []
    for direction in (1, -1):
        cases = [
            (k, v)
            for k, v in pairs.items()
            if int(v["verified"]["supported"]) - int(v["static"]["supported"]) == direction
        ]
        specialized_cases = [
            (k, v)
            for k, v in cases
            if any(o["kind"] in ("table", "section") for a in ("verified", "static") for o in v[a]["opened"])
        ]
        if not cases:
            continue
        (t, q), arms = min(specialized_cases or cases, key=lambda v: hashlib.sha256("/".join(v[0]).encode()).digest())
        selected.append(
            {
                "tier": t,
                "id": q,
                "genre": openings[q]["genre"],
                "question": openings[q]["question"],
                "source": openings[q]["document"],
                "direction": direction,
                "arms": arms,
            }
        )
    summary = {
        "reviewSHA256": study.filehash(out / "reviews.json"),
        "counts": {"/".join(k): dict(v) for k, v in counts.items()},
        "selection": "First hash-sorted gain and loss per verified vs static menu; prefer examples where at "
        "least one agent actually opened a specialized row or section. A new citation is a recognized "
        "source/line range wholly outside all initial hit line ranges and present in a later actual read.",
        "examples": selected,
    }
    study.write_once(out / "source-adoption-examples.json", summary)
    body = [
        "# Which tool choices contributed cited evidence?",
        "",
        "This counts observed actions from actual native sessions. A supported answer earns the final column "
        "when its own citation covers newly opened original lines supplied by a table or section action. "
        "The source-line test is conservative for long paragraphs. All three interfaces could issue exactly "
        "the same calls.",
        "",
        table_row(
            [
                "Model and menu",
                "Trials",
                "Consulted row or section",
                "Supported and consulted one",
                "Supported, citing newly opened lines",
                "Supported, citing newly opened row/section lines",
            ]
        ),
        table_row(["---", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for tier in ("luna", "sol"):
        for arm in ("static", "exhaustive", "verified"):
            c = counts[tier, arm]
            body.append(
                table_row(
                    [
                        tier.title() + " · " + arm,
                        c["trials"],
                        c["consultedSpecialized"],
                        c["supportedConsultedSpecialized"],
                        c["supportedCitingNew"],
                        c["supportedCitingNewSpecialized"],
                    ]
                )
            )
    for e in selected:
        stem = e["question"].split(" (A) ", 1)[0]
        body.extend(
            [
                "",
                "## "
                + e["genre"].title()
                + " · "
                + ("verified menu gain" if e["direction"] == 1 else "verified menu loss"),
                "",
                f"**{e['tier'].title()}** · {stem}",
                "",
            ]
        )
        for arm in ("static", "verified"):
            a = e["arms"][arm]
            picked = ", then ".join(f"{v['hit']} {v['kind']} ({v['tokens']} tokens)" for v in a["opened"])
            if not picked:
                picked = "answered without a successful follow-up"
            body.append(
                f"**{arm.title()}.** {picked}. Total source evidence was {a['sourceTokens']} tokens. "
                f"The blind reviewer recorded “{a['reason']}”"
            )
            body.append("")
    body.extend(
        [
            "[Source ranges, model responses, errors and example-selection rule]"
            "(capability-menu-independent/source-adoption-examples.json) · "
            "[Primary comparison](capability-menu-3-arms.md)",
            "",
        ]
    )
    dest = study.RECORDS / "capability-menu-actual-choices.md"
    text = "\n".join(body)
    if dest.exists():
        assert dest.read_text() == text
    else:
        dest.write_text(text)
    print(dest, flush=True)


if __name__ == "__main__":
    run()
