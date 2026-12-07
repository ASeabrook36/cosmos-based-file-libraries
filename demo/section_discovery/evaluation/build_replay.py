"""Build a standalone, offline HTML viewer from the published scorecard and frozen source files."""

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def read_json(path):
    return json.loads(path.read_bytes())


def load_study(scorecard, passage_control=None):
    record = read_json(scorecard)
    if passage_control:
        extra = read_json(passage_control)
        if (
            extra["primaryReference"]["sha256"] != hashlib.sha256(scorecard.read_bytes()).hexdigest()
            or extra["questions"] != record["questions"]
            or extra["model"] != record["model"]
        ):
            raise ValueError("Supplementary passage-only control must match this primary study")
        record["trials"] = extra["trials"] + record["trials"]
        record["byArm"] = {"passage_only": extra["byArm"]["passage_only"], **record["byArm"]}
    return record


def build(scorecard, output, study=None, passage_control=None, context_diagnostic=None):
    record = load_study(scorecard, passage_control)
    manifest = record["manifest"]
    base = study if study else HERE.parent
    arms = tuple(record["byArm"])
    docs = {}
    for name, expected in manifest["documents"].items():
        if Path(name).name != name:
            raise ValueError("Expected a direct corpus filename")
        source = (base / "corpus" / name).read_bytes()
        if hashlib.sha256(source).hexdigest() != expected:
            raise ValueError(f"Source differs from the measured revision: {name}")
        docs[name] = source.decode("utf-8").splitlines()
    gold_file = base / "evaluation/gold.json"
    if hashlib.sha256(gold_file.read_bytes()).hexdigest() != manifest["goldSHA256"]:
        raise ValueError("Rubric differs from the measured revision")
    gold = {entry["id"]: entry for entry in read_json(gold_file)}
    trials = record["trials"]
    expected_keys = {(q, arm, repeat) for q in gold for arm in arms for repeat in (1, 2)}
    observed_keys = {(t["id"], t["arm"], t["repeat"]) for t in trials}
    if expected_keys != observed_keys or len(trials) != len(expected_keys):
        raise ValueError("Scorecard requires two runs for each question and condition")
    facts = {value["id"]: value["fact"] for entry in gold.values() for value in entry["claims"]}
    for arm in arms:
        subset = [t for t in trials if t["arm"] == arm]
        summary = record["byArm"][arm]
        if len(subset) != summary["trials"] or sum(t["pass"] for t in subset) != summary["strictPasses"]:
            raise ValueError(f"Trial grades differ from aggregate results: {arm}")
    payload = {
        "questions": [{**q, "category": gold[q["id"]]["category"]} for q in record["questions"]],
        "facts": facts,
        "trials": [
            {
                k: trial[k]
                for k in (
                    "id",
                    "arm",
                    "repeat",
                    "pass",
                    "answer",
                    "claims",
                    "materialExtra",
                    "gradeReason",
                    "adjudicated",
                    "actions",
                    "wallSeconds",
                    "usage",
                )
            }
            for trial in trials
        ],
        "byArm": record["byArm"],
        "diagnostics": record["sourceOnlyDiagnostics"],
        "documents": docs,
        "date": record["date"],
        "model": record["model"],
        "scorecardHash": hashlib.sha256(scorecard.read_bytes()).hexdigest(),
    }
    if context_diagnostic:
        context = read_json(context_diagnostic)
        freeze = context["freeze"]
        if freeze["baselineSHA256"] != payload["scorecardHash"] or freeze["goldSHA256"] != manifest["goldSHA256"]:
            raise ValueError("Context diagnostic differs from the primary evidence")
        for lines in freeze["newOriginalLines"].values():
            for row in lines:
                if "\n".join(docs[row["file"]][row["start"] - 1 : row["end"]]) != row["text"]:
                    raise ValueError("Context line differs from frozen original")
        payload["contextDiagnostic"] = {"cases": context["cases"], "added": freeze["newOriginalLines"]}
    if study:
        linked = "linked_evidence" in arms
        compared = ["headings", "passages"]
        title = "Finding the rule that applies"
        if linked:
            compared = ["linked_evidence", "global_evidence"]
            title = "Following references between rules"
        if "anchored_evidence" in arms:
            compared = ["anchored_evidence", "global_evidence"]
            title = "Choosing which reference to follow"
        long_sections = record["study"].endswith("(long-sections)")
        if long_sections:
            title = "Reading a distant exception"
        if passage_control:
            compared = ["headings", "passage_only"]
        payload["study"] = {
            "title": title,
            "literalPassages": long_sections,
            "description": (
                f"{len(arms)} local retrieval setups answered the same {len(gold)} questions twice "
                f"using {len(docs)} unfamiliar fictional documents. Inspect the answers, the sources "
                "the assistant actually opened, and the facts each answer needed."
            ),
            "compared": compared,
            "method": (
                "Each setup received the same three opening passages. Heading-enabled setups also received "
                "up to three section suggestions. The assistant could search again or read an original section "
                "up to three times. "
                + (
                    "Extra-passage setups received up to two more original passages per section search. "
                    "Global ranking and following printed references were compared under the same slot limit. "
                    if linked
                    else (
                        "The descriptions setup also indexed and displayed source-only descriptions. "
                        if "descriptions" in arms
                        else ""
                    )
                )
                + (
                    "Literal passage search allowed only reformulated searches. "
                    + ("This supplementary arm ran after the first three. " if passage_control else "")
                    if long_sections or passage_control
                    else ""
                )
                + (
                    "The revised method keeps a global passage and can follow one locally relevant reference. "
                    if "anchored_evidence" in arms
                    else ""
                )
                + "Two blind reviewers graded each answer. A third reviewed disagreements."
            ),
        }
    else:
        payload["version"] = read_json(HERE.parent / "provenance/sources.json")[0]["upstreamVersion"]
        payload["license"] = (HERE.parent / "provenance/COPYING").read_text()
    template = (HERE / "replay_template.html").read_text(encoding="utf-8")
    marker = "__PILOT_DATA_JSON__"
    assert template.count(marker) == 1
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(template.replace(marker, data), encoding="utf-8")
    print(f"Wrote {len(trials)} trials and {len(docs)} verified sources to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", type=Path, default=ROOT / "records/local-section-discovery-pilot-20261203.json")
    parser.add_argument("--output", type=Path, default=ROOT / "output/section-discovery-replay.html")
    parser.add_argument("--study", type=Path, help="Hard-study directory containing corpus and evaluation")
    parser.add_argument("--passage-control", type=Path, help="Supplementary control bound to the primary scorecard")
    parser.add_argument("--context-diagnostic", type=Path, help="Paired before-and-after source context")
    args = parser.parse_args()
    build(args.scorecard, args.output, args.study, args.passage_control, args.context_diagnostic)
