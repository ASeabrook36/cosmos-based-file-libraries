"""Inspect a frozen opening or replay a genuine source read from the forty-file public trial."""

import argparse
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.capability_panel import service
from demo.library_transfer.eval import study

from . import bank


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", nargs="?")
    cli.add_argument("--list", action="store_true")
    cli.add_argument("--arm", choices=("static", "verified", "flat", "nearby"), default="verified")
    cli.add_argument("--open", nargs=2, metavar=("HIT", "KIND"), action="append", default=[])
    cli.add_argument(
        "--answers", action="store_true", help="Show both model answers after grade and quota verification."
    )
    args = cli.parse_args()
    interactive = args.arm in ("static", "verified")
    stage = bank.MAIN if interactive else bank.ORDINARY
    _, packets = study.verify_seal(stage)
    if args.list:
        for row in packets.values():
            print(f"{row['id']}   {row['genre']:<10} {row['title']}   {row['question'].strip()}")
        return
    if not args.case:
        cli.error("Supply a case ID or --list")
    selected = [uid for uid in packets if uid == args.case or uid.startswith("mq-" + args.case)]
    if len(selected) != 1:
        cli.error("Expected one case matching the ID")
    uid = selected[0]
    row = packets[uid]
    view = row[args.arm]
    if args.open and not interactive:
        cli.error("The ordinary reader returns its entire answer context in one response")
    print(row["title"], row["question"].strip(), sep="\n")
    print(f"\n{args.arm}, {view['tokens']} source tokens\n{view['text']}")
    if interactive:
        print("\n" + view["menu"])
        with tempfile.TemporaryDirectory() as td:
            qdir = Path(td) / f"{uid}-{args.arm}"
            qdir.mkdir()
            proxy = service.Proxy(
                SimpleNamespace(arm=args.arm, socket=bank.MAIN / "bank.json", ledger=qdir / "read.jsonl")
            )
            for hit, kind in args.open:
                try:
                    read = proxy.call("read_source", {"hit": hit, "kind": kind})
                    print(f"\n{hit} {kind}\n{read['text']}")
                except ValueError as e:
                    print(f"\n{hit} {kind}: {e}")
    if args.answers:
        if not all((p / "quota-guard.json").exists() for p in (bank.MAIN, bank.ORDINARY)):
            cli.error("The two blinded native stages are still running")
        reviews = study.read(stage / "reviews.json")
        assert reviews["answersSHA256"] == study.filehash(stage / "answers.json")
        answers = {r["tier"]: r for r in study.read(stage / "answers.json") if r["id"] == uid and r["arm"] == args.arm}
        for z in reviews["rows"]:
            if z["id"] != uid or z["arm"] != args.arm:
                continue
            a = answers[z["tier"]]
            reads = [f["args"] for f in a.get("followups", [])]
            print(f"\n{z['tier']}, correct={z['correct']}, fully supported={z['supported']}, opens={json.dumps(reads)}")
            print(a["answer"])
            print(z["reason"])


if __name__ == "__main__":
    main()
