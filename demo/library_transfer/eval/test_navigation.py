import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import navigation_transport as transport
import navigation_trial as trial
import pytest
import study
from navigation import ARMS, CAP, ITEM, MENU, OPEN, NavigationFile

from demo.library_transfer.reader import DenseEncoder


def sample(root):
    corpus = root / "corpus"
    corpus.mkdir()
    original = (
        "# Source document mock\n\nAn introductory sentence has an orange marker.\n\nSECTION I: ACCESS\n\n"
        "The permit requires a copper stamp.\nThe desk opens at noon.\n\nSECTION II: ARCHIVES\n\n"
        + "\n".join(f"The register for batch {n} contains documents and stamps for review." for n in range(100))
        + "\nThe terminal entry records the cedar decision.\n"
    )
    (corpus / "mock.md").write_text(original)
    return corpus


def test_budgets_and_blinding(tmp_path):
    corpus = sample(tmp_path)
    with DenseEncoder() as enc:
        f = NavigationFile(corpus, "mock.md", enc)
        try:
            q = "When does the desk open, and which stamp does the permit require?"
            offers = f.offer(q)
            raw, structured = offers.values()
            assert raw["opening"] == structured["opening"] and raw["ids"] == structured["ids"]
            originals = {"mock.md": (study.filehash(corpus / "mock.md"), (corpus / "mock.md").read_text().splitlines())}
            for a, v in offers.items():
                study.check_sources(v, originals, CAP)
                assert v["openingTokens"] <= OPEN and v["menuTokens"] <= MENU
                for line, idx in zip(v["menu"].splitlines(), v["ids"], strict=True):
                    view = f.open([idx], a, set(v["ids"]))
                    assert f"open {view['tokens']} tokens" in line
                view = f.open(v["ids"][:3], a, set(v["ids"]))
                assert sum(view["unitCosts"]) <= 3 * ITEM and view["tokens"] <= CAP
                study.check_sources(view, originals, CAP)
                row = {"id": "mock", "question": q, "document": "mock.md", a: v}
                fake = dict(
                    arm=a, followups=[{"packet": view}], promptSHA256=study.qc.digest(trial.prompt(row, a).encode())
                )
                evidence = trial.neutral_source(fake, row)
                assert "Read options" not in evidence and v["ids"][0] not in evidence and "copper" in evidence
                with pytest.raises(ValueError):
                    f.open(["made-up"], a, set(v["ids"]))
            orphan = next(k for k, x in enumerate(f.atoms) if "orange" in x.text)
            passage = next(i for i, p in enumerate(f.flat) if orphan in p.keys)
            fallback = f.option(passage, orphan)
            assert fallback["h"] is None and fallback["structure"] == fallback["raw"]
            idx = next(k for k, x in enumerate(f.atoms) if "copper" in x.text)
            i = next(i for i, p in enumerate(f.flat) if idx in p.keys)
            op = f.option(i, idx)
            assert "SECTION I: ACCESS" in op["structure"]["text"] and "desk opens" in op["structure"]["text"]
            last = len(f.atoms) - 1
            i = next(i for i, p in enumerate(f.flat) if last in p.keys)
            op = f.option(i, last)
            assert "SECTION II: ARCHIVES" in op["structure"]["text"] and "cedar" in op["structure"]["text"]
            assert op["structure"]["tokens"] <= ITEM and "SECTION I: ACCESS" not in op["structure"]["text"]
        finally:
            f.close()


def wire_test():
    with TemporaryDirectory(dir="/private/tmp", prefix="navi-") as folder:
        root = Path(folder)
        corpus = sample(root)
        ids = [dict(id="Q", question="Source: Source document mock. Which stamp and what time?")]
        packets, bindings = transport.prepare(corpus, ids, root / "cache.sqlite")
        bound = root / "bindings.json"
        bound.write_text(json.dumps(bindings))
        sock = root / "socket"
        runner = Path(trial.__file__).resolve()
        broker = subprocess.Popen(
            [
                sys.executable,
                str(runner),
                "broker",
                "--socket",
                str(sock),
                "--corpus",
                str(corpus),
                "--extra",
                str(bound),
                "--cache",
                str(root / "cache.sqlite"),
            ]
        )
        try:
            end = time.monotonic() + 30
            while not sock.is_socket():
                assert broker.poll() is None and time.monotonic() < end
                time.sleep(0.1)
            for a in ARMS:
                dest = root / f"Q-{a}"
                dest.mkdir()
                ledger = dest / "source-1.jsonl"
                proc = subprocess.Popen(
                    [sys.executable, str(runner), "proxy", "--socket", str(sock), "--arm", a, "--ledger", str(ledger)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )

                def rpc(req, reply=True, proc=proc):
                    proc.stdin.write(json.dumps({"jsonrpc": "2.0", **req}) + "\n")
                    proc.stdin.flush()
                    return json.loads(proc.stdout.readline())["result"] if reply else None

                try:
                    rpc(
                        {
                            "id": 1,
                            "method": "initialize",
                            "params": {"protocolVersion": "2024-11-05", "clientInfo": {}, "capabilities": {}},
                        }
                    )
                    rpc({"method": "notifications/initialized"}, False)
                    listed = rpc({"id": 2, "method": "tools/list"})
                    assert {d["name"] for d in listed["tools"]} == {"search_passages", "read_source"}
                    for n, name, args in [
                        (3, "read_source", {"ids": packets[0][a]["ids"][:3]}),
                        (4, "search_passages", {"query": "copper stamp and noon"}),
                        (5, "read_source", {"ids": packets[0][a]["ids"][:1]}),
                    ]:
                        message = rpc({"id": n, "method": "tools/call", "params": {"name": name, "arguments": args}})
                        if n < 5:
                            assert not message["isError"]
                            data = json.loads(message["content"][0]["text"])
                            log = json.loads(ledger.read_text().splitlines()[-1])
                            assert data["text"] == log["packet"]["text"] and log["args"] == args
                        else:
                            assert message["isError"]
                finally:
                    proc.stdin.close()
                    proc.wait(timeout=5)
        finally:
            broker.terminate()
            broker.wait(timeout=5)
    print("Both MCP sessions returned exactly the two observed local evidence packets and rejected a third call.")


if __name__ == "__main__":
    wire_test()
