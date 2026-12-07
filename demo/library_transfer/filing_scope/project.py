"""Project the released PDFs with fully verified publisher completions for two truncated cross-reference tables."""

import gzip
import json
import re
import subprocess
import zipfile

from demo.library_transfer.eval import study

from . import prepare as p

REPAIR = {
    "INTEL_2023_8K_dated-2023-02-10": (
        "financebench-intel-publisher.pdf",
        "dd8623d6bf0b5752376676e0a1fb7f4ef25cd423bdc34c42c98c7fed0bace49b",
    ),
    "INTEL_2023_8K_dated-2023-08-16": (
        "financebench-intel-august.pdf",
        "07abe809b3fd7c2d0175f7796e7bae344876a0d08da85276f8983469fbaf0aa4",
    ),
}


def run():
    documents = {d["id"]: d for d in p.catalog()}
    urls = {d["doc_name"]: d["doc_link"] for d in p.read_lines(p.CAT)}
    repair = []
    (p.TEMP / "pages").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p.ARCHIVE) as z:
        for name, (filename, checksum) in REPAIR.items():
            d = documents[name]
            released = z.read("financebench-" + p.REV + "/" + d["path"])
            source = p.CACHE / filename
            original = source.read_bytes()
            assert p.sha(original) == checksum and original.startswith(released) and p.blob(released) == d["gitBlob"]
            # Both complete final copies add only the omitted tail of the PDF cross-reference/footer.
            missing = original[len(released) :]
            assert b"endobj" not in missing and b"stream" not in missing and b"%%EOF" in missing
            proc = subprocess.run(
                [p.tool("pdftotext"), "-layout", "-enc", "UTF-8", str(source), "-"], capture_output=True, check=True
            )
            pages = proc.stdout.decode().split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            info = subprocess.run([p.tool("pdfinfo"), str(source)], capture_output=True, text=True, check=True).stdout
            assert len(pages) == int(re.search(r"^Pages:\s+(\d+)", info, re.M)[1])
            dest = p.TEMP / "pages" / (d["gitBlob"] + ".json.gz")
            raw = gzip.compress(
                json.dumps(dict(blob=d["gitBlob"], pages=pages), ensure_ascii=False, separators=(",", ":")).encode(),
                compresslevel=3,
                mtime=0,
            )
            if dest.exists():
                assert dest.read_bytes() == raw
            else:
                dest.write_bytes(raw)
            repair.append(
                dict(
                    name=name,
                    publisher=urls[name],
                    archiveBlob=d["gitBlob"],
                    originalSHA256=checksum,
                    archiveBytes=len(released),
                    publisherBytes=len(original),
                    appendedFooterBytes=len(missing),
                    pages=len(pages),
                    projection=study.filehash(dest),
                )
            )
    study.write_once(p.OUT / "archive-repairs.json", dict(revision=p.REV, repaired=repair))
    p.run(False)


if __name__ == "__main__":
    run()
