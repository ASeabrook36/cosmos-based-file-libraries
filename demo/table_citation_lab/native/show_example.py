"""Replay two actual answers, then open the second answer's saved citation in the original Census workbook."""

import tempfile
from pathlib import Path

from demo.table_citation_lab.native.prepare import HERE, LIB, RECORD, read
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_mcp import NativeTableCitationServer


def main():
    answers = [a for a in read(RECORD / "luna/answers.json") if a["id"] == "m3"]
    print(answers[0]["question"])
    for a in sorted(answers, key=lambda row: row["arm"]):
        print("\n" + ("Current reader" if a["arm"] == "current" else "With a table citation"))
        print(a["answer"])
    binding = next(
        row["binding"]
        for row in read(RECORD / "answer-bindings.json")
        if row["tier"] == "luna" and row["arm"] == "linked" and row["id"] == "m3"
    )
    with tempfile.TemporaryDirectory() as tmp:
        location = Path(tmp) / "published"
        originals = HERE / "originals"
        build(originals, location)
        reader = NativeTableCitationServer(location / "corpus", originals, library_id=LIB)
        try:
            (alias,) = binding["citations"]
            result = reader.call("open_row_citation", {"citation": alias, "binding": binding})["native"]
            print(f"\n[{alias}] opens {result['file']} · sheet {result['sheet']} · row {result['physicalRow']}")
            header = {c["address"]: c["text"].strip().replace("\n", " ") for c in result["headerCells"]}
            for cell, path in zip(result["dataCells"], result["columnHeaderPaths"], strict=True):
                if cell["address"] in {"P52", "R52"}:
                    print(
                        " → ".join(f"{label} {header[label]}" for label in path), f"→ {cell['address']} {cell['text']}"
                    )
        finally:
            reader.close()


if __name__ == "__main__":
    main()
