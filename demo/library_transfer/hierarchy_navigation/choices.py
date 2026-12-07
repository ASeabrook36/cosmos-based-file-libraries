"""Describe observed opens, duplicated original text and opposing paired cases after grading."""

import hashlib
from collections import Counter, defaultdict
from statistics import mean

from demo.library_transfer.eval import study
from demo.library_transfer.eval.raw_report import table_row

from . import fixture
from .qualified_trial import OUT


def summarize():
    result = study.read(OUT / "navigation-results.json")
    originals = study.read(OUT / "option-bank.json")["queries"]
    _, packets = study.verify_seal(OUT)
    rows = result["rows"]
    answers = {(r["tier"], r["id"], r["arm"]): r for r in study.read(OUT / "answers.json")}
    reviewed = {(r["tier"], r["id"], r["arm"]): r for r in study.read(OUT / "reviews.json")["rows"]}
    pairs = defaultdict(dict)
    counts = defaultdict(Counter)
    for row in rows:
        q, arm, tier = row["id"], row["arm"], row["tier"]
        pairs[tier, q][arm] = row
        stats = counts[row["genre"], arm]
        stats["answers"] += 1
        stats["supported"] += row["supported"]
        stats["noRead"] += not row["choices"]
        stats.update(row["choiceKinds"])
        stats["nonidentical"] += len(row["materialChoices"])
        stats["newCitation"] += row["supported"] and row["laterReadCited"]
        opts = originals[q]["arms"][arm]
        ranges = [opts[k]["range"] for k in row["choices"]]
        if len(ranges) == 2:
            stats["readTwice"] += 1
            stats["separateHits"] += len({k[:2] for k in row["choices"]}) == 2
            a, b = ranges
            stats["nonoverlapping"] += min(a[1], b[1]) <= max(a[0], b[0])
            stats["nested"] += (a[0] <= b[0] and b[1] <= a[1]) or (b[0] <= a[0] and a[1] <= b[1])
    examples = []
    for desired, label in ((1, "heading interface supported"), (-1, "ordinary window supported")):
        candidates = [
            (k, v)
            for k, v in pairs.items()
            if int(v["headings"]["supported"]) - int(v["windows"]["supported"]) == desired
            and any(v[arm]["materialChoices"] for arm in v)
        ]
        if not candidates:
            continue
        (tier, q), vs = min(candidates, key=lambda el: hashlib.sha256("/".join(el[0]).encode()).digest())
        example = {
            "id": q,
            "tier": tier,
            "question": packets[q]["question"],
            "document": packets[q]["document"],
            "genre": packets[q]["genre"],
            "label": label,
            "arms": {},
        }
        for arm, row in vs.items():
            a = answers[tier, q, arm]
            view = packets[q][arm]
            menu = {line.split(" | ", 1)[0]: line for line in view["menu"].splitlines()}
            example["arms"][arm] = {
                "answer": a["answer"],
                "sourceTokens": row["sourceTokens"],
                "originals": [s for ev in a["followups"] for s in ev["packet"]["sources"]],
                "choices": [menu[k] for k in row["choices"]],
                "review": reviewed[tier, q, arm]["reason"],
                "newlyCited": row["laterReadCited"],
            }
        examples.append(example)
    original = study.read(study.root_for("hierarchy-navigation-independent") / "timing.json")
    warm = study.read(OUT / "timing.json")
    report = {
        "verifiedInput": study.filehash(OUT / "navigation-results.json"),
        "familyChoices": {f"{g}/{a}": dict(v) for (g, a), v in sorted(counts.items())},
        "examples": examples,
        "selection": "First paired gain and loss by hashed model and question ID among cases where either agent "
        "opened at least one option that returned different text in the two menus. Case illustrations alone.",
        "coldFirstBuildSeconds": sum(r["buildSeconds"] for r in original),
        "warmRebuildSeconds": sum(r["buildSeconds"] for r in warm),
        "originalWords": sum(r["words"] for r in study.read(fixture.OUT / "selection.json")["originals"].values()),
    }
    study.write_once(OUT / "actual-choice-examples.json", report)
    return report, rows


