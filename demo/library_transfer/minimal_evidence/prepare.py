"""Build exact source intervals selected within the original frozen mixed-library witnesses."""

import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixture"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def prepare():
    data = json.loads((FIXTURE / "gold.json").read_text())
    rules = {}
    for raw in (HERE / "selections.txt").read_text().splitlines():
        if not raw or raw.startswith("#"):
            continue
        key, body = raw.split(" | ", 1)
        id, doc, n = key.split()
        rules[id, doc, int(n)] = body.split(" ‡ ")
    used = set()
    rows = []
    for q in data:
        item = copy.deepcopy(q)
        for fact, orig in zip(item["facts"], q["facts"], strict=True):
            variants = []
            for v in [orig["evidence"], *orig.get("alternatives", [])]:
                ranges = []
                for e in v:
                    doc, n = e["document"], e["start_line"]
                    assert n == e["end_line"]
                    line = (FIXTURE / "corpus" / doc).read_text().splitlines()[n - 1]
                    assert e["quote"] == line
                    match = [
                        (k, s)
                        for k, s in rules.items()
                        if k[0] == q["id"] and k[2] == n and (k[1] == "*" or doc.startswith(k[1]))
                    ]
                    if match:
                        assert len(match) == 1
                        key, parts = match[0]
                        used.add(key)
                    else:
                        if len(line) > 180:
                            raise ValueError(("unannotated long line", q["id"], doc, n))
                        parts = [line.strip()]
                    for mark in parts:
                        left, sep, right = mark.partition("†")
                        try:
                            start = line.index(left)
                            if not sep:
                                end = start + len(left)
                            else:
                                end = line.index(right, start + len(left)) + len(right)
                        except ValueError as err:
                            raise ValueError((q["id"], doc, n, mark, line)) from err
                        ranges.append(
                            dict(
                                document=doc,
                                start_line=n,
                                end_line=n,
                                start_char=start,
                                end_char=end,
                                quote=line[start:end],
                            )
                        )
                variants.append(ranges)
            fact["evidence"] = variants[0]
            fact["alternatives"] = variants[1:]
        rows.append(item)
    assert used == set(rules)
    return rows


if __name__ == "__main__":
    rows = prepare()
    encoded = (json.dumps(rows, indent=2, ensure_ascii=False) + "\n").encode()
    out = HERE / "proposal.json"
    out.write_bytes(encoded)
    print(sha(encoded))
