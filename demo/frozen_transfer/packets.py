"""Replay a hashed source release and construct blinded, text-budget-matched evidence packets."""

import argparse
import hashlib
import json
import statistics
import sys
import tarfile
import tempfile
import time
from functools import lru_cache
from pathlib import Path

import tiktoken

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "demo/frozen_transfer"
RECORDS = ROOT / "records/frozen-transfer-20261206"
ENC = tiktoken.get_encoding("cl100k_base")
ARMS = ("passages", "nearby", "structure")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def load_reader(temp):
    expected = json.loads((RECORDS / "reader-freeze.json").read_text())["files"]
    with tarfile.open(RECORDS / "frozen-reader.tar.gz", "r:gz") as archive:
        if sorted(archive.getnames()) != sorted(expected):
            raise ValueError("Archive inventory differs from manifest")
        for item in archive:
            if (
                not item.isfile()
                or item.name not in expected
                or ".." in Path(item.name).parts
                or Path(item.name).is_absolute()
            ):
                raise ValueError("Invalid source archive entry")
            data = archive.extractfile(item).read()
            if digest(data) != expected[item.name]:
                raise ValueError(f"Source hash mismatch for {item.name}")
            out = temp / item.name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    sys.path.insert(0, str(temp / "src"))


@lru_cache(maxsize=8192)
def token_count(text):
    return len(ENC.encode(text, disallowed_special=()))


def source_tokens(rows):
    return sum(token_count(line) for r in rows for line in r["text"].splitlines())


def compact(row):
    return {key: row[key] for key in ("document", "start_line", "end_line", "text", "heading_path")}


def nearby(base, owners, budget):
    if not budget:
        return []
    seen = {(r["document"], n) for r in base for n in range(r["start_line"], r["end_line"] + 1)}
    bounds = [len(owners[r["document"], r["start_line"]].document.lines) for r in base]
    selected = []
    for distance in range(1, max(bounds, default=0) + 1):
        for r in base:
            for n, preceding in ((r["start_line"] - distance, True), (r["end_line"] + distance, False)):
                key = (r["document"], n)
                if key in seen or key not in owners:
                    continue
                seen.add(key)
                owner = owners[key]
                line = owner.document.lines[n - 1].rstrip("\r\n")
                if not line.strip():
                    continue
                size = token_count(line)
                part = line
                if size > budget:
                    tokens = ENC.encode(line, disallowed_special=())
                    # Use the end nearest the hit. A multi-byte character may span several tokens.
                    for count in range(budget, 0, -1):
                        ids = tokens[-count:] if preceding else tokens[:count]
                        part = ENC.decode_bytes(ids).decode("utf-8", "ignore")
                        size = token_count(part)
                        if 0 < size <= budget and part.strip():
                            break
                    else:
                        continue
                row = compact(owner.evidence(n, n))
                row["text"] = part
                if part != line:
                    assert line.endswith(part) if preceding else line.startswith(part)
                    row["partial"] = True
                # Group physically contiguous full lines to avoid penalizing nearby with redundant citations.
                selected.append(row)
                budget -= size
                if budget == 0:
                    return group_nearby(selected)
    return group_nearby(selected)


def group_nearby(rows):
    groups = []
    for r in sorted(rows, key=lambda item: (item["document"], item["start_line"])):
        if (
            groups
            and not r.get("partial")
            and not groups[-1].get("partial")
            and groups[-1]["document"] == r["document"]
            and groups[-1]["heading_path"] == r["heading_path"]
            and groups[-1]["end_line"] + 1 == r["start_line"]
        ):
            groups[-1]["end_line"] = r["end_line"]
            groups[-1]["text"] += "\n" + r["text"]
        else:
            groups.append(r.copy())
    return groups


def render(rows, metadata):
    chunks = []
    for row in rows:
        loc = f"{row['document']}:L{row['start_line']}-L{row['end_line']}"
        path = " / ".join(row["heading_path"])
        partial = " (partial line)" if row.get("partial") else ""
        chunks.append(f"[{loc}] {path}{partial}\n" + row["text"].rstrip("\r\n"))
    if metadata:
        chunks.append(json.dumps(metadata, ensure_ascii=False, sort_keys=True))
    return "\n\n".join(chunks)


