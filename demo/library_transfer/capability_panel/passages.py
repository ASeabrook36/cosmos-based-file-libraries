"""Pack the identical ordinary passage ranks using the fixed-window and neighboring-window controls."""

from collections import defaultdict
from types import SimpleNamespace

from demo.library_transfer.hierarchy.reader import Library
from demo.library_transfer.reader.engine import tokens

from .service import TOTAL


def views(windows, ranking, scores, sources, original):
    harness = SimpleNamespace(units={"fixed500": windows}, docs=sources)
    priority = defaultdict(list)
    for i in ranking:
        priority[windows[i].doc].append(windows[i])
    results = {}
    for arm, key in (("flat", "fixed500"), ("nearby", "near500")):
        budget = TOTAL
        while True:
            r = Library.packet(
                harness, key, budget, {"fixed500": ranking}, {"fixed500": scores}, priority, {"fixed500": 0}
            )
            excerpts = []
            for doc, lo, hi in r["ranges"]:
                text = sources[doc].text[lo:hi]
                a = lo + len(text) - len(text.lstrip())
                b = hi - len(text) + len(text.rstrip())
                if b > a:
                    excerpts.append(original.view(doc, a, b))
            txt = "\n\n".join(x["text"] for x in excerpts)
            count = tokens(txt)
            if count <= TOTAL:
                break
            budget -= count - TOTAL
        results[arm] = {"text": txt, "tokens": count, "sources": [s for v in excerpts for s in v["sources"]]}
    return results
