"""Build source units and local search descriptions independently of any future question."""

import argparse
import json
from pathlib import Path

from demo.library_transfer.reader import DenseEncoder, Engine


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cache", type=Path)
    a = p.parse_args()
    with DenseEncoder(a.cache) as enc:
        e = Engine(a.corpus, enc)
        try:
            items = []
            for arm, units in [("raw", e.flat), ("structure", e.units)]:
                for i, u in enumerate(units):
                    if arm == "structure":
                        deps = [e.atoms[e.dependencies[k]].text for k in u.keys if k in e.dependencies]
                        heading = " ".join(dict.fromkeys([e.titles[u.doc], *u.path[-2:], *deps]))
                    else:
                        heading = e.titles[u.doc]
                    items.append(
                        {
                            "id": f"{arm}/{i}",
                            "document": u.doc,
                            "revision": e.digests[u.doc],
                            "keys": list(u.keys),
                            "indexText": heading + "\n" + u.text,
                        }
                    )
            a.out.write_text(json.dumps(items, ensure_ascii=False) + "\n")
        finally:
            e.close()


if __name__ == "__main__":
    main()
