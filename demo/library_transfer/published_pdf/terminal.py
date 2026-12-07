"""Complete the frozen PDF trials with explicit outcomes for models that tried to use an unavailable tool."""

import argparse
import gzip
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.visual_source import trial as visual
from demo.library_transfer.visual_source.native import attachment, runner

from . import native, ocr_control, prepare, search, strict_completion


class ToolAttempt(Exception):
    """The model used empty resource discovery on a source-only trial."""


def read_or_run(stage, label, prompt, schema, model, live, donor=None):
    dest = stage / "sessions" / label
    private = study.native.WORK / "sessions" / label
    invalid = stage / "terminal-exclusions" / (label + ".json")
    if invalid.exists():
        receipt = study.read(invalid)
        assert receipt["prompt"] == study.qc.digest(prompt.encode())
        assert receipt["model"] == model
        report = strict_completion.inspect(private)
        assert receipt["observed"] == report and report["tools"]
        raise ToolAttempt(label)
    if donor and not (dest / "receipt.json").exists():
        src = donor / "sessions" / label
        if (src / "receipt.json").exists():
            prior = study.read(src / "receipt.json")
            if (
                prior["model"] == model
                and prior["inputSHA256"] == study.qc.digest(prompt.encode())
                and prior["schemaSHA256"] == study.native.live.digest_obj(schema)
            ):
                import shutil

                dest.mkdir(parents=True, exist_ok=True)
                for attempt in prior["attempts"]:
                    filename = f"events-{attempt['n']}.jsonl.gz"
                    shutil.copyfile(src / filename, dest / filename)
                study.write_once(dest / "receipt.json", prior)
                study.write_once(
                    stage / "reused" / label / "lineage.json",
                    dict(stage=donor.name, path=label, originalHash=study.filehash(src / "receipt.json")),
                )
    try:
        return study.native.session(label, prompt, schema, model, live)
    except RuntimeError as err:
        if not live or not any(
            s in str(err) for s in ("Unexpected model event mcp_tool_call", "Inspect completed unpublished session")
        ):
            raise
        report = strict_completion.inspect(private)
        if not report["tools"]:
            raise
        study.write_once(
            invalid, dict(label=label, prompt=study.qc.digest(prompt.encode()), model=model, observed=report)
        )
        raise ToolAttempt(label) from err


def run(panel, repaired, workers, live):
    source = ocr_control.OUT if repaired else prepare.OUT
    stage = study.root_for(("published-pdf-ocr-" if repaired else "published-pdf-") + panel.lower())
    donor = study.root_for("published-pdf-" + panel.lower()) if repaired else None
    files = sorted((source / panel / "openings").glob("*.json.gz"))
    assert len(files) == 14
    rows = {r["id"]: r for f in files for r in json.loads(gzip.decompress(f.read_bytes()))["rows"] if r["native"]}
    assert len(rows) == 28
    goldfile = prepare.DATA / "mmlong-samples-v2.json"
    assert prepare.blob(goldfile.read_bytes()) == study.read(source / "selection.json")["annotationBlob"]
    gold = {(r["doc_id"], r["question"]): r["answer"] for r in study.read(goldfile)}
    study.write_once(
        stage / "terminal-policy.json",
        dict(
            sourceFiles={p.name: study.filehash(p) for p in files},
            implementation=study.filehash(Path(__file__)),
            priorProtocol=study.filehash(Path(native.__file__)),
            instructions=native.RULES,
            grading=native.GRADE,
            policy="Keep successful source-only answers. Count a terminal empty-discovery model turn as failure, retain "
            "all earlier rejected attempts and report a first-attempt sensitivity. A missing judgment stays missing.",
        ),
    )
    with study.context(stage, stage.name), runner():
        if live:
            study.native.preflight()

        def answer(job):
            q, tier, arm = job
            r = rows[q]
            text, image, sha = native.visible(r, arm)
            label = f"answer/{tier}/{q}-{arm}"
            prompt = native.RULES + "\nQuestion\n" + r["question"] + "\n" + text
            meta = dict(id=q, tier=tier, arm=arm, label=label, imageSHA256=sha)
            try:
                with attachment(image, sha):
                    rec = read_or_run(stage, label, prompt, visual.ANSWER, study.native.MODELS[tier], live, donor)
            except ToolAttempt:
                return dict(**meta, status="protocol-failure")
            return dict(
                **meta,
                status="answered",
                answer=rec["decision"],
                thread=rec["thread"],
                usage=rec["usage"],
                elapsedMs=sum(x["elapsedMs"] for x in rec["attempts"]),
                hash=rec["inputSHA256"],
            )

        jobs = [(q, t, a) for q in sorted(rows) for t in study.native.MODELS for a in search.ARMS]
        random.Random(621607).shuffle(jobs)
        with ThreadPoolExecutor(workers) as pool:
            answers = list(pool.map(answer, jobs))
        study.write_once(stage / "answers-with-status.json", answers)
        print(stage.name, "answers", sum(r["status"] == "answered" for r in answers), "/", len(answers), flush=True)
        cards = {}
        ids = {}
        for a in answers:
            if a["status"] != "answered":
                continue
            row = rows[a["id"]]
            text, img, sha = native.visible(row, a["arm"])
            card = dict(
                question=row["question"],
                reference=gold[row["document"], row["question"]],
                source=text,
                candidate=a["answer"],
            )
            key = visual.sha(card)[:20]
            ids[a["label"]] = key
            cards[key] = (card, img, sha)
        votes = {k: [] for k in cards}
        for i, role in enumerate(
            (
                "Examine source and units independently.",
                "Check every claim and its actual citation independently.",
                "Independently resolve the correctness and support category.",
            )
        ):
            selected = sorted(
                k
                for k in cards
                if i < 2 or len({v["category"] for v in votes[k]}) != 1 or any(v["category"] is None for v in votes[k])
            )

            def judge(k, number=i + 1, guide=role):
                card, img, sha = cards[k]
                prompt = guide + "\n" + native.GRADE + "\n" + json.dumps(card, ensure_ascii=False)
                try:
                    with attachment(img, sha):
                        receipt = read_or_run(
                            stage, f"review/r{number}-{k}", prompt, native.SCHEMA, study.JUDGE, live, donor
                        )
                    return k, dict(**receipt["decision"], thread=receipt["thread"])
                except ToolAttempt:
                    return k, dict(category=None, reason="Failed source-only reviewer protocol")

            with ThreadPoolExecutor(workers) as pool:
                for k, val in pool.map(judge, selected):
                    votes[k].append(val)
        grades = []
        for a in answers:
            if a["status"] == "answered":
                seq = votes[ids[a["label"]]]
                categories = [v["category"] for v in seq if v["category"] is not None]
                category = (
                    categories[-1]
                    if len(categories) >= 2
                    and (len(seq) == 2 or seq[-1]["category"] is not None or len(set(categories)) == 1)
                    else None
                )
            else:
                category = "incorrect"
            grades.append(dict(**a, category=category))
        study.write_once(stage / "reviews-with-status.json", dict(rows=grades, votes=votes))
        print(
            stage.name,
            {
                arm: sum(r["category"] == "correct_fully_supported" for r in grades if r["arm"] == arm)
                for arm in search.ARMS
            },
            flush=True,
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices="AB")
    cli.add_argument("--ocr", action="store_true")
    cli.add_argument("--workers", type=int, default=3, choices=range(1, 5))
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    run(args.panel, args.ocr, args.workers, not args.verify)
