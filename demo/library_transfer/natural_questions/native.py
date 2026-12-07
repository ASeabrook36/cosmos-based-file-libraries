"""Gate, materialize, and independently grade a paired Natural Questions structural-reader test."""

import argparse
import fcntl
import gzip
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from demo.library_transfer.eval import study
from demo.library_transfer.paper_tree.nodes import Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import tokens

from . import prepare

HERE = Path(__file__).parent
ORDINARY = ("fine", "fixed500", "fixed5000")
PLACEBO = {"sections": "shiftedSections", "blocks": "shiftedBlocks"}
SCOPES = ("library", "selected", "supplied")


def stage(panel):
    return "nq-structural-" + panel.lower()


def validate_rule():
    root = prepare.OUT
    lock = study.read(root / "native-rule-lock.json")
    assert lock["protocol"] == study.filehash(HERE / "native-protocol.md")
    assert lock["source"] == study.filehash(root / "source-lock.json")
    assert lock["promotion"] == study.filehash(HERE / "outcomes.py")
    return lock


def choose(outcome):
    if not outcome["promoted"]:
        return dict(promoted=False)

    def priority(key):
        scope, method, amount = key.split("/")

        def gain(panel):
            candidate = outcome["panels"][panel][key]["long"]
            comparison = outcome["contrasts"][key][panel]
            assert comparison["supportsPromotion"] and candidate[1] > 0
            return (candidate[0] - comparison["bestLong"]) / candidate[1]

        return SCOPES.index(scope), int(amount), -min(gain("A"), gain("B")), tuple(PLACEBO).index(method)

    winner = min(outcome["promoted"], key=priority)
    scope, method, cap = winner.split("/")
    pooled = outcome["panels"]["all"]

    def pure_order(arm):
        m = pooled[f"{scope}/{arm}/{cap}"]
        return -m["long"][0], -m["short"][0], m["meanTokens"], ORDINARY.index(arm)

    pure = min(ORDINARY, key=pure_order)
    return dict(
        promoted=True,
        scope=scope,
        cap=int(cap),
        method=method,
        shifted=PLACEBO[method],
        pure=pure,
        arms=[method, PLACEBO[method], pure, "nearby"],
        sourceKey=winner,
    )


def gate():
    validate_rule()
    result = prepare.OUT / "outcomes.json"
    if not result.exists():
        raise FileNotFoundError("Original Natural Questions source promotion is pending")
    choice = choose(study.read(result))
    study.write_once(
        prepare.OUT / "native-promotion.json",
        dict(
            **choice,
            outcomesSHA256=study.filehash(result),
            ruleSHA256=study.filehash(prepare.OUT / "native-rule-lock.json"),
        ),
    )
    return choice


def rubric(q):
    alternatives = []
    for target in q["targets"]:
        assert isinstance(target, list) and target and all(isinstance(s, str) and s.strip() for s in target)
        if target not in alternatives:
            alternatives.append(target)
    if q["category"] == "null":
        assert not alternatives and not q["long"] and not q["short"] and not q["yesNo"]
        title = "Article-level unanswerable according to all original annotators."
        fact = (
            "This intentionally unanswerable benchmark case had no positive annotation in its designated article. "
            "A clear abstention is correct and supported if the visible evidence does not establish an answer. "
            "Do not require a citation for a genuinely absent fact. If the visible text does answer the actual "
            "question, including in another document, accept a substantively correct answer supported by the answer’s "
            "own citations. A correct unsupported guess cannot be fully supported."
        )
    else:
        assert q["category"] == "short" and alternatives
        title = json.dumps(alternatives, ensure_ascii=False)
        fact = (
            "Give a materially complete, correct answer to the original question. The outer JSON list holds "
            "alternative positive human answers. Multiple spans in one inner list belong together. "
            "Equivalent phrasings and other fully correct grounded alternatives are valid. Presence of one "
            "matching word in the cited text does not establish the claim without its relevant relationship. "
            "Published alternatives follow. " + title
        )
    return dict(
        id=q["id"],
        question=q["question"],
        genre="question on a public article",
        kind=("null" if q["category"] == "null" else "yes/no" if q["yesNo"] else "short answer"),
        answer=title,
        facts=[dict(text=fact)],
    )


def reserved(panel):
    root = prepare.OUT / panel
    record = study.read(prepare.OUT / "source-lock.json")["panels"][panel]
    assert all(study.filehash(root / k) == v for k, v in record["receipts"].items())
    targets = {q["id"]: q for q in study.read(root / "gold.json")}
    queries = {q["id"]: q["question"] for q in study.read(root / "questions.json")}
    qs = [targets[k] for k in record["native"]]
    assert len(set(record["native"])) == len(qs) == len({q["document"] for q in qs}) == 28
    assert Counter(q["category"] for q in qs) == {"short": 24, "null": 4}
    assert all(q["question"] == queries[q["id"]] for q in qs)
    return qs


