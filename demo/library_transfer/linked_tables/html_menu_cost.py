"""Charge complete option disclosure plus a common source read on the sealed transport panel."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from statistics import mean

from .html_mixed_replay import MixedClient, source_manifest
from .html_transport_panel import comparable, setup, sha


def total(receipts):
    return dict(
        sdk=sum(r["sdkText"] for r in receipts), wire=sum(r["responseWire"] + r["requestWire"] for r in receipts)
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, required=True)
    p.add_argument("--frozen", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    a = p.parse_args()
    old = json.loads((a.frozen / "replay.json").read_text())
    lock = json.loads((a.frozen / "freeze.json").read_text())
    qpath = a.panel / "neutral.json"
    corpus = a.panel / "corpus"
    assert sha(qpath.read_text()) == lock["questions"] and source_manifest(corpus) == lock["inputs"]
    reference = {r["id"]: r for r in old["rows"]}
    plan = dict(
        panel=old["freeze"],
        program=sha(Path(__file__).read_text()),
        selection="Enumerate every compact option page, then open one otherwise identical non-paged reading choice. "
        "Select among detailed offers by the lowest hash of question ID, original path, kind, anchor and full handle. "
        "Measure per-question tool text and actual requests plus replies; charge first-use separately.",
    )
    plan_file = a.frozen / "complete-menu-plan.json"
    if plan_file.exists():
        assert json.loads(plan_file.read_text()) == plan
    else:
        with plan_file.open("x") as f:
            json.dump(plan, f, indent=2)
    result = dict(plan=sha(plan_file.read_text()), rows=[])
    with ExitStack() as stack:
        full = stack.enter_context(MixedClient(corpus, a.cache, full_tools=True))
        small = stack.enter_context(MixedClient(corpus, a.cache, full_tools=False))
        result["firstUse"] = dict(detailed=setup(full), compact=setup(small))
        for q in json.loads(qpath.read_text()):
            args = dict(query=q["question"], max_tokens=lock["budget"])
            if q["scope"] == "active-file":
                args["document"] = q["document"]
            i, j = len(full.receipts), len(small.receipts)
            view = full.call("search_library", **args)
            opts = small.call("search_library", **args)["openings"]
            text = small.last_display.split("\n\nOpen\n", 1)[0]
            assert text == view["evidence"] and sha(text) == reference[q["id"]]["evidenceSHA"]
            displayed = []
            pages = 0
            while opts:
                x = opts.pop(0)
                if x["kind"] == "more":
                    opts.extend(small.call("open_result", ref=x["ref"])["openings"])
                    pages += 1
                else:
                    displayed.append(x)
            assert pages == reference[q["id"]]["extraMenuPages"]
            offers = []
            for h in view["hits"]:
                for o in h["offers"]:
                    f = h["original"]["file"]
                    which = (f, o["kind"], "L" + str(o["anchorLine"]))
                    pick = sha("/".join([q["id"], *which, o["handle"]]))
                    params = dict(
                        document=h["document"],
                        revision=view["revisions"][h["document"]],
                        handle=o["handle"],
                        anchor_line=o["anchorLine"],
                    )
                    offers.append((pick, which, params))
            _, chosen, params = min(offers, key=lambda v: v[0])
            match = next(o for o in displayed if (o["document"], o["kind"], o["location"]) == chosen)
            menu = {"detailed": total(full.receipts[i:]), "compact": total(small.receipts[j:])}
            op = full.call("open_evidence", **params)
            actual = small.call("open_result", ref=match["ref"])
            opened = op.pop("evidence")
            assert actual == op and small.last_display.rsplit("\nOriginal: ", 1)[0] == opened
            result["rows"].append(
                dict(
                    id=q["id"],
                    genre=q["genre"],
                    pages=pages,
                    destination=chosen,
                    originalReceipt=comparable(op, opened),
                    allMenus=menu,
                    allMenusAndSameOpen=dict(detailed=total(full.receipts[i:]), compact=total(small.receipts[j:])),
                )
            )
    result["summary"] = {
        stage: {
            arm: {k: round(mean(r[stage][arm][k] for r in result["rows"]), 2) for k in ("sdk", "wire")}
            for arm in ("detailed", "compact")
        }
        for stage in ("allMenus", "allMenusAndSameOpen")
    }
    with (a.frozen / "complete-menu-replay.json").open("x") as f:
        json.dump(result, f, indent=2)
    print(result["summary"], flush=True)


if __name__ == "__main__":
    main()
