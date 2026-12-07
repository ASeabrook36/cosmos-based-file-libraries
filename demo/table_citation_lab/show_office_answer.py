"""Build a self-contained example of an ordinary citation opening a real, merged Excel header path."""

import argparse
import html
import json
import tempfile
from pathlib import Path
from string import Template

import trial

from demo.table_citation_lab.native import prepare
from fli_demo.file_library_import import build
from fli_demo.table_answer_client import TableAnswerClient

OUTPUT = trial.ROOT / "docs/assets/office-table-citation.html"


def render():
    answer = next(
        a for a in prepare.read(prepare.RECORD / "luna/answers.json") if a["id"] == "m3" and a["arm"] == "current"
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "index"
        originals = prepare.HERE / "originals"
        build(originals, root)
        with TableAnswerClient(root / "corpus", prepare.LIB, originals=originals) as client:
            client.search(answer["question"])
            saved = client.bind(answer["answer"])
        with TableAnswerClient(root / "corpus", prepare.LIB, originals=originals) as fresh:
            native = fresh.open(saved, 1)[0]["native"]
    (link,) = saved["links"]
    assert native["physicalRow"] == 52 and native["file"] == "NST-EST2023-CHG.xlsx"
    labels = {v["address"]: v["text"] for v in native["headerCells"]}
    cells = {
        v["address"]: (v["text"], path)
        for v, path in zip(native["dataCells"], native["columnHeaderPaths"], strict=True)
    }
    esc = html.escape
    columns = []
    for addr in ("P52", "R52"):
        val, path = cells[addr]
        levels = "".join(f"<li><span>{esc(labels[ref])}</span><code>{esc(ref)}</code></li>" for ref in path)
        columns.append(f"<section><h3><code>{addr}</code><strong>{esc(val)}</strong></h3><ol>{levels}</ol></section>")
    assert [cells[v][0] for v in ("P52", "R52")] == ["29", "21"]
    original = answer["answer"]
    quote = original[: link["start"]].rstrip(" [")
    full = json.dumps(native, indent=2, ensure_ascii=False)
    template = Template(Path(__file__).with_name("office_answer.html.in").read_text())
    return template.substitute(
        QUESTION=esc(answer["question"]),
        ANSWER=esc(quote),
        CITATION=esc(link["reference"]),
        COLUMNS="".join(columns),
        WORKBOOK=esc(native["file"]),
        SHEET=esc(native["sheet"]),
        FULL=esc(full),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    content = render()
    if args.verify:
        assert OUTPUT.read_text() == content
    else:
        OUTPUT.write_text(content)
    print(OUTPUT)
