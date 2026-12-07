"""Show exactly what a paper reader received on a reserved, previously unseen question."""

import argparse
import gzip
import json

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet

from . import native, prepare, retrieve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id", nargs="?")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--arm", choices=retrieve.ARMS, default="paragraph")
    parser.add_argument("--model", choices=tuple(study.native.MODELS))
    opt = parser.parse_args()
    rows = [q for p in "AB" for q in study.read(prepare.OUT / p / "neutral.json")]
    if opt.list:
        for q in rows:
            print(q["panel"], q["id"], q["title"], q["question"], sep=" | ")
        return
    found = [q for q in rows if opt.id and q["id"].startswith(opt.id)]
    if len(found) != 1:
        parser.error("Choose one unambiguous original question ID from --list")
    q = found[0]
    root = prepare.OUT / q["panel"]
    blob = root / "openings" / (q["id"] + ".json.gz")
    if not (root / "retrieval-lock.json").exists():
        parser.error("The source panel is still being built")
    assert study.filehash(blob) == study.read(root / "retrieval-lock.json")["files"][q["id"]]
    receipt = json.loads(gzip.decompress(blob.read_bytes()))
    file = root / "corpus" / q["document"]
    assert study.filehash(file) == q["sha256"] == receipt["source"]
    s = Source(file.read_bytes().decode())
    v = receipt["rows"][0]["views"][opt.arm + "/900"]
    packet = Packet(s, q["document"], 900)
    text = "\n\n".join(packet.card(a, b) for a, b in v["ranges"])
    assert study.qc.digest(text.encode()) == v["sha256"]
    print(q["title"], q["question"], f"{opt.arm} · {v['tokens']} rendered source tokens", text, sep="\n\n")
    if opt.model:
        if opt.arm not in retrieve.NATIVE:
            parser.error("The selected arm is a source-only sensitivity")
        runs = [native.stage(q["panel"], b) for b in (1, 2)]
        where = next(
            (
                r
                for r in runs
                if (r / "quota-guard.json").exists()
                and any(a["id"] == q["id"] for a in study.read(r / "questions.json"))
            ),
            None,
        )
        if where is None:
            parser.error("The model answer and blind grade for this question have not finished")

        def crit(r):
            return r["id"] == q["id"] and r["arm"] == opt.arm and r["tier"] == opt.model

        answer = next(a for a in study.read(where / "answers.json") if crit(a))
        grade = next(g for g in study.read(where / "reviews.json")["rows"] if crit(g))
        print(f"\n{opt.model} · fully supported {grade['supported']}\n{answer['answer']}\n\n{grade['reason']}")


if __name__ == "__main__":
    main()
