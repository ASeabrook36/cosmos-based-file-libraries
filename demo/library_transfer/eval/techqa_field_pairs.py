"""Follow a unique authored question-to-answer or issue-to-resolution relation in a local technical-note library."""

import argparse
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import numpy as np

from demo.library_transfer.eval import study, techqa_sections, techqa_source, techqa_title_search
from demo.library_transfer.hierarchy import reader
from demo.library_transfer.reader import DenseEncoder
from demo.library_transfer.reader.engine import Hybrid, tokens

OUT = study.root_for("techqa-field-pairs")
FAQ = {"question", "questions", "q"}
ISSUE = {"problem abstract", "problem description", "problem", "issue", "error description"}
SYMPTOM = {"symptom", "symptoms"}
RESPONSE = {"answer", "answers", "a"}
RESOLUTION = {"resolving the problem", "resolution", "solution", "remediation", "problem conclusion"}
TRIGGER = FAQ | ISSUE | SYMPTOM
DESTINATION = RESPONSE | RESOLUTION
ARMS = [
    "raw125",
    "near125",
    "sameFile",
    "adjacent",
    "lengthPlacebo",
    "roleOnlyGuarded",
    "roleOnly",
    "pair",
    "pairFirst",
]


def key(s):
    return " ".join(re.findall(r"\w+", s.casefold()))


@dataclass(frozen=True)
class Field:
    doc: str
    label: str
    xpath: str
    level: int
    start: int
    body: int
    end: int
    cost: int

    @property
    def role(self):
        return key(self.label)

    @property
    def locator(self):
        return [self.doc, self.start, self.end, self.label, self.xpath]


def parse(doc, text, meta):
    all_marks = []
    offset = meta["titlePrefixChars"]
    for mark in meta["verifiedHeadings"]:
        start = mark["bodyOffset"] + offset
        assert text.startswith(mark["inserted"], start)
        all_marks.append((start, mark))
        offset += len(mark["inserted"])
    fields = []
    for i, (a, m) in enumerate(all_marks):
        end = all_marks[i + 1][0] if i + 1 < len(all_marks) else len(text)
        body = text.find("\n", a, end)
        body = end if body < 0 else body + 1
        fields.append(Field(doc, m["label"], m["xpath"], int(m["tag"][1:]), a, body, end, tokens(text[a:end])))
    pairs = {}
    for i, f in enumerate(fields):
        if f.role not in TRIGGER:
            continue
        target = RESPONSE if f.role in FAQ else RESOLUTION
        candidates = []
        for v in fields[i + 1 :]:
            if v.level < f.level or (v.level == f.level and v.role in FAQ | ISSUE):
                break
            if v.level == f.level and v.role in target and text[v.body : v.end].strip():
                candidates.append(v)
        if len(candidates) == 1:
            pairs[f] = candidates[0]
    return fields, pairs


def hash_tie(f, target):
    return hashlib.sha256(f"{f.doc}/{f.start}/{target.start}/volume-placebo-v1".encode()).digest()


