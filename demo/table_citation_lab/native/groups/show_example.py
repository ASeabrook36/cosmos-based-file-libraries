"""Reopen the complete set of ten original measurements cited by an actual Sol answer."""

import tempfile
from pathlib import Path

from demo.table_citation_lab.native.groups.prepare import HERE, LIB, RECORD
from demo.table_citation_lab.native.prepare import read
from fli_demo.compact_table_citations_mcp import render_binding
from fli_demo.file_library_import import build
from fli_demo.native_table_citations_groups import NativeComparisonServer


def main():
    qid = "c08"
    answers = [a for a in read(RECORD / "sol/answers.json") if a["id"] == qid]
    p = next(p for p in read(RECORD / "packets.json") if p["id"] == qid and p["arm"] == "set")
    print(p["question"])
    for row in sorted(answers, key=lambda a: a["arm"]):
        print("\n" + ("Individual citations" if row["arm"] == "individual" else "With a complete-set citation"))
        print(row["answer"])
    answer = next(a["answer"] for a in answers if a["arm"] == "set")
    binding = render_binding(answer, p["targets"])
    alias = next(k for k, v in binding["citations"].items() if v.startswith("office-set1-"))
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "library"
        build(HERE / "originals", index)
        server = NativeComparisonServer(index / "corpus", HERE / "originals", library_id=LIB)
        try:
            opened = server.call("open_row_citation", {"citation": alias, "binding": binding})["native"]
            print(
                f"\n[{alias}] opens {opened['file']}, sheet {opened['sheet']}, "
                f"where {opened['field']} = {opened['equals']}"
            )
            print("Original headers:", ", ".join(c["address"] + " " + c["text"] for c in opened["headerCells"]))
            print(
                "Original weights:",
                ", ".join(
                    row["dataCells"][0]["address"] + "=" + row["dataCells"][0]["text"] for row in opened["members"]
                ),
            )
        finally:
            server.close()


if __name__ == "__main__":
    main()
