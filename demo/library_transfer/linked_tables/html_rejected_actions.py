"""Distinguish actual original-file API errors from the experiment's matched-action gate."""

from collections import Counter
from pathlib import Path

from demo.library_transfer.compact_usability import product as p
from demo.library_transfer.eval import study
from demo.library_transfer.reader import DenseEncoder

from .html_production import production_server


def run():
    _, qs = study.verify_seal(p.OUT)
    answers = study.read(p.OUT / "answers.json")
    bank = study.read(p.OUT / "source-bank.json")
    rows = []
    with DenseEncoder(p.CACHE) as encoder:
        for a in answers:
            x = qs[a["id"]]
            successes = iter(a["followups"])
            spent = x["sourceTokens"]
            for t in a["transport"]:
                if t["method"] != "tools/call":
                    continue
                r = t["response"].get("result", {})
                if not r.get("isError") and "error" not in t["response"]:
                    spent += next(successes)["sourceTokens"]
                    continue
                assert a["arm"] == "detailed"
                call = t["request"]["params"]
                name, args = call["name"], call["arguments"]
                assert name == "open_evidence"
                par = {**args, "max_tokens": min(p.TOTAL - spent, p.READ, args.get("max_tokens", p.READ))}
                with production_server(p.OUT / "originals", encoder, [x["original"]]) as server:
                    server.ready = server.initialized = True
                    reply = server.handle(
                        dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name=name, arguments=par))
                    )["result"]
                available = bank[a["id"]]["compactControls"]
                fields = {k: v for k, v in par.items() if k != "max_tokens"}
                options = [pars for method, pars in available.values() if method == name]
                differences = sorted(
                    [sorted(k for k, v in fields.items() if opt.get(k) != v) for opt in options],
                    key=lambda s: (len(s), s),
                )
                if reply["isError"]:
                    status = "rejected by actual server"
                    message = reply["content"][0]["text"]
                    original = None
                else:
                    original = reply["structuredContent"]
                    _, cost = p.canonical(name, original)
                    status = (
                        "source exceeds experiment budget"
                        if original.get("budgetNeeded") or cost > par["max_tokens"]
                        else "successful original read outside matched actions"
                    )
                    message = "The original endpoint accepted these requested arguments."
                rows.append(
                    dict(
                        tier=a["tier"],
                        id=a["id"],
                        original=x["original"],
                        args=args,
                        nearestAdvertisedFieldDifferences=differences[0],
                        unmodifiedServerOutcome=status,
                        message=message,
                        originalRead=original,
                    )
                )
    data = dict(
        method="Replay each rejected detailed tool call against the unrestricted-by-menu real product endpoint, "
        "using the same authorized source file, original revision and remaining source allowance. No prompt or "
        "native score changed.",
        answersSHA256=study.filehash(p.OUT / "answers.json"),
        codeSHA256=study.filehash(Path(__file__)),
        counts=dict(Counter(i["unmodifiedServerOutcome"] for i in rows)),
        rows=rows,
    )
    study.write_once(p.OUT / "real-server-error-replay.json", data)
    print(data["counts"])


if __name__ == "__main__":
    run()
