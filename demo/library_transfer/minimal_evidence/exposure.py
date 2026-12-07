"""Score exact, original character witnesses only after source-only adjudication and freeze."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def packet_ranges(packet, documents):
    ranges = defaultdict(list)
    for source in packet["sources"]:
        doc = source["document"]
        lines, checksum = documents[doc]
        if source.get("source_sha256", checksum) != checksum:
            raise ValueError("Source checksum mismatch: " + doc)
        text = source["text"]
        if text not in packet["text"]:
            raise ValueError("The source receipt is absent from the returned text.")
        lower, upper = source["start_line"], source["end_line"]
        pieces = text.splitlines()
        if len(pieces) != upper - lower + 1:
            raise ValueError("Source range length mismatch.")
        for idx, n in enumerate(range(lower, upper + 1)):
            line = lines[n - 1]
            piece = pieces[idx]
            if lower == upper and "start_char" in source:
                start = source["start_char"]
                end = source["end_char"]
            else:
                if line.count(piece) != 1:
                    raise ValueError("Receipt without an unambiguous character location.")
                start = line.index(piece)
                end = start + len(piece)
            if not 0 <= start <= end <= len(line) or line[start:end] != piece:
                raise ValueError("Source text mismatch.")
            ranges[doc, n].append((start, end))
    merged = {}
    for (doc, n), spanlist in ranges.items():
        line = documents[doc][0][n - 1]
        result = []
        for a, b in sorted(spanlist):
            if result and (a <= result[-1][1] or not line[result[-1][1] : a].strip()):
                left, right = result[-1]
                result[-1] = (left, max(b, right))
            else:
                result.append((a, b))
        merged[doc, n] = result
    return merged


def covers(span, ranges):
    if span["start_line"] != span["end_line"]:
        raise ValueError("Witness must be anchored to one original line.")
    return any(
        a <= span["start_char"] and b >= span["end_char"]
        for a, b in ranges.get((span["document"], span["start_line"]), ())
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("key", "packets", "corpus", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    a = parser.parse_args()
    key = read(a.key)
    lock = read(a.key.with_name("lock.json"))
    if hashlib.sha256(a.key.read_bytes()).hexdigest() not in {lock["keySHA256"], lock["compositeKeySHA256"]}:
        raise ValueError("Key differs from frozen source-only audit.")
    docs = {
        p.relative_to(a.corpus).as_posix(): (p.read_text().splitlines(), hashlib.sha256(p.read_bytes()).hexdigest())
        for p in a.corpus.rglob("*.md")
    }
    qmap = {q["id"]: q for q in key}
    data = []
    for row in read(a.packets):
        q = qmap[row["id"]]
        for arm, p in row.get("arms", row).items():
            if not isinstance(p, dict) or "sources" not in p:
                continue
            intervals = packet_ranges(p, docs)
            facts = []
            for fact in q["facts"]:
                if fact["status"] != "available":
                    facts.append(None)
                    continue
                variants = [fact["evidence"], *fact["alternatives"]]
                assert all(variants)
                facts.append(any(all(covers(s, intervals) for s in v) for v in variants))
            data.append(
                dict(id=q["id"], genre=q["genre"], arm=arm, facts=facts, complete=None if None in facts else all(facts))
            )
    a.output.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
