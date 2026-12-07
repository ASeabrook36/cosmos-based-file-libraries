"""Measure the repository HTML extraction/heading-aware chunker on the exact selected TechQA source revisions."""

import asyncio
import gzip
import json
import re
from pathlib import Path
from statistics import median

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_source as trial
from fli.chunking import Chunker, TiktokenTokenizer
from fli.extraction import extract


def space(s):
    return " ".join(s.casefold().split())


def render_words(s):
    # IBM's detagger emits references in square brackets and adds bullet/list decorations. This secondary
    # normalization removes publisher-inserted links and bullets but leaves source words, values and order intact.
    s = re.sub(r"\[(?:https?://|www\.)[^\]\s]+\]", " ", s, flags=re.I)
    s = re.sub(r"(?m)^\s*[*•]\s+", "", s)
    return " ".join(re.findall(r"\w+", s.casefold()))


async def run():
    lock = study.read(trial.OUT / "selection-lock.json")
    assert all(study.filehash(trial.OUT / n) == v for n, v in lock["files"].items())
    chunker = Chunker(TiktokenTokenizer())
    cases = []
    files = []
    for panel in "AB":
        here = trial.OUT / panel
        docs = json.loads(gzip.decompress((here / "original-technotes.json.gz").read_bytes()))
        qs = {r["document"]: r for r in study.read(here / "proof.json")}
        fields = study.read(here / "files.json")
        for name, meta in fields.items():
            raw = docs[meta["upstreamId"]]
            body_bytes = raw["content"].encode()
            assert study.qc.digest(body_bytes) == meta["htmlSHA256"]
            parsed = await extract(
                body_bytes, filename=meta["upstreamId"] + ".html", content_type="text/html", ocr=None
            )
            assert parsed.outcome == "ok" and not parsed.ocr_applied
            pieces = chunker.chunk(parsed.sections)
            assert pieces
            strings = [((s.heading + "\n") if s.heading else "") + s.text for s in parsed.sections]
            original = "\n\n".join(strings)
            file_row = dict(
                panel=panel,
                document=name,
                role=meta["role"],
                htmlSHA256=meta["htmlSHA256"],
                sections=len(strings),
                sectionsWithHeadings=sum(bool(s.heading) for s in parsed.sections),
                chunks=len(pieces),
                chunksWithHeadings=sum(bool(p.heading) for p in pieces),
                extractedWordCount=len(original.split()),
                chunkTokens=sum(p.token_count for p in pieces),
            )
            files.append(file_row)
            if name not in qs:
                continue
            q = qs[name]
            answer = q["gold"]["ANSWER"]
            norm = space(answer)
            secondary = render_words(answer)
            exact = norm in space(original)
            soft = bool(secondary) and f" {secondary} " in f" {render_words(original)} "
            cases.append(
                dict(
                    panel=panel,
                    id=q["id"],
                    document=name,
                    officialAnswerSHA256=study.qc.digest(answer.encode()),
                    fullOriginalContainsExactAnswer=exact,
                    exactWithinOneExistingSection=any(norm in space(s) for s in strings),
                    exactWithinOneExistingChunk=any(norm in space(p.text) for p in pieces),
                    afterLinkBulletAndPunctuationNormalization=soft,
                    normalizedWithinOneChunk=any(f" {secondary} " in f" {render_words(p.text)} " for p in pieces),
                    answerContainsInsertedURL=bool(re.search(r"\[https?://", answer, re.I)),
                )
            )
    flags = [k for k, v in cases[0].items() if isinstance(v, bool)]
    summary = []
    for group in ("A", "B", "all"):
        events = [r for r in cases if group == "all" or r["panel"] == group]
        members = [r for r in files if group == "all" or r["panel"] == group]
        summary.append(
            dict(
                cohort=group,
                files=len(members),
                questions=len(events),
                totalSections=sum(r["sections"] for r in members),
                sectionsWithHeadings=sum(r["sectionsWithHeadings"] for r in members),
                actualChunks=sum(r["chunks"] for r in members),
                chunksWithHeadings=sum(r["chunksWithHeadings"] for r in members),
                medianChunksPerFile=median(r["chunks"] for r in members),
                sourceChecks={key: sum(r[key] for r in events) for key in flags},
            )
        )
    import fli.chunking
    import fli.extraction

    study.write_once(
        trial.OUT / "production-html-ingestion.json",
        dict(
            sourceLock=study.filehash(trial.OUT / "selection-lock.json"),
            code={
                str(p.relative_to(study.ROOT)): study.filehash(p)
                for p in [Path(fli.extraction.__file__), Path(fli.chunking.__file__), Path(__file__)]
            },
            tokenizer=chunker.version,
            target=chunker.target,
            overlap=chunker.overlap,
            method="Use exact IBM HTML UTF-8 bytes through fli.extraction.extract with content_type text/html and "
            "the production Chunker default. Test whether the official IBM detagged answer reappears contiguously "
            "under case and whitespace normalization across the entire production extraction and within one real "
            "chunk. Secondary textual diagnostic removes inserted URL decorations, bullets and punctuation. The "
            "diagnostic can lose meaningful punctuation in technical notes. Counts measure ingestion coverage; "
            "they do not measure retrieval rank or answer quality.",
            summary=summary,
            files=files,
            cases=cases,
        ),
    )
    print(summary[-1], flush=True)


if __name__ == "__main__":
    asyncio.run(run())