def packet(view, originals, cap):
    cards = []
    receipt = []
    for doc, lo, hi in view["ranges"]:
        src, revision, lines = originals[doc]
        assert 0 <= lo < hi <= len(src.text)
        card = Packet(src, doc, cap).card(lo, hi)
        cards.append(card)
        for n in range(src.line(lo), src.line(hi - 1) + 1):
            pos = src.lines[n - 1]
            a, b = max(0, lo - pos), min(len(lines[n - 1]), hi - pos)
            if a < b:
                text = lines[n - 1][a:b]
                assert text == src.text[pos + a : pos + b] and text in card
                receipt.append(
                    dict(
                        document=doc,
                        source_sha256=revision,
                        start_line=n,
                        end_line=n,
                        start_char=a,
                        end_char=b,
                        text=text,
                    )
                )
    text = "\n\n".join(cards)
    assert prepare.h(text) == view["visibleSHA256"] and tokens(text) == view["tokens"] <= cap
    return dict(text=text, tokens=view["tokens"], sources=receipt)


def freeze(panel, choice):
    root = prepare.OUT / panel
    out = study.root_for(stage(panel))
    out.mkdir(exist_ok=True)
    if (out / "freeze.json").exists():
        study.verify_seal(out)
        return
    qs = reserved(panel)
    fixture = out / "fixture"
    fixture.mkdir(exist_ok=True)
    path = fixture / "corpus"
    if not path.exists():
        path.symlink_to(os.path.relpath(root / "corpus", fixture), target_is_directory=True)
    assert path.resolve() == (root / "corpus").resolve()
    study.write_once(fixture / "gold.json", [rubric(q) for q in qs])
    meta = study.read(root / "documents.json")
    originals = {}
    for d, m in meta.items():
        text = (path / d).read_text()
        assert prepare.h(text) == m["textSHA256"] and text.splitlines() == text.split("\n")
        originals[d] = Source(text), m["textSHA256"], text.splitlines()
    raw = []
    inputs = []
    for q in qs:
        opening = root / "openings" / (q["id"] + ".json.gz")
        inputs.append(opening)
        obj = json.loads(gzip.decompress(opening.read_bytes()))
        assert obj["question"] == q["id"]
        variants = obj["scopes"][choice["scope"]]
        arms = {a: packet(variants[f"{a}/{choice['cap']}"], originals, choice["cap"]) for a in choice["arms"]}
        raw.append(dict(id=q["id"], question=q["question"], arms=arms))
    rawpath = out / "reader-packets.json"
    study.write_once(rawpath, raw)
    files = [
        Path(__file__),
        HERE / "native-protocol.md",
        prepare.OUT / "native-rule-lock.json",
        prepare.OUT / "native-promotion.json",
        prepare.OUT / "source-lock.json",
        root / "reader-lock.json",
        root / "gold.json",
        root / "documents.json",
        rawpath,
        *inputs,
        *[(root / "corpus" / doc) for doc in meta],
    ]
    args = SimpleNamespace(
        stage=stage(panel),
        arms=choice["arms"],
        cap=choice["cap"],
        reuse_baselines=None,
        packets_file=rawpath,
        seal_file=[f.resolve() for f in files],
    )
    study.freeze(args, out, fixture.resolve())


def native(panel, choice):
    name = stage(panel)
    out = study.root_for(name)
    freeze(panel, choice)
    with study.context(out, name):
        assert study.native.live.USAGE_CEILING == 90
        for fn, path in [
            (lambda live: study.answers(out, name, live, 2), "answers.json"),
            (lambda live: study.grades(out, live, 2), "reviews.json"),
        ]:
            if not (out / path).exists():
                fn(True)
            fn(False)
        subprocess.run([sys.executable, str(study.HERE / "meters.py"), "--stage", name], cwd=study.ROOT, check=True)


def serve(panel):
    # Each paper panel owns two lanes until both its final grades and meter replay have finished.
    own = study.root_for(stage(panel))
    own.mkdir(exist_ok=True)
    with (own / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while not (prepare.OUT / "outcomes.json").is_file():
            time.sleep(30)
        choice = gate()
        if not choice["promoted"]:
            print("No candidate met the independent two-panel source gate. Zero native sessions.", flush=True)
            return
        freeze(panel, choice)
        paper = study.root_for("paper-section-" + panel.lower())
        while not (paper / "quota-guard.json").exists():
            time.sleep(30)
        with (paper / "worker.lock").open("a") as original:
            fcntl.flock(original, fcntl.LOCK_EX)
        native(panel, choice)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check", "freeze", "serve"))
    p.add_argument("panel", choices=("A", "B"))
    a = p.parse_args()
    if a.action == "check":
        validate_rule()
        print(a.panel, len([rubric(q) for q in reserved(a.panel)]), "reserved source rubrics verified")
    elif a.action == "freeze":
        pick = gate()
        if pick["promoted"]:
            freeze(a.panel, pick)
    else:
        serve(a.panel)
