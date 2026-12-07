"""Measure where the frozen source maps permit an already marked reference span to be read."""

import itertools
from collections import defaultdict
from functools import partial

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.report import table

from . import bank, select


def line_starts(body):
    return list(itertools.accumulate([0, *(len(s) for s in body.splitlines(keepends=True))]))


def original_interval(source, body, starts):
    if "absolute_start" in source:
        lo, hi = source["absolute_start"], source["absolute_end"]
    else:
        lo = starts[source["start_line"] - 1] + source.get("start_char", 0)
        hi = starts[source["end_line"] - 1] + source["end_char"]
    raw = body[lo:hi]
    assert raw == source["text"] or "\n".join(raw.splitlines()) == source["text"]
    return lo, hi


def annotations(ref, body, starts):
    """Match raw contract character offsets, release policy sentence starts, or DOM-transcribed text."""
    stable = [(c.lower(), i) for i, c in enumerate(body) if c.isalnum()]
    compact = "".join(c for c, _ in stable)
    offsets = [i for _, i in stable]
    groups = []
    for obj in ref["originalEvidence"]:
        text = obj["text"]
        if "start" in obj:
            lo, hi = obj["start"], obj["end"]
            assert body[lo:hi] == text
            choices = [(lo, hi)]
        elif "segmentIndex" in obj:
            lo = starts[obj["line"] - 1]
            assert body.startswith(text, lo), (ref["id"], obj["segmentIndex"])
            choices = [(lo, lo + len(text))]
        else:
            needle = "".join(c.lower() for c in text if c.isalnum())
            choices = []
            k = compact.find(needle) if needle else -1
            while k >= 0:
                choices.append((offsets[k], offsets[k + len(needle) - 1] + 1))
                k = compact.find(needle, k + 1)
        groups.append(choices)
    return groups


def is_visible(proofs, intervals, body):
    merged = []
    for lo, hi in sorted(set(intervals)):
        if merged and (lo <= merged[-1][1] or not body[merged[-1][1] : lo].strip()):
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    flags = [any(a <= lo <= hi <= b for a, b in merged for lo, hi in alternatives) for alternatives in proofs]
    return [i for i, v in enumerate(flags) if v]


def source_ranges(view, doc, digest, body, starts):
    assert all(s["document"] == doc and s["source_sha256"] == digest for s in view["sources"])
    return [original_interval(s, body, starts) for s in view["sources"]]


def evaluate():
    menus = {r["id"]: r for r in study.read(bank.MAIN / "packets.json")}
    baselines = {r["id"]: r for r in study.read(bank.ORDINARY / "packets.json")}
    actions = study.read(bank.MAIN / "bank.json")["queries"]
    refs = study.read(select.OUT / "original-reference.json")
    out = []
    for ref in refs:
        uid = ref["id"]
        doc = ref["document"]
        p = select.OUT / "corpus" / doc
        body = p.read_bytes().decode()
        starts = line_starts(body)
        witness = annotations(ref, body, starts)

        ranges = partial(source_ranges, doc=doc, digest=study.filehash(p), body=body, starts=starts)
        opening = ranges(menus[uid]["static"])
        row = dict(
            id=uid,
            family=ref["family"],
            marked=len(witness),
            located=sum(map(bool, witness)),
            multiplePositionAlternatives=sum(len(x) > 1 for x in witness),
            opening=is_visible(witness, opening, body),
        )
        for arm in ("flat", "nearby"):
            row[arm] = is_visible(witness, ranges(baselines[uid][arm]), body)
        opts = [(k, d["packet"]) for ops in actions[uid]["hits"].values() for k, d in ops.items()]
        choices = {}
        for label, allowed in (("nearbyOnly", {"nearby"}), ("allReads", {"nearby", "section", "table"})):
            scores = []
            available = [v for k, v in opts if k in allowed]
            for size in (0, 1, 2):
                for combo in itertools.combinations(available, size):
                    tokens = actions[uid]["openingTokens"] + sum(c["tokens"] for c in combo)
                    if tokens > 1200:
                        continue
                    flags = is_visible(witness, opening + [x for v in combo for x in ranges(v)], body)
                    scores.append((len(flags), -tokens, flags))
            hit, cost, flags = max(scores)
            choices[label] = dict(markedVisible=hit, sourceTokens=-cost, fragmentIndices=list(flags))
        row.update(choices)
        out.append(row)
    return out


def main():
    out = evaluate()
    groups = defaultdict(list)
    for r in out:
        groups[r["family"]].append(r)
        groups["all"].append(r)
    aggregate = {}
    for family, rows in groups.items():
        complete = [r for r in rows if r["marked"] and r["marked"] == r["located"]]
        counts = {}
        for arm in ("opening", "flat", "nearby", "nearbyOnly", "allReads"):
            n = [len(r[arm]) if isinstance(r[arm], list) else r[arm]["markedVisible"] for r in complete]
            counts[arm] = dict(
                any=sum(x > 0 for x in n), all=sum(x == r["marked"] for x, r in zip(n, complete, strict=True))
            )
        aggregate[family] = dict(
            denominator=len(rows),
            allMarksLocated=len(complete),
            missingKey=sum(not r["marked"] for r in rows),
            arms=counts,
        )
    study.write_once(bank.MAIN / "source-reach.json", dict(rows=out, byFamily=aggregate))
    body = [
        "# Could the reader reach the publisher-marked text?",
        "This exploratory diagnostic enumerated every allowed pair of successful opens on the frozen search hits. "
        "Both interactive menus had exactly the same possibilities. The oracle used source labels only after "
        "retrieval was frozen. It is an upper bound on reaching publisher-marked text. Judges evaluate meaning "
        "independently and accept other source passages. Privacy relevance marks need not all be required to answer.",
        table(
            [
                "Family",
                "Nonempty fully located key / cases",
                "Any / all, opening",
                "Flat",
                "Nearby",
                "Two nearby opens",
                "Any two opens",
            ],
            [
                [
                    fam,
                    f"{g['allMarksLocated']} / {g['denominator']}",
                    *[f"{v['any']} / {v['all']}" for v in g["arms"].values()],
                ]
                for fam, g in aggregate.items()
            ],
        ),
        "For contracts and policies the source locations use the publisher's character range or original segment "
        "identity. For government HTML we locate each marked phrase after removing punctuation, spacing and case. "
        "Any identical occurrence can count. Only visible original characters can cover a marked answer span. "
        "The counts exclude questions without a marked fragment, including the four empty privacy keys and three "
        "negative contract keys.",
    ]
    (bank.MAIN / "source-reach.md").write_text("\n\n".join(body) + "\n")
    print(aggregate["all"])


if __name__ == "__main__":
    main()