class PairedFields:
    def __init__(self, docs, meta, encoder):
        self.docs = docs
        self.titles = {n: " ".join(z["title"].split()) for n, z in meta.items()}
        self.base = techqa_title_search.make_index(docs, self.titles, encoder)
        self.encoder = encoder
        self.fields = {}
        self.relations = {}
        self.field_spans = []
        self.owner = []
        index_text = []
        for name, text in docs.items():
            fields, pairs = parse(name, text, meta[name])
            self.fields[name] = fields
            self.relations.update(pairs)
            source = self.base.docs[name]
            for f in fields:
                if not text[f.body : f.end].strip():
                    continue
                for s in source.windows(reader.Span(name, f.start, f.end), 125):
                    self.owner.append(f)
                    self.field_spans.append(s)
                    index_text.append(name + "\n" + self.titles[name] + "\n" + f.label + "\n" + text[s.lo : s.hi])
        self.field_index = Hybrid(index_text, encoder)

    def close(self):
        self.field_index.db.close()
        self.base.close()

    def packets(self, query):
        start = perf_counter()
        vector = self.encoder.encode([query], cache=False)[0]
        base = self.base
        rr = {}
        scores = {}
        for name in ("fixed125", "fixed500"):
            scores[name] = base.indexes[name].scores(query, vector)
            rr[name] = np.argsort(-scores[name], kind="stable").tolist()
        fine = defaultdict(list)
        for i in rr["fixed500"]:
            s = base.units["fixed500"][i]
            fine[s.doc].append(s)
        raw_order = rr["fixed125"]
        raw = base.units["fixed125"]
        top_idx = raw_order[0]
        hit = raw[top_idx]
        first_doc = hit.doc
        fn = base.docs[first_doc]
        fields = self.fields[first_doc]
        triggers = []
        for f in fields:
            if f.role not in TRIGGER:
                continue
            a, b = max(hit.lo, f.body), min(hit.hi, f.end)
            if a < b and len(re.sub(r"\s+", "", fn.text[a:b])) >= 12:
                triggers.append(f)
        linked = {self.relations.get(f) for f in triggers}
        target = next(iter(linked)) if len(linked) == 1 and None not in linked else None
        options = [f for f in fields if f.role in DESTINATION]
        fscores = self.field_index.scores(query, vector) if options or target else []
        best = {}
        if len(fscores):
            for j in np.argsort(-fscores, kind="stable"):
                f = self.owner[j]
                if f.doc == first_doc and f not in best:
                    best[f] = int(j)
        options = [f for f in options if f in best]
        preferred = max(options, key=lambda f: fscores[best[f]], default=None)
        raw_spans = [raw[i] for i in raw_order]
        near_options = [j for j in (top_idx - 1, top_idx + 1) if 0 <= j < len(raw) and raw[j].doc == hit.doc]
        near = raw[max(near_options, key=lambda i: scores["fixed125"][i])] if near_options else None
        same = next((s for s in raw_spans[1:] if s.doc == first_doc), None)
        placebo = None
        if target:
            eligible = [f for f in fields if f != target and f not in triggers and f in best]
            placebo = min(eligible, key=lambda f: (abs(f.cost - target.cost), hash_tie(f, target)), default=None)
        entries = {}
        physical = {
            "raw125": None,
            "sameFile": same if target else None,
            "adjacent": near if target else None,
            "lengthPlacebo": self.field_spans[best[placebo]] if target and placebo else None,
            "roleOnlyGuarded": self.field_spans[best[preferred]] if target and preferred else None,
            "roleOnly": self.field_spans[best[preferred]] if preferred else None,
            "pair": self.field_spans[best[target]] if target else None,
            "pairFirst": self.field_spans[best[target]] if target else None,
        }
        for arm in ARMS:
            if arm == "near125":
                proxy = reader.Library.__new__(reader.Library)
                proxy.docs = base.docs
                proxy.units = {"fine190": raw}
                view = proxy.packet(
                    "near190",
                    300,
                    {"fine190": raw_order},
                    {"fine190": scores["fixed125"]},
                    fine,
                    {"fine190": 0.0, "fixed500": 0.0},
                )
            else:
                extra = physical[arm]
                if extra is None:
                    seq = raw_spans
                elif arm == "pairFirst":
                    seq = [extra, hit, *raw_spans[1:]]
                else:
                    seq = [hit, extra, *raw_spans[1:]]
                proxy = reader.Library.__new__(reader.Library)
                proxy.docs = base.docs
                proxy.units = {"custom": seq}
                view = proxy.packet(
                    "custom", 300, {"custom": range(len(seq))}, {}, fine, {"custom": 0.0, "fixed500": 0.0}
                )
            text = "\n\n".join(base.docs[k].card(reader.Span(k, i, j)) for k, i, j in view["ranges"])
            assert tokens(text) == view["tokens"] <= 300
            entries[arm] = dict(ranges=view["ranges"], tokens=view["tokens"], textSHA256=study.qc.digest(text.encode()))
        if not target:
            assert all(
                entries[a] == entries["raw125"]
                for a in ("sameFile", "adjacent", "lengthPlacebo", "roleOnlyGuarded", "pair", "pairFirst")
            )
        return dict(
            firstHit=[first_doc, hit.lo, hit.hi],
            firstCost=tokens(fn.card(hit)),
            triggerFields=[f.locator for f in triggers],
            linkedTarget=target.locator if target else None,
            allNamedDestinations=[f.locator for f in options],
            blindChoice=placebo.locator if placebo else None,
            roleOnlyChoice=preferred.locator if preferred else None,
            targetBudget=target.cost if target else None,
            targetOverlapsFirstHit=min(hit.hi, target.end) > max(hit.lo, target.start) if target else False,
            elapsedMs=(perf_counter() - start) * 1000,
            arms=entries,
        )


def freeze():
    code = [Path(m.__file__) for m in (reader, techqa_title_search, techqa_sections)] + [Path(__file__)]
    study.write_once(
        OUT / "freeze.json",
        dict(
            selection=study.filehash(techqa_source.OUT / "selection-lock.json"),
            titleCode=study.filehash(techqa_title_search.OUT / "freeze.json"),
            protocol=study.filehash(OUT / "protocol.md"),
            arms=ARMS,
            code={str(p.relative_to(study.ROOT)): study.filehash(p) for p in code},
        ),
    )


def open_panel(panel):
    freeze()
    dest = OUT / panel
    dest.mkdir(exist_ok=True)
    if (dest / "opening-lock.json").exists():
        assert study.filehash(dest / "openings.json.gz") == study.read(dest / "opening-lock.json")["sha256"]
        return
    source = techqa_source.OUT / panel
    metadata = study.read(source / "files.json")
    docs = {f: (source / "corpus" / f).read_bytes().decode() for f in metadata}
    qs = study.read(source / "questions.json")
    with DenseEncoder("/private/tmp/library-techqa-title.sqlite") as enc:
        engine = PairedFields(docs, metadata, enc)
        try:
            rows = [dict(id=q["id"], **engine.packets(q["question"])) for q in qs]
            rels = [dict(source=a.locator, target=b.locator) for a, b in engine.relations.items()]
            inventory = [
                dict(
                    document=f,
                    roles=dict(Counter(v.label for v in fs)),
                    availableTargets=sum(v in engine.relations for v in fs),
                    uniqueDestinations=len({engine.relations[v] for v in fs if v in engine.relations}),
                )
                for f, fs in engine.fields.items()
            ]
        finally:
            engine.close()
    study.write_once(dest / "inventory.json", dict(files=inventory, pairs=rels))
    techqa_source.write_binary(
        dest / "openings.json.gz", gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0)
    )
    study.write_once(
        dest / "opening-lock.json",
        dict(
            sha256=study.filehash(dest / "openings.json.gz"),
            inventory=study.filehash(dest / "inventory.json"),
            freeze=study.filehash(OUT / "freeze.json"),
        ),
    )
    print(panel, len(rows), "field-reader queries captured", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["freeze", "A", "B"])
    a = cli.parse_args().action
    if a == "freeze":
        freeze()
    else:
        open_panel(a)
