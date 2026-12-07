"""Blind-review sensitivity for citations that span multiple original results from one frozen source revision."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from quota_cli import check_login, completion, digest, encode, load, save
from run_pilot import (
    GRADE,
    GRADE_SCHEMA,
    JUDGES,
    adjudication_flags,
    check_source_values,
    citations,
    delivered_span,
    original_rows,
    whole_pass,
)
from run_source_context import JUDGE, JUDGE_NOTE, ContextPilot, configure_model

from fli_demo.section_discovery import load_sections

NOTE = (
    "A citation spanning multiple results is valid when every line appeared in delivered source rows from the same "
    "original document revision. The exact verified text for these citations is also shown, with its heading "
    "paths by line range. No unseen source line is supplied. Determine substantive support from original content."
)


def prepare_union_evidence(case, answer, source_rows, corpus, sections=None):
    """Return blinded judge input, qualifying cross-result references and actually invalid references."""
    source_rows = list(source_rows)
    check_source_values(source_rows, corpus)
    sections = sections if sections is not None else {s.reference: s for s in load_sections(corpus)}
    visible, source_table = {}, {}
    for row in source_rows:
        section = sections[row["reference"]]
        assert section.document.name == row["document"] and list(section.path) == row["heading_path"]
        assert section.document.sha256 == row["source_sha256"]
        src = {"citation": row["citation"], "text": row["text"], "authoredHeadingPath": row["heading_path"]}
        source_table[encode(src)] = src
        for n in range(row["start_line"], row["end_line"] + 1):
            k = row["document"], n
            entry = row["source_sha256"], section
            if k in visible and visible[k] != entry:
                raise ValueError("Conflicting original ownership of the same source line")
            visible[k] = entry
    spanning, invalid, stitched = [], [], []
    for ref in sorted(citations(answer)):
        if delivered_span(ref, source_rows):
            continue
        doc, start, end = ref
        if not (0 < start <= end and end - start + 1 <= len(visible)) or any(
            (doc, n) not in visible for n in range(start, end + 1)
        ):
            invalid.append(ref)
            continue
        owners = [visible[doc, n] for n in range(start, end + 1)]
        if len({sha for sha, _ in owners}) != 1:
            invalid.append(ref)
            continue
        paths = []
        for n, (_, section) in enumerate(owners, start):
            if not paths or tuple(paths[-1]["headingPath"]) != section.path:
                paths.append({"fromLine": n, "throughLine": n, "headingPath": list(section.path)})
            else:
                paths[-1]["throughLine"] = n
        stitched.append(
            {
                "citation": f"{doc}:L{start}-L{end}",
                "text": owners[0][1].document.read(start, end),
                "authoredHeadingPathsByRange": paths,
            }
        )
        spanning.append(ref)
    packet = {
        "question": case["question"],
        "answer": answer,
        "unanswerable": case["unanswerable"],
        "claims": [{"id": c["id"], "fact": c["fact"]} for c in case["claims"]],
        "deliveredSources": sorted(source_table.values(), key=lambda s: s["citation"]),
        "verifiedContinuousCitations": stitched,
    }
    return packet, spanning, invalid


def review_union(case, answer, source_rows, corpus, work, quota_state, until, sections=None):
    """Run two blinded reviews and a third independent adjudicator for any material disagreement."""
    packet, spanning, invalid = prepare_union_evidence(case, answer, source_rows, corpus, sections)
    key = digest(encode(packet).encode())
    folder = work / key
    exempt = {c["id"] for c in case["claims"] if case["unanswerable"] and c.get("abstention")}
    allowed = citations(answer) - set(invalid)
    ids = sorted(c["id"] for c in case["claims"])
    opts = SimpleNamespace(until=until, quota_state=quota_state)
    configure_model(JUDGE)
    any_rejected_support = False
    grades = []
    receipts = []
    for i, note in enumerate(JUDGES):
        if i == 2 and not any_rejected_support and adjudication_flags(grades[0]) == adjudication_flags(grades[1]):
            break
        prompt = "\n".join([note, GRADE, JUDGE_NOTE, NOTE, encode(packet)])
        order = folder / f"judge-{i + 1}"
        ContextPilot.guard(opts)
        grade, receipt = completion(prompt, GRADE_SCHEMA, order, folder / "neutral")
        if sorted(c["id"] for c in grade["claims"]) != ids:
            ContextPilot.guard(opts)
            grade, receipt = completion(
                "Return exactly one claim record per required ID.\n" + prompt,
                GRADE_SCHEMA,
                folder / f"judge-{i + 1}-ids",
                folder / "neutral",
            )
        if sorted(c["id"] for c in grade["claims"]) != ids:
            raise ValueError("Blind review omitted required facts")
        for c in grade["claims"]:
            cited = set().union(*(citations(s) for s in c["citations"]))
            approved = bool(c["supported"] and c["correct"] and cited <= allowed and (cited or c["id"] in exempt))
            any_rejected_support |= bool(c["supported"] and not approved)
            c["supported"] = approved
        if invalid:
            grade["materialExtra"] = True
        grades.append(grade)
        receipts.append({k: receipt[k] for k in ("inputHash", "outputHash", "schemaHash", "model", "usage", "attempt")})
    chosen = grades[-1] if len(grades) == 3 else grades[0]
    out = {
        "pass": whole_pass(chosen),
        "grade": chosen,
        "blindVerdicts": [whole_pass(g) for g in grades],
        "adjudicated": len(grades) == 3,
        "receipts": receipts,
        "spanning": spanning,
        "invalid": invalid,
    }
    save(folder / "result.json", out)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ["study", "work", "scorecard", "output", "quota-state"]:
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--until", type=datetime.fromisoformat, required=True)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    if a.until.tzinfo is None:
        p.error("Supply an absolute stop time with offset")
    check_login()
    configure_model(JUDGE)
    d = load(a.scorecard)
    corpus = a.study / "corpus"
    gp = a.study / "evaluation/gold.json"
    assert d["freeze"]["manifest"]["goldSHA256"] == digest(gp.read_bytes())
    assert {f.name: digest(f.read_bytes()) for f in corpus.glob("*.md")} == d["freeze"]["manifest"]["documents"]
    gold = {q["id"]: q for q in load(gp)}
    sections = {s.reference: s for s in load_sections(corpus)}

    def run(r):
        result = {
            "id": r["id"],
            "arm": r["arm"],
            "model": r["model"],
            "repeat": r["repeat"],
            "strict": r["pass"],
            "pass": r["pass"],
        }
        if not r["invalidCitations"]:
            return result
        # Reconstruct the actual delivered rows and verify the recorded hashes before rescreening them.
        from run_pilot import slug

        raw = load(a.work / r["model"] / r["arm"] / "answers" / (slug((r["id"], "passages", r["repeat"])) + ".json"))
        assert raw["answer"] == r["answer"] and [digest(encode(o["result"]).encode()) for o in raw["observations"]] == [
            act["responseSHA256"] for act in r["actions"]
        ]
        rows = list(original_rows(raw))
        case = gold[r["id"]]
        _, span, invalid = prepare_union_evidence(case, r["answer"], rows, corpus, sections)
        assert set(span) | set(invalid) == {tuple(x) for x in r["invalidCitations"]}
        result.update(spanning=span, invalid=invalid)
        if span and not invalid:
            result["review"] = review_union(
                case, r["answer"], rows, corpus, a.work / "union-review", a.quota_state, a.until, sections
            )
            result["pass"] = result["review"]["pass"]
        return result

    with ThreadPoolExecutor(a.workers) as pool:
        rows = list(pool.map(run, d["trials"]))
    totals = {}
    for model in d["freeze"]["answerModels"]:
        totals[model] = {}
        for arm in d["freeze"]["arms"]:
            sub = [r for r in rows if r["model"] == model and r["arm"] == arm]
            totals[model][arm] = {
                "trials": len(sub),
                "strict": sum(r["strict"] for r in sub),
                "continuous": sum(r["pass"] for r in sub),
                "reviewed": sum("review" in r for r in sub),
            }
    save(
        a.output,
        {
            "primarySHA256": digest(a.scorecard.read_bytes()),
            "alternateGraderSHA256": digest(Path(__file__).read_bytes()),
            "scope": (
                "Post-hoc sensitivity. Rescored cases with a newly valid cross-result reference and no remaining "
                "invalid reference. All other frozen original verdicts retained."
            ),
            "byModel": totals,
            "trials": rows,
        },
    )
    print(encode(totals))


if __name__ == "__main__":
    main()