def public_search(server, question):
    return server.call("search_passages", {"query": question})


def panel(name, temp, n_times):
    from fli_demo.file_library_import import build, verify
    from fli_demo.indexed_library_mcp import IndexedServer
    from fli_demo.tabular_library_mcp import TabularServer

    folder = FIXTURE / name
    lib = temp / name
    manifest = build(folder / "originals", lib)
    assert manifest == verify(folder / "originals", lib)
    corpus = lib / "corpus"
    baseline = IndexedServer(corpus, "passages")
    structured = TabularServer(corpus, "tabular")
    try:
        out, times = [], []
        for idx, q in enumerate(json.loads((folder / "gold.json").read_text())):
            question = q["question"]
            base = [compact(r) for r in public_search(baseline, question)["sources"]]
            raw = public_search(structured, question)
            full = [compact(r) for r in raw["sources"]]
            assert base == full[: len(base)]
            extra = full[len(base) :]
            allowance = source_tokens(extra)
            notes = {k: v for k, v in raw.items() if k not in {"kind", "sources"}}
            near = nearby(base, baseline.owners, allowance)
            assert source_tokens(near) == allowance, (q["id"], allowance, source_tokens(near))
            for arm, added, metadata in (("passages", [], {}), ("nearby", near, {}), ("structure", extra, notes)):
                rows = base + added
                packet = render(rows, metadata)
                out.append(
                    dict(
                        id=q["id"],
                        library=name,
                        question=question,
                        arm=arm,
                        packet=packet,
                        packetTokens=token_count(packet),
                        addedSourceTokens=source_tokens(added),
                        baseCount=len(base),
                        sources=rows,
                        additionalMetadata=metadata,
                    )
                )
            for rep in range(n_times):
                for j in range(len(ARMS)):
                    arm = ARMS[(idx + rep + j) % 3]
                    tick = time.perf_counter_ns()
                    if arm == "nearby":
                        s = public_search(baseline, question)["sources"]
                        nearby(s, baseline.owners, allowance)
                    else:
                        public_search(structured if arm == "structure" else baseline, question)
                    times.append(dict(id=q["id"], arm=arm, repeat=rep, ms=(time.perf_counter_ns() - tick) / 1e6))
        return (
            out,
            times,
            dict(
                originals=manifest["originals"],
                snapshots=manifest["snapshots"],
                words=sum(len(p.read_text().split()) for p in corpus.glob("*.md")),
                goldSHA256=digest((folder / "gold.json").read_bytes()),
            ),
        )
    finally:
        for server in (baseline, structured):
            server.library.db.close()
            if server.grid:
                server.grid.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=15)
    parser.add_argument(
        "--verify", action="store_true", help="Rebuild and check saved packets without replacing measurements"
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Choose a positive timing repeat count")
    if (RECORDS / "answer-plan.json").exists() and not args.verify:
        parser.error("This timed run is sealed. Use --verify to replay the evidence packets")
    with tempfile.TemporaryDirectory() as path:
        temp = Path(path)
        load_reader(temp)
        packets, times, inventory = [], [], {}
        for name in ("tables", "prose"):
            p, t, inventory[name] = panel(name, temp, args.repeats)
            packets.extend(p)
            times.extend(t)
        if args.verify:
            assert inventory == json.loads((RECORDS / "inventory.json").read_text())
            assert packets == json.loads((RECORDS / "packets.json").read_text())
            print(f"Reproduced {len(packets)} packets from the frozen reader and originals")
            return
        write(RECORDS / "inventory.json", inventory)
        write(RECORDS / "search-timings.json", times)
        write(RECORDS / "packets.json", packets)
        for arm in ARMS:
            print(
                arm,
                len([p for p in packets if p["arm"] == arm]),
                statistics.median(r["ms"] for r in times if r["arm"] == arm),
                "ms",
            )


if __name__ == "__main__":
    main()
