"""Add a source-blinded supplementary stratum without altering either sealed original holdout."""

import json
import re
import shutil
from collections import Counter

from demo.library_transfer.paper_overviews.freeze import project, save, sha
from demo.library_transfer.paper_overviews.select import read
from .selection import HERE, OUT, PANELS, TOPICS, annotate, fingerprint, sig

# Identified from question wording alone before viewing these papers' targets.
IDS = {
    "train": "586b7470b 8c0a0747a 5f7850254 010e3793e 6e51af908 b9025c398 9c4a4dfa7 9aa52b898 88e9e5ad0 bd1a3c651",
    "dev": "a7d020120 b5bc34e1e b66c9a402 7705dd04a bc4dca3e1 ceb4bac1f e838275bb a1645d0ba a5505e25e",
}


def main():
    seen = {k: set(v) for k, v in json.loads((OUT / "previous-source-fingerprints.json").read_text())["ids"].items()}
    for lab in PANELS:
        for v in json.loads((OUT / lab / "source-annotations.json").read_text()).values():
            f = v["fingerprints"]
            for k in ("title", "body"):
                seen[k].add(f[k])
            seen["anchors"].update(f["anchors"])
    records = []
    for lab, split in PANELS.items():
        root = OUT / lab
        dest = OUT / "inputs" / lab
        corpus = dest / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        original = json.loads((root / "selection.json").read_text())
        native = json.loads((root / "gold.json").read_text())
        source = json.loads((root / "crossline-source-key.json").read_text())
        aux = json.loads((root / "source-annotations.json").read_text())
        for p in (root / "corpus").glob("*.md"):
            target = corpus / p.name
            if target.exists():
                assert target.read_bytes() == p.read_bytes()
            else:
                shutil.copyfile(p, target)
        docs = read(split)
        order = []
        for pid, p in docs.items():
            for q in p["qas"]:
                if any(q["question_id"].startswith(x) for x in IDS[split].split()):
                    order.append((sig("supplement-6-dec-" + q["question_id"]), pid, p, q))
        selected = []
        c = Counter()
        for _, pid, p, q in sorted(order):
            if len(selected) == 4:
                break
            f = fingerprint(project(p))
            if (
                pid in seen["paper"]
                or any(f[k] in seen[k] for k in ("body", "title"))
                or set(f["anchors"]) & seen["anchors"]
            ):
                c["previous use"] += 1
                continue
            lines, anns, canon = annotate(p, q)
            if not any(a["eligible"]["highlights"] for a in canon):
                c["no complete original source key"] += 1
                continue
            for k in ("body", "title"):
                seen[k].add(f[k])
            seen["anchors"].update(f["anchors"])
            seen["paper"].add(pid)
            doc = corpus / (pid + ".md")
            text = "\n".join(lines) + "\n"
            if doc.exists():
                assert doc.read_text() == text
            else:
                doc.write_text(text)
            uid = q["question_id"]
            cat = "explicit two-factor supplement"
            topic = next((t for t, pat in TOPICS.items() if re.search(pat, p["title"], re.I)), "other original topic")
            row = dict(
                question=q["question"], id=uid, paper=pid, title=p["title"], topic=topic, stratum=cat, sourceSplit=split
            )
            selected.append(row)
            original.append(row)
            source[uid] = canon
            aux[uid] = dict(annotations=anns, rawAnnotations=q["answers"], fingerprints=f, sourceSHA256=sha(doc))
            variants = list(dict.fromkeys(" / ".join(a["target"]) for a in anns if a["target"]))
            options = " | ".join(variants)
            statement = (
                "Give both requested facts as far as the text supports them. Official positive alternatives include "
                + options
                + ". "
            )
            statement += "Accept an equivalent complete answer grounded in the paper. An incomplete human alternative alone need not cover both parts."
            native.append(
                dict(
                    id=uid, question=q["question"], genre=topic, kind=cat, answer=options, facts=[dict(text=statement)]
                )
            )
        save(dest / "selection.json", original)
        save(dest / "gold.json", native)
        save(dest / "source-annotations.json", aux)
        save(dest / "crossline-source-key.json", source)
        save(dest / "freeze.json", {"corpus/" + p.name: sha(p) for p in corpus.glob("*.md")})
        records.append(
            dict(
                panel=lab,
                original=len(original) - len(selected),
                additional=selected,
                rejections=c,
                files={p.name: sha(p) for p in dest.glob("*.json")},
            )
        )
    save(
        OUT / "combined-sources-lock.json",
        dict(
            core=sha(OUT / "selection-lock.json"),
            rule=sha(HERE / "two-factor.md"),
            code=sha(HERE / "two_factor.py"),
            panels=records,
        ),
    )
    print([(r["panel"], r["original"], len(r["additional"])) for r in records])


if __name__ == "__main__":
    main()
