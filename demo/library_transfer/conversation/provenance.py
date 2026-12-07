"""Check every released passage behind the conversation search against its original body."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

from demo.library_transfer.conversation.packets import Collection, key, upstream


def main():
    c = argparse.ArgumentParser(description=__doc__)
    for name in ("records", "database", "rag", "out"):
        c.add_argument("--" + name, type=Path, required=True)
    a = c.parse_args()
    pub = upstream(a.rag)
    db = sqlite3.connect(f"file:{a.database}?mode=ro", uri=True)
    summary = {}
    for letter in ("A", "B"):
        f = a.records / ("mt-" + letter.lower() + "-fixture")
        source = a.records / "conversations" / letter
        counts = Counter()
        projections = 0
        corrected = 0
        for q in json.loads((source / "queries.json").read_bytes()):
            dom = q["domain"]
            coll = Collection(db, dom)
            for add, excerpt in pub[key(dom, [*q["history"], {"speaker": "user", "text": q["question"]}])]:
                name, lo, hi = coll.original_span(add, excerpt)
                _, oldlo, oldhi = add.rsplit("-", 2)
                corrected += (lo, hi) != (int(oldlo), int(oldhi))
                counts[dom] += 1
        for filename, m in json.loads((f / "source-map.json").read_bytes()).items():
            title, body = db.execute(
                "SELECT title,body FROM docs WHERE domain=? AND id=?", (m["domain"], m["record"])
            ).fetchone()
            part = body[m["start"] : m["end"]]
            assert hashlib.sha256(part.encode()).hexdigest() == m["originalSliceSHA256"]
            head = ("# " + title.replace("\n", " ") + "\n\n") if title else ""
            assert (f / "corpus" / filename).read_bytes() == (head + part).encode()
            projections += 1
        summary[letter] = {
            "exactUniqueOriginalPassages": counts,
            "publicationOffsetsChanged": corrected,
            "verifiedProjectedBlocks": projections,
        }
    db.close()
    a.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main()
