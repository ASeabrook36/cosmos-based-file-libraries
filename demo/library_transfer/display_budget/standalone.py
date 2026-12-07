"""Evaluate ordinary and conditional readers against the actual model-visible tool allowance."""

import argparse
import gzip
import json
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

from demo.library_transfer.analysis import packet_result
from demo.library_transfer.eval import study
from demo.library_transfer.mcp_display import GUIDE, AgentView, normalize
from demo.library_transfer.raw_controls import RawReader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.service import RetrievalServer
from fli_demo.section_mcp import encoded

SOURCE = [48, 80, 128, 160, 224, 300, 400, 500, 640, 760, 900]
LIMITS = [240, 400, 700]
ARMS = ["flat", "nearby", "raw_multiscale", "source_context"]


def prepare(panel, cache, out):
    path = out / panel
    design, rows = study.verify_seal(study.root_for(panel))
    corpus = study.ROOT / design["fixture"] / "corpus"
    study.write_once(
        path / "design.json",
        {
            "parent": study.filehash(study.root_for(panel) / "freeze.json"),
            "sourceCaps": SOURCE,
            "displayCaps": LIMITS,
            "arms": ARMS,
            "implementation": study.filehash(Path(__file__)),
            "protocol": study.filehash(Path(__file__).with_name("protocol.md")),
            "display": study.filehash(study.TRIAL / "mcp_display.py"),
        },
    )
    with ExitStack() as stack:
        encoder = stack.enter_context(DenseEncoder(cache))
        library = ScopedLibrary(corpus, encoder, {})
        stack.callback(library.close)
        eng = library.global_index
        server = RetrievalServer(library, corpus, "source_context")
        stack.callback(server.close)
        raw = RawReader(eng)
        stack.callback(raw.close)
        for qid, source in rows.items():
            dest = path / (qid + ".json.gz")
            if dest.exists():
                continue
            q = source["question"]
            selected = server.link_gate.applies(q)
            packets = {}
            for cap in SOURCE:
                nearby = eng.packet(q, "nearby", cap)
                for arm in ARMS:
                    if arm == "source_context":
                        if selected:
                            packet = server.link_readers[None].packet(q, "linked", cap)
                        else:
                            packet = nearby
                    elif arm == "raw_multiscale":
                        packet = raw.packet(q, arm, cap)
                    elif arm == "nearby":
                        packet = nearby
                    else:
                        packet = eng.packet(q, arm, cap)
                    payload = server._view(packet)
                    if arm == "source_context":
                        payload["readingStrategy"] = "linked" if selected else "nearby"
                    host = AgentView()
                    view = host.render(payload)
                    assert normalize(host.expand(view)) == normalize(payload)
                    packets[f"{arm}/{cap}"] = {
                        "sources": packet["sources"],
                        "sourceTokens": packet["tokens"],
                        "original": tokens(encoded(payload)),
                        "compact": tokens(GUIDE + "\n" + encoded(view)),
                    }
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(json.dumps(packets, ensure_ascii=False).encode()))
            temp.replace(dest)


def evaluate(panel, out):
    path = out / panel
    design, rows = study.verify_seal(study.root_for(panel))
    fixture = study.ROOT / design["fixture"]
    lines = {
        p.relative_to(fixture / "corpus").as_posix(): p.read_text().splitlines()
        for p in (fixture / "corpus").rglob("*.md")
    }
    gold = {r["id"]: r for r in study.read(fixture / "gold.json")}
    assert len(list(path.glob("*.gz"))) == len(rows)
    records = []
    totals = defaultdict(lambda: {"n": 0, "complete": 0, "noOpening": 0, "actualTokens": 0})
    for qid in rows:
        packets = json.loads(gzip.decompress((path / (qid + ".json.gz")).read_bytes()))
        for arm in ARMS:
            for display in ("original", "compact"):
                for cap in LIMITS:
                    choices = [b for b in SOURCE if packets[f"{arm}/{b}"][display] <= cap]
                    packet = packets[f"{arm}/{max(choices)}"] if choices else {"sources": [], display: 0}
                    proof = packet_result(gold[qid], packet, lines).get("wholeWitnessesExposed")
                    if proof is None:
                        continue
                    key = f"{arm}/{display}/{cap}"
                    totals[key]["n"] += 1
                    totals[key]["complete"] += int(proof)
                    totals[key]["noOpening"] += not choices
                    totals[key]["actualTokens"] += packet[display]
                    records.append([qid, key, max(choices, default=0), packet[display], proof])
    study.write_once(path / "outcomes.json", {"groups": dict(totals), "records": records})
    print(panel, "verified", len(records), "choices", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("panel", choices=["primary", "u1-base", "u2-base"])
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    opts = cli.parse_args()
    prepare(opts.panel, opts.cache, opts.out)
    evaluate(opts.panel, opts.out)
