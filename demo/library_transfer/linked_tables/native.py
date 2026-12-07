"""Answer the reserved table questions using the unchanged model, citation and double-review protocol."""

import argparse
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import review_completeness, study
from demo.library_transfer.reader.engine import tokens

from . import outcomes, prepare, reader

ARMS = ["flat", "nearby", "independent", "relocated", "linked"]


def stage(panel, scope):
    return f"hybridqa-{scope}-{panel.lower()}"


def seal(panel, scope):
    base = prepare.OUT
    source = base / panel
    which = stage(panel, scope)
    out = study.root_for(which)
    fixture = out / "fixture"
    fixture.mkdir(parents=True, exist_ok=True)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return out
    gate = study.read(base / "outcomes.json")
    assert scope + "/900" in gate["promoted"]
    protocol = study.read(base / "selection.json")
    selection = protocol["groups"][panel]
    reserved = set(protocol["reserve"][panel])
    lib = reader.Library(selection)
    labels = {r["question_id"]: r for r in study.read(prepare.DATA / "hybridqa-dev.json")}
    items, rubric = [], []
    files = [
        base / "selection.json",
        base / "outcomes.json",
        source / "freeze.json",
        source / "sources.json.gz",
        Path(__file__),
        Path(reader.__file__),
        Path(outcomes.__file__),
        Path(review_completeness.__file__),
    ]
    for rec in selection:
        key = rec["id"]
        if key not in reserved:
            continue
        gold = labels[key]
        assert (gold["question"], gold["table_id"]) == (rec["question"], rec["table"])
        label = gold["answer-text"]
        rubric.append(
            dict(
                id=key,
                question=rec["question"],
                genre="Linked tables",
                kind="public question",
                answer=label,
                facts=[
                    dict(
                        text=f"The original question is answered by {label}. Accept equivalent "
                        "wording. Verify the cited evidence establishes the entity, requested qualifier or "
                        "relationship, and any comparison or calculation the question requires."
                    )
                ],
            )
        )
        f = source / (prepare.sha(key)[:20] + ".json.gz")
        files.append(f)
        opening = outcomes.load(f)["ranges"][scope]
        packet = dict(id=key, question=rec["question"], genre="Linked tables", kind="public question")
        for arm in ARMS:
            v = opening[f"{arm}/900"]
            spans = [reader.Span(*s) for s in v["ranges"]]
            text = "\n\n".join(lib.card(s) for s in spans)
            assert prepare.sha(text) == v["sha256"] and tokens(text) == v["tokens"] <= 900
            packet[arm] = dict(text=text, tokens=v["tokens"], ranges=v["ranges"])
        items.append(packet)
    assert len(items) == len(reserved) == 16
    study.write_once(fixture / "gold.json", rubric)
    args = SimpleNamespace(stage=which, cap=900, arms=ARMS, reuse_baselines=None, seal_file=files)
    study.design(args, out, fixture)
    study.write_once(out / "packets.json", items)
    study.write_once(
        out / "freeze.json",
        dict(
            designSHA256=study.filehash(out / "design.json"),
            packetsSHA256=study.filehash(out / "packets.json"),
            sourceScope=scope,
        ),
    )
    return out


def run(panel, scope, workers):
    out = seal(panel, scope)
    with study.context(out, out.name), review_completeness.validate_batches(out):
        assert study.native.live.USAGE_CEILING == 90
        if not (out / "answers.json").exists():
            study.answers(out, out.name, True, workers)
        study.answers(out, out.name, False, workers)
        if not (out / "reviews.json").exists():
            study.grades(out, True, workers)
        study.grades(out, False, workers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seal", "run"))
    parser.add_argument("panel", choices="AB")
    parser.add_argument("scope", choices=("library", "supplied"))
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    a = parser.parse_args()
    if a.action == "seal":
        seal(a.panel, a.scope)
    else:
        run(a.panel, a.scope, a.workers)
