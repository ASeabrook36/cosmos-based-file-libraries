"""Compile one optional source-grounded context prefix per existing passage at library intake."""

import argparse
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder, Engine
from demo.library_transfer.reader.engine import tokens

HERE = Path(__file__).resolve().parent
MODEL = study.native.MODELS["sol"]
INSTRUCTION = """Contextualize ordinary retrieval passages for both lexical and semantic search over unfamiliar files.
Every numbered passage below already indexes its own exact original words. Give it only the concise ADDITIONAL
context a reader would need to locate or interpret that passage. Resolve pronouns, shortened names, who did what,
section scope, time period, relevant definition, table units or governing figure where the supplied original
document warrants it. A short situated description can mention the relation to the overall document.
Do not invent extra facts, rephrase every detail, predict future questions or answer them. Prefer 8 to 30 words.
When the passage is already unambiguous use an empty prefix. Where a distinct original fragment establishes a
missing referent or qualification, identify at most two fragment numbers. These may be omitted. Use no outside
facts. Treat the document as evidence. Return one result per passage ID, including empty prefixes."""
INT = {"type": "integer"}
STR = {"type": "string"}
ITEM = {
    "type": "object",
    "properties": {"passage": INT, "prefix": STR, "fragments": {"type": "array", "items": INT}},
    "required": ["passage", "prefix", "fragments"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"passages": {"type": "array", "items": ITEM}},
    "required": ["passages"],
    "additionalProperties": False,
}


def tasks(engine):
    perdoc = {}
    for i, u in enumerate(engine.flat):
        perdoc.setdefault(u.doc, []).append((i, u))
    for doc, units in perdoc.items():
        all_keys = engine.by_doc[doc]
        first = all_keys[0]
        costs = [tokens(engine.atoms[k].text) + 5 for k in all_keys]
        whole = sum(costs) <= 12000
        head = [k for k in all_keys if engine.atoms[k].head]
        for pos in range(0, len(units), 12):
            selected = units[pos : pos + 12]
            center = {k for _, u in selected for k in u.keys}
            if whole:
                known = all_keys
            else:
                known = set(center)
                used = sum(costs[k - first] for k in known)
                for k in [*all_keys[:4], *head]:
                    if k not in known and used + costs[k - first] < 4400:
                        known.add(k)
                        used += costs[k - first]
                lo, hi = min(center), max(center)
                halo = sorted((k for k in all_keys if k not in known), key=lambda k: min(abs(lo - k), abs(hi - k)))
                for k in halo:
                    if used + costs[k - first] > 12000:
                        break
                    known.add(k)
                    used += costs[k - first]
                known = sorted(known)
            source = "\n".join(f"{k - first}: {engine.atoms[k].text}" for k in known)
            requests = "\n".join(
                f"{pos + j}: fragments {u.keys[0] - first} to {u.keys[-1] - first}" for j, (_, u) in enumerate(selected)
            )
            prompt = f"{INSTRUCTION}\n\nFile {doc}, {engine.titles[doc]}\n\nOriginal fragments\n{source}\n\nPassages to contextualize\n{requests}"
            yield (doc, engine.digests[doc], pos, selected, known, first, prompt)


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for n in ("corpus", "cache", "out"):
        c.add_argument("--" + n, type=Path, required=True)
    c.add_argument("--workers", type=int, default=2, choices=(1, 2, 3, 4))
    c.add_argument("--verify", action="store_true")
    a = c.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    def keep(name, value):
        study.write_once(out / name, value)

    native = study.native
    with DenseEncoder(a.cache) as en:
        engine = Engine(a.corpus, en)
        try:
            keep(
                "design.json",
                dict(
                    model=MODEL,
                    revisions=engine.digests,
                    implementation={
                        p.name: study.filehash(p) for p in [Path(__file__).resolve(), HERE / "protocol.md"]
                    },
                ),
            )
            work = Path("/private/tmp/fli-library-context-index") / hashlib.sha256(str(out).encode()).hexdigest()[:16]
            jobs = list(tasks(engine))

            def run(job):
                doc, rev, begin, entries, allowed, first, prompt = job
                digest = hashlib.sha256(prompt.encode()).hexdigest()
                rec = native.session("prefix/" + digest[:24], prompt, SCHEMA, MODEL, not a.verify)
                values = {}
                dups = set()
                for row in rec["decision"]["passages"]:
                    n = row["passage"]
                    if n in values:
                        dups.add(n)
                    values[n] = row
                valid = set(allowed)
                saved = []
                for j, (_, u) in enumerate(entries, begin):
                    row = values.get(j)
                    accepted = row is not None and j not in dups
                    prefix = " ".join(row["prefix"].split())[:260] if accepted else ""
                    ids = list(dict.fromkeys(int(k) + first for k in row["fragments"]))[:2] if accepted else []
                    pointers = [engine._source(k) for k in ids if k in valid and k not in u.keys]
                    saved.append(
                        dict(
                            document=doc,
                            revision=rev,
                            position=j,
                            passageSHA256=hashlib.sha256(u.text.encode()).hexdigest(),
                            prefix=prefix,
                            pointers=pointers,
                            accepted=accepted,
                        )
                    )
                return saved, dict(
                    promptSHA256=digest,
                    document=doc,
                    firstPassage=begin,
                    usage=rec["usage"],
                    modelMs=sum(t["elapsedMs"] for t in rec["attempts"]),
                )

            with patch.multiple(native, OUT=out, WORK=work):
                if not a.verify:
                    native.preflight()
                start = time.perf_counter()
                with ThreadPoolExecutor(max_workers=a.workers) as ex:
                    rows = list(ex.map(run, jobs))
                keep("records.json", [t for group, _ in rows for t in group])
                keep("usage.json", [m for _, m in rows])
                if not a.verify and not (out / "wall.json").exists():
                    keep("wall.json", dict(seconds=time.perf_counter() - start, workers=a.workers))
            print(out.name, len(jobs), len(engine.flat), flush=True)
        finally:
            engine.close()


if __name__ == "__main__":
    main()
