"""Search a local file folder or serve its verified dated worksheet citations over MCP."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from zipfile import BadZipFile

from ask import library_at

from fli_demo.cell_citation_lookup import FolderCellCitationServer
from fli_demo.section_mcp import serve


def original_folder(source, imported, explicit):
    if source != imported and source != imported / "corpus":
        if explicit is not None and explicit != source:
            raise ValueError("When searching original files, the input folder supplies the native workbooks")
        return source
    if explicit is not None:
        return explicit
    sibling = imported / "originals"
    return sibling if sibling.is_dir() else None


def display(packet):
    for src in packet["sources"]:
        for cell in src.get("valuesUnderRequestedDates", []):
            path = " / ".join(cell["printedHeaders"])
            ref = cell.get("citation", src["citation"])
            print(f"{src['document']} · {cell['rowLabel']} · {cell['cell']} = {cell['value']} · {path}  {ref}")
    print("\nOriginal source passages")
    for src in packet["sources"]:
        print(f"\n[{src['citation']}]\n{src['text'].rstrip()}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Folder of supported original files, library root, or published corpus/")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("question", nargs="?", help="Show candidate cells, date headers and original passages")
    mode.add_argument("--serve", action="store_true", help="Run the two-tool MCP server over standard input/output")
    mode.add_argument("--client-config", action="store_true", help="Print an MCP client configuration")
    cli.add_argument("--originals", type=Path, help="Native files for an already imported library")
    cli.add_argument("--json", action="store_true", help="Print the complete search response")
    cli.add_argument("--resolve", metavar="CITATION", help="Look up a citation issued by this question")
    a = cli.parse_args()
    if (a.json or a.resolve) and a.question is None:
        cli.error("--json and --resolve apply to a search question")
    folder = a.folder.resolve()
    explicit = a.originals.resolve() if a.originals is not None else None
    for directory in (folder, explicit):
        if directory is not None and not directory.is_dir():
            cli.error(f"Choose an existing directory: {directory}")
    if a.client_config:
        args = [str(Path(__file__).resolve()), str(folder), "--serve"]
        if explicit is not None:
            args.extend(["--originals", str(explicit)])
        print(json.dumps({"mcpServers": {"workbook-citations": {"command": sys.executable, "args": args}}}, indent=2))
        return
    try:
        with library_at(folder) as (lib, _records):
            originals = original_folder(folder, lib, explicit)
            server = FolderCellCitationServer(lib / "corpus", originals=originals)
            try:
                if a.serve:
                    serve(server)
                else:
                    result = server.call("search_passages", {"query": a.question})
                    if a.resolve:
                        result = server.call("resolve_cell_citation", {"citation": a.resolve})
                    if a.json or a.resolve:
                        print(json.dumps(result, ensure_ascii=False, indent=2))
                    else:
                        display(result)
            finally:
                server.library.db.close()
    except (ValueError, OSError, KeyError, BadZipFile, sqlite3.Error) as exc:
        cli.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
