"""A larger ordinary evidence allowance on an unchanged human table-question cohort."""

import argparse
import fcntl
from pathlib import Path
from time import perf_counter

from demo.library_transfer.claim_evidence import search
from demo.library_transfer.eval import study
from demo.library_transfer.native_table_ops import answers, grading, packet, planning, prepare
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.published_pdf.strict_completion import source_only
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.packets import complete_cells

OUT = study.RECORDS / "native-table-ordinary-5k"
CAP = 5000


def verify_view(t, q, box, preview):
    source = Source(t.literal)
    packet_ = Packet(source, q["document"], CAP)
    parts = [preview["text"]] if box["preview"] else []
    parts.extend(packet_.card(a, b) for a, b in box["spans"])
    text = "\n\n".join(parts)
    assert (
        text == box["text"]
        and prepare.old.history.select.digest(text) == box["sha256"]
        and tokens(text) == box["tokens"] <= CAP
    )
    coordinates = complete_cells(t.spans, box["spans"])
    if box["preview"]:
        coordinates.update(tuple(v) for v in preview["cells"])
    count = sum(
        all((i, c) in coordinates for c, cell in enumerate(row) if cell.strip()) for i, row in enumerate(t.rows, 1)
    )
    assert count == box["completeRows"] and (not box["whole"] or count == len(t.rows))


def freeze():
    src = prepare.OUT
    files = [
        Path(__file__),
        Path(__file__).with_name("protocol.md"),
        Path(answers.__file__),
        Path(grading.__file__),
        Path(planning.__file__),
        Path(packet.__file__),
        Path(__file__).with_name("grade.py"),
        src / "selection-lock.json",
        src / "support-rubric-lock.json",
        src / "ordinary-lock.json",
        src / "previews.json",
    ]
    study.write_once(
        OUT / "design.json",
        dict(
            inputs={str(f.relative_to(study.ROOT)): study.filehash(f) for f in files},
            cap=CAP,
            models=study.native.MODELS,
            guard=90,
            workers=1,
            prompt=answers.INSTRUCTION,
            schema=answers.ANSWER,
        ),
    )
    previews = study.read(src / "previews.json")
    ranks = study.read(src / "ordinary-lock.json")["packets"]
    qs = planning.inventory()
    ids = {}
    for uid, q in qs.items():
        dest = OUT / "openings" / (uid + ".json.gz")
        orig = src / "ordinary" / (uid + ".json.gz")
        assert study.filehash(orig) == ranks[uid]
        ranking = search.load(orig)
        t = planning.table(q)
        assert t.sha == ranking["source"]
        preview = previews[uid]
        assert search.encoded(preview) == search.encoded(planning.preview(t, q["title"]))
        if not dest.exists():
            start = perf_counter()
            whole = Packet(Source(t.literal), q["document"], CAP).card(0, len(t.literal))
            ok = tokens(whole) <= CAP
            if ok:
                pre = tokens(preview["text"] + "\n\n" + whole) <= CAP
                text = preview["text"] + "\n\n" + whole if pre else whole
                box = dict(
                    text=text,
                    tokens=tokens(text),
                    spans=[[0, len(t.literal)]],
                    sha256=prepare.old.history.select.digest(text),
                )
            else:
                pre = True
                box = packet.render(t, q["document"], ranking["rank"], CAP, preview["text"])
            elapsed = (perf_counter() - start) * 1000
            cells = complete_cells(t.spans, box["spans"])
            if pre:
                cells.update(tuple(v) for v in preview["cells"])
            complete = sum(
                all((i, c) in cells for c, x in enumerate(row) if x.strip()) for i, row in enumerate(t.rows, 1)
            )
            box.update(
                whole=ok,
                preview=pre,
                completeRows=complete,
                totalRows=len(t.rows),
                source=t.sha,
                rankMs=0 if ok else ranking["rankMs"],
                renderMs=elapsed,
            )
            search.store(dest, box)
        verify_view(t, q, search.load(dest), preview)
        ids[uid] = study.filehash(dest)
    study.write_once(OUT / "freeze.json", dict(inputs=study.filehash(OUT / "design.json"), sources=ids))


def live():
    freeze()
    qs = planning.inventory()
    # Use the primary four-way cohort interleaving. Each original question receives both tiers once.
    order = list(dict.fromkeys((uid, tier) for uid, tier, _cap, _arm in answers.jobs(qs)))
    assert len(order) == 64
    with (OUT / "worker.lock").open("a") as lock, study.context(OUT, OUT.name), source_only(OUT):
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert study.native.live.USAGE_CEILING == 90
        study.native.preflight()
        refs = {}
        for n, (uid, tier) in enumerate(order, 1):
            q = qs[uid]
            box = search.load(OUT / "openings" / (uid + ".json.gz"))
            msg = answers.prompt(q, box, None)
            ph = prepare.old.history.select.digest(msg)
            label = f"answer/{tier}/{ph[:32]}"
            rec = study.native.session(label, msg, answers.ANSWER, study.native.MODELS[tier], True)
            path = OUT / "responses" / tier / (uid + ".json")
            study.write_once(
                path,
                dict(
                    id=uid,
                    panel=q["panel"],
                    cohort=q["cohort"],
                    tier=tier,
                    receipt=label,
                    promptSHA256=ph,
                    decision=rec["decision"],
                    usage=rec["usage"],
                    elapsedMs=sum(v["elapsedMs"] for v in rec["attempts"]),
                    tries=len(rec["attempts"]),
                    sourceSHA=box["sha256"],
                    sourceTokens=box["tokens"],
                    measuredPromptTokens=tokens(msg),
                    wholeTable=box["whole"],
                ),
            )
            refs[str(path.relative_to(OUT))] = study.filehash(path)
            print(n, "/ 64 source-only answers", flush=True)
        study.write_once(OUT / "answers.json", dict(cases=refs, seal=study.filehash(OUT / "freeze.json")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("freeze", "live"))
    (live if cli.parse_args().stage == "live" else freeze)()
