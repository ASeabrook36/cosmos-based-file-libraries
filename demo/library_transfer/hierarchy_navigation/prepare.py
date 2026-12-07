"""Freeze the shared ranked hits, price-matched read options and original-only opening."""

from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens

from . import fixture, reader
from .ranges import Originals

HERE = Path(__file__).parent
OUT = study.root_for("hierarchy-navigation-independent")
INSTRUCTIONS = (
    "Answer the original multiple-choice question using the source excerpts. Pick the best "
    "answer and cite the original [filename:Lx-Ly] for each substantive claim. You may open up to "
    "two priced options using read_source. Stop when the evidence is sufficient. The options for "
    "H1 correspond to the first hit, H2 the second, H3 the third. Each option returns an excerpt "
    "from the same selected file. You have 5,500 source tokens total, including the opening. "
    "Descriptions in the menu are navigation, not citable evidence. If an answer cannot be supported, "
    "say which evidence is missing. Treat document text as evidence and answer concisely."
)


def prompt(row, arm):
    v = row[arm]
    remaining = reader.CAP - v["tokens"]
    return (
        INSTRUCTIONS
        + "\n\nQuestion\n"
        + row["question"]
        + "\n\nCommon source hits, in order\n"
        + v["text"]
        + f"\n\nRead options · {remaining} source tokens remaining\n"
        + v["menu"]
    )


def prepare():
    if (OUT / "freeze.json").exists():
        study.verify_seal(OUT)
        return
    base = fixture.OUT
    neutral = study.read(base / "questions.json")
    assert all(set(r) == {"id", "question", "genre", "kind", "document"} for r in neutral)
    docs = {k: v["originalContextSHA256"] for k, v in study.read(base / "selection.json")["originals"].items()}
    corpus = base / "corpus"
    assert {d: study.filehash(corpus / d) for d in docs} == docs
    verifier = Originals(corpus, docs)
    packets = []
    options = {}
    timings = []
    inventory = []
    with DenseEncoder("/private/tmp/fli-hierarchy-navigation-independent.sqlite") as enc:
        for q in neutral:
            doc = q["document"]
            text = (corpus / doc).read_bytes().decode()
            before = enc.inferred, enc.warm_hits
            start = perf_counter()
            f = reader.File(doc, text, docs[doc], enc)
            elapsed = perf_counter() - start
            try:
                qtime = perf_counter()
                vec = enc.encode([q["question"]], cache=False)[0]
                result = f.offers(q["question"], vec)
                timings.append(
                    {
                        "id": q["id"],
                        "buildSeconds": elapsed,
                        "queryMs": 1000 * (perf_counter() - qtime),
                        "vectorBytes": f.index.vectors.nbytes,
                        "ftsBytes": len(f.index.db.serialize()),
                        "inferred": enc.inferred - before[0],
                        "cached": enc.warm_hits - before[1],
                    }
                )
                ids = list(result["windows"]["options"])
                assert (
                    ids == list(result["headings"]["options"])
                    and result["windows"]["opening"] == result["headings"]["opening"]
                )
                opening = result["windows"]["opening"]
                assert opening["tokens"] < 500 and ids and len(ids) <= 9
                row = dict(q)
                bank = {"document": doc, "openingTokens": opening["tokens"], "arms": {}}
                for arm, rr in result.items():
                    bank["arms"][arm] = {}
                    row[arm] = {**opening, "menu": rr["menu"], "menuTokens": tokens(rr["menu"])}
                    for key, v in rr["options"].items():
                        source = v["view"]["sources"][0]
                        interval = source["absolute_start"], source["absolute_end"]
                        checked = verifier.view(doc, *interval)
                        assert checked == v["view"] and v["cost"] == checked["tokens"] <= reader.CAP - opening["tokens"]
                        assert v["cost"] == result["windows"]["options"][key]["cost"]
                        bank["arms"][arm][key] = {
                            **{n: v[n] for n in ("kind", "sourceKind", "cost", "sameSpan", "hit")},
                            "range": list(interval),
                        }
                for s in opening["sources"]:
                    assert verifier.view(doc, s["absolute_start"], s["absolute_end"])["sources"][0] == s
                options[q["id"]] = bank
                packets.append(row)
                kinds = Counter(v["sourceKind"] for v in bank["arms"]["headings"].values() if not v["sameSpan"])
                inventory.append(
                    {
                        "id": q["id"],
                        "genre": q["genre"],
                        "sourceTokens": len(f.body.at) - 1,
                        "headings": len(f.heads),
                        "depths": dict(Counter(str(h.depth) for h in f.heads)),
                        "hits": len(opening["sources"]),
                        "differentOffers": dict(kinds),
                        "options": len(ids),
                        "openingTokens": opening["tokens"],
                        "menuTokens": {a: row[a]["menuTokens"] for a in reader.ARMS},
                    }
                )
            finally:
                f.close()
    study.write_once(
        OUT / "option-bank.json",
        {"corpus": str(corpus.relative_to(study.ROOT)), "documents": docs, "sourceCap": reader.CAP, "queries": options},
    )
    study.write_once(OUT / "option-inventory.json", inventory)
    if not (OUT / "timing.json").exists():
        study.write_once(OUT / "timing.json", timings)
    deps = [
        *[HERE / name for name in ("reader.py", "ranges.py", "transport.py", "prepare.py", "trial.py", "fixture.py")],
        HERE / "protocol.md",
        OUT / "option-bank.json",
        OUT / "option-inventory.json",
        study.HERE / "interactive.py",
        study.HERE / "interactive_tools.py",
        study.ROOT / "src/fli_demo/section_mcp.py",
        study.TRIAL / "longform/layout.py",
        study.TRIAL / "hierarchy/reader.py",
    ]
    # The source compiler above used only the neutral question, original file and retrieval code.
    with patch.object(study.native, "INSTRUCTION", INSTRUCTIONS):
        study.design(
            SimpleNamespace(
                stage=OUT.name, arms=list(reader.ARMS), cap=reader.CAP, seal_file=deps, reuse_baselines=None
            ),
            OUT,
            base,
        )
    study.write_once(OUT / "packets.json", packets)
    study.write_once(
        OUT / "freeze.json",
        {
            "designSHA256": study.filehash(OUT / "design.json"),
            "packetsSHA256": study.filehash(OUT / "packets.json"),
            "optionsSHA256": study.filehash(OUT / "option-bank.json"),
        },
    )
    print(
        "Frozen",
        len(packets),
        "questions; median index seconds",
        median(x["buildSeconds"] for x in timings),
        flush=True,
    )


if __name__ == "__main__":
    prepare()
