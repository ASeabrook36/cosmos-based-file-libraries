"""Check hyperlinks explicitly present in official TechQA answer spans against the real HTML extraction."""

import asyncio
import gzip
import json
import re

from lxml import html

from demo.library_transfer.eval import study
from demo.library_transfer.eval import techqa_source as selection
from fli.extraction import extract


async def run():
    rows = []
    for panel in "AB":
        d = selection.OUT / panel
        selected = json.loads(gzip.decompress((d / "original-technotes.json.gz").read_bytes()))
        for q in study.read(d / "proof.json"):
            gold = q["gold"]
            links = re.findall(r"\[(https?://[^\]\s]+)\]", gold["ANSWER"])
            if not links:
                continue
            raw = selected[gold["DOCUMENT"]]
            body = raw["content"].encode()
            page = html.fromstring(body)
            parsed = await extract(body, filename=gold["DOCUMENT"] + ".html", content_type="text/html", ocr=None)
            rendered = "\n".join(((s.heading + "\n") if s.heading else "") + s.text for s in parsed.sections)
            for url in links:
                matches = [a for a in page.xpath("//a[@href]") if a.get("href") == url]
                rows.append(
                    dict(
                        panel=panel,
                        id=q["id"],
                        document=q["document"],
                        htmlSHA256=study.qc.digest(body),
                        queryTitle=gold["QUESTION_TITLE"],
                        url=url,
                        visibleInDefaultExtraction=url in rendered,
                        originalLinkElements=[
                            dict(xpath=page.getroottree().getpath(a), text=" ".join("".join(a.itertext()).split()))
                            for a in matches
                        ],
                    )
                )
    study.write_once(
        selection.OUT / "official-answer-links.json",
        dict(
            sourceLock=study.filehash(selection.OUT / "selection-lock.json"),
            questionsWithAnnotatedLinks=len({r["id"] for r in rows}),
            links=len(rows),
            presentAsLiteralOriginalDOMAttribute=sum(bool(r["originalLinkElements"]) for r in rows),
            presentAsLiteralProductionText=sum(r["visibleInDefaultExtraction"] for r in rows),
            method="Inspect bracketed URLs bound to the official source answer characters. A missing URL means "
            "the link destination is absent from the entire default rendered article. Some questions can "
            "still be answered without naming the destination.",
            rows=rows,
        ),
    )


if __name__ == "__main__":
    asyncio.run(run())