def counts_by_arm(rows, arm):
    s = Counter()
    for k, v in rows.items():
        if k.endswith("/" + arm):
            s.update(v)
    return s


def render(report, rows):
    body = [
        "# What each reader actually opened",
        "",
        "Each answer below comes from an independent native model session. Source read receipts record the "
        "original document, character offsets, revision, token price and lines returned. The first table "
        "combines both models. Each file supplies one question per model and interface.",
        "",
        table_row(
            [
                "Source family",
                "Interface",
                "Supported / answers",
                "Stopped at opening",
                "Nearby / ordinary window opens",
                "Whole inferred sections / chapters opened",
                "Supported answers citing newly opened lines",
            ]
        ),
        table_row(["---", "---", "---:", "---:", "---:", "---:", "---:"]),
    ]
    for key, v in report["familyChoices"].items():
        g, arm = key.split("/")
        body.append(
            table_row(
                [
                    g,
                    arm,
                    f"{v.get('supported', 0)} / {v['answers']}",
                    v.get("noRead", 0),
                    f"{v.get('nearby', 0)} / {v.get('window', 0)}",
                    f"{v.get('section', 0)} / {v.get('chapter', 0)}",
                    v.get("newCitation", 0),
                ]
            )
        )
    body.extend(["", "## Reading the same text twice", ""])
    for arm in ("windows", "headings"):
        c = counts_by_arm(report["familyChoices"], arm)
        served = mean(r["sourceTokens"] for r in rows if r["arm"] == arm)
        unique = mean(r["uniqueOriginalTokens"] for r in rows if r["arm"] == arm)
        body.extend(
            [
                f"**{arm.title()}.** The agent made two reads on {c['readTwice']} answers. "
                f"In {c['nonoverlapping']} of those the opened ranges were disjoint. "
                f"In {c['nested']} one range completely contained the other. Across every answer it "
                f"received {served:,.0f} rendered source tokens on average, covering {unique:,.0f} "
                "unique original tokens. The difference includes repeated previews, overlapping reads "
                "and citation labels.",
                "",
            ]
        )
    for e in report["examples"]:
        body.extend(
            [
                "## " + e["genre"] + " · " + e["label"],
                "",
                f"The {e['tier'].title()} model received the same initial passages for this published question "
                f"in both sessions. The full question and options are in the linked source record. "
                f"Question ID `{e['id']}`.",
                "",
            ]
        )
        for arm in ("windows", "headings"):
            a = e["arms"][arm]
            choices = ", then ".join(a["choices"]) if a["choices"] else "answered from the original preview"
            body.extend(
                [
                    f"**{arm.title()}.** {choices}. The model received {a['sourceTokens']:,} source "
                    f"tokens in total. The blind review recorded “{a['review']}”",
                    "",
                ]
            )
    body.extend(
        [
            "## Installation",
            "",
            f"Across all {report['originalWords']:,} words, the first local hybrid index build took "
            f"{report['coldFirstBuildSeconds']:.1f} seconds. The revised parser reused the cached "
            f"source vectors and took {report['warmRebuildSeconds']:.1f} seconds to rebuild its indexes. "
            "The installed retrieval path uses deterministic heading detection and a local dense encoder.",
            "",
            "[Question text, selected ranges and original answer receipts]"
            "(hierarchy-navigation-qualified/actual-choice-examples.json) · "
            "[Paired answer and cost results](hierarchy-navigation-independent.md)",
            "",
        ]
    )
    dest = study.RECORDS / "hierarchy-navigation-choices.md"
    value = "\n".join(body)
    if dest.exists():
        assert value == dest.read_text()
    else:
        dest.write_text(value)
    print(dest, flush=True)


if __name__ == "__main__":
    render(*summarize())
