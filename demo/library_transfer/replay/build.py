"""Create the portable the library evidence comparison from sealed native answer receipts."""

import html
import json
from pathlib import Path

from demo.library_transfer.eval import study

CASES = [
    ("interactive-hotpot-b", "H5a8e8d665542995085b3744e", "Finding an actor's birth name", "linked"),
    ("interactive-hotpot-b", "H5a7c0dab5542997c3ec972d2", "Identifying an event organizer", "linked"),
    ("bundle-dev", "I03", "Comparing two tornadoes", "bundle900"),
    ("external-a-bundle", "encyclopedia-008d33c96612", "Finding the meaning of an abbreviation", "bundle900"),
    (
        "native-financial-rows",
        "a30ab3a2-f930-4bf4-9b52-35c9c504d992",
        "Citing an inventory change and its dates",
        "ranked_rows160",
    ),
    ("hybridqa-library-b", "16c98c41a45a519b", "Finding when the 2013 host park was founded", "linked"),
    ("hybridqa-library-a", "13aa092ae4b74446", "Identifying the softball award winner", "linked"),
]
ARMS = {
    "flat": "Passages",
    "nearby": "Passages with neighbors",
    "bundle900": "Grouped source ranges",
    "named": "Named articles",
    "linked": "Linked articles",
    "rowLink": "Table row and linked article",
    "independent": "Rows and articles ranked separately",
    "relocated": "Control with links moved to other rows",
    "table_first160": "Whole table if it fits, then mixed-size passages · 160 tokens",
    "table_first900": "Whole table if it fits, then mixed-size passages · 900 tokens",
    "ranked_rows160": "Ranked rows with original headers · 160 tokens",
}


def total(stage, arms):
    p = study.root_for(stage)
    rows = study.read(p / "reviews.json")["rows"]
    return [
        f"{sum(r['supported'] for r in rows if r['arm'] == arm)}/{sum(r['arm'] == arm for r in rows)}" for arm in arms
    ]


def main():
    cases = []
    for stage, q, label, candidate in CASES:
        p = study.root_for(stage)
        design, packets = study.verify_seal(p)
        answers = {(r["tier"], r["arm"]): r for r in study.read(p / "answers.json") if r["id"] == q}
        reviewed = study.read(p / "reviews.json")
        assert reviewed["answersSHA256"] == study.filehash(p / "answers.json")
        grades = {(r["tier"], r["arm"]): r for r in reviewed["rows"] if r["id"] == q}
        baselines = {
            "linked": ["nearby", "flat", "named"],
            "bundle900": ["nearby", "flat"],
            "ranked_rows160": ["table_first160", "table_first900"],
        }[candidate]
        if stage.startswith("hybridqa-library-"):
            baselines = ["nearby", "flat", "independent", "relocated"]
        runs = {}
        for tier in ("luna", "sol"):
            runs[tier] = {}
            for arm in [*baselines, candidate]:
                a = answers[tier, arm]
                v = packets[q][arm]
                grade = grades[tier, arm]
                initial = (
                    design["instructions"]
                    + "\n\nQuestion\n"
                    + packets[q]["question"]
                    + "\n\nSource excerpts\n"
                    + v["text"]
                )
                if "followups" in a:
                    initial = (
                        design["instructions"]
                        + "\n\nQuestion\n"
                        + packets[q]["question"]
                        + "\n\nOpening source excerpts\n"
                        + v["text"]
                    )
                assert a["promptSHA256"] == study.qc.digest(initial.encode())
                followups = [
                    {"tool": op["tool"], "arguments": op["args"], "evidence": op["packet"]["text"]}
                    for op in a.get("followups", [])
                ]
                key = "rowLink" if stage.startswith("hybridqa-library-") and arm == "linked" else arm
                runs[tier][key] = dict(
                    answer=a["answer"],
                    supported=grade["supported"],
                    reason=grade["reason"],
                    evidence=v["text"],
                    evidenceTokens=v["tokens"] + sum(op["packet"]["tokens"] for op in a.get("followups", [])),
                    followups=followups,
                    fullTokens=a["usage"]["input_tokens"] + a["usage"]["output_tokens"],
                    seconds=round(a["elapsedMs"] / 1000, 1),
                )
        cases.append(
            dict(
                label=label,
                id=q,
                question=packets[q]["question"],
                runs=runs,
                source=stage,
                baselines=baselines,
                candidate="rowLink" if stage.startswith("hybridqa-library-") else candidate,
                interactive="followups" in a,
            )
        )
    arms = ("flat", "nearby", "structure")
    combined = study.read(study.RECORDS / "interactive-bc-pooled.json")["cohorts"]["all"]["byArm"]
    scores = [
        (
            "480 unfamiliar articles · first response, library A",
            "Linked articles",
            *total("hotpot-a", ("flat", "nearby", "linked")),
        ),
        (
            "480 different articles · first response, library B",
            "Linked articles",
            *total("hotpot-b", ("flat", "nearby", "linked")),
        ),
        (
            "Same library B · two optional reads",
            "Linked articles",
            *total("interactive-hotpot-b", ("flat", "nearby", "linked")),
        ),
        ("12-file pilot · one search", "Original sections", *total("primary", arms)),
        ("245 files · same pilot questions", "Original sections", *total("scale", arms)),
        ("12-file pilot · one search", "Grouped source ranges", *total("bundle-dev", ("flat", "nearby", "bundle900"))),
        (
            "24 unfamiliar files · named in query text",
            "Grouped source ranges",
            *total("external-a-bundle", ("flat", "nearby", "bundle900")),
        ),
        (
            "48 unfamiliar files · search within named file, optional reads",
            "Original sections",
            *[f"{combined[k]['supported']}/{combined[k]['n']}" for k in arms],
        ),
    ]
    linked = study.read(study.RECORDS / "linked-tables/library-supported.json")["groups"]
    for panel in ("A", "B"):
        values = linked[panel]["methods"]
        scores.append(
            (
                f"32 WikiTables and associated articles · first response, library {panel}",
                "Original table row and linked article",
                *[f"{values[arm]['fullySupported']}/{values[arm]['n']}" for arm in ("flat", "nearby", "linked")],
            )
        )
    here = Path(__file__).parent
    template = (here / "viewer.html").read_text()
    data = json.dumps(dict(cases=cases, arms=ARMS), ensure_ascii=False).replace("<", "\\u003c").replace("&", "\\u0026")
    body = "".join("<tr>" + "".join(f"<td>{html.escape(x)}</td>" for x in line) + "</tr>" for line in scores)
    out = study.ROOT / "docs/assets/library-evidence-replay.html"
    table_counts = total("native-financial-rows", ("ranked_rows160", "table_first160", "table_first900"))
    rendered = template.replace("{{DATA}}", data).replace("{{ROWS}}", body)
    for key, count in zip(("{{ROW160}}", "{{TABLE160}}", "{{TABLE900}}"), table_counts, strict=True):
        rendered = rendered.replace(key, count)
    out.write_text(rendered)
    print(out)


if __name__ == "__main__":
    main()
