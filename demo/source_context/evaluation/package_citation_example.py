"""Package the recorded comparison, original XLSX files and scores for offline inspection."""

import re
from html import unescape
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from score_dated_citations import RECORD, ROOT, STUDY, SUMMARY

EXAMPLE = ROOT / "output/worksheet-citation-example.html"
PERIOD_EXAMPLE = ROOT / "output/worksheet-citation-period-example.html"
PACKAGE = ROOT / "output/worksheet-citation-demo.zip"


def main():
    files = {
        path.resolve(): f"sources/{path.name}"
        for folder in ("corpus", "originals")
        for path in (STUDY / folder).iterdir()
        if path.is_file()
    }
    for path in [
        RECORD,
        SUMMARY,
        *sorted((STUDY / "evaluation").glob("*.json")),
        STUDY.parent / "cell-citation-transfer-protocol.md",
    ]:
        files[path.resolve()] = f"evidence/{path.name}"
    for path in sorted((ROOT / "records").glob("local-context-cell-citation-*spelling*.json")):
        files[path.resolve()] = f"evidence/{path.name}"

    pages = {EXAMPLE: "index.html", PERIOD_EXAMPLE: "period-example.html"}
    targets = {**files, **pages}

    def local_link(m):
        href = unescape(m[1])
        if href.startswith("#"):
            return m[0]
        target = (EXAMPLE.parent / unquote(href)).resolve()
        if target not in targets:
            raise ValueError(f"Missing offline target for {href}")
        return f'<a href="{targets[target]}"'

    contents = {name: source.read_bytes() for source, name in files.items()}
    for path, name in pages.items():
        contents[name] = re.sub(r'<a href="([^"]*)"', local_link, path.read_text()).encode()
    with ZipFile(PACKAGE, "w") as out:
        for name, data in sorted(contents.items()):
            entry = ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            out.writestr(entry, data)
    with ZipFile(PACKAGE) as check:
        assert not check.testzip() and set(check.namelist()) == set(contents)
        assert all(check.read(name) == data for name, data in contents.items())
    print(f"{PACKAGE.name}: {len(contents)} entries, {PACKAGE.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
