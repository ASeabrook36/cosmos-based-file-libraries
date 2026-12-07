"""Verify held-out claim identities and disjoint source clusters directly against both original FEVEROUS releases."""

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict

from demo.library_transfer.claim_evidence.scoring import LABELS, assess, content_type, targets

ID = re.compile(r"^(.*)_(?:title|sentence|section|table_caption|header_cell|cell|item)(?:_\d+)*$")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(library, originals):
    seen = defaultdict(set)
    report = []
    for panel, split in (("A", "dev"), ("B", "train")):
        source = originals / f"feverous-{split}.jsonl"
        chosen = library / panel / "eval" / "claims.json"
        first = json.loads(chosen.read_text())
        wanted = {r["originalId"]: r for r in first}
        assert len(wanted) == len(first) == 120
        source_labels = Counter()
        nsets = Counter()
        selected = Counter()
        types = Counter()
        raw_seen = set()
        annotated = 0
        for line in source.open():
            native = json.loads(line)
            if native.get("label") not in LABELS:
                assert not native.get("label") and not native.get("evidence") and not native.get("claim")
                continue
            source_labels[native["label"]] += 1
            nsets[len(native["evidence"])] += 1
            if native["id"] not in wanted:
                continue
            assert native["id"] not in raw_seen
            raw_seen.add(native["id"])
            held = wanted[native["id"]]
            assert all(native[k] == held[k] for k in ("claim", "label", "evidence"))
            alternatives = targets(native)
            uni = set()
            for _, content, context in alternatives:
                uni.update(content)
                for related in context.values():
                    uni.update(related)
            full = assess(native, uni, uni)
            assert full["contentComplete"] is True and full["withContextComplete"] is True
            assert not assess(native, set(), uni)["contentComplete"]
            for i, content, ct in alternatives:
                one = content | set().union(*ct.values())
                match = assess(native, one, uni)
                assert i in match["contextMatchingAlternatives"] and i in match["contentMatchingAlternatives"]
            for element in uni:
                parsed = ID.fullmatch(element)
                assert parsed and parsed[1]
                normalized = " ".join(unicodedata.normalize("NFKC", parsed[1]).replace("_", " ").casefold().split())
                seen[normalized].add((panel, held["id"]))
            union_types = {content_type(e) for _, c, _ in alternatives for e in c}
            assert "other" not in union_types
            selected[held["cohort"] + "/" + held["label"]] += 1
            types[held["cohort"] + "/" + "+".join(sorted(union_types))] += 1
            annotated += len(alternatives)
        assert raw_seen == set(wanted)
        report.append(
            dict(
                panel=panel,
                release=source.name,
                releaseSHA256=digest(source),
                selectionSHA256=digest(chosen),
                originalLabels=dict(source_labels),
                originalSetsPerClaim={str(k): v for k, v in nsets.items()},
                selectedClaims=len(first),
                selectedLabels=dict(selected),
                selectedEvidenceTypes=dict(types),
                alternativeSetsVerifiedAgainstOriginal=annotated,
            )
        )
    collisions = {k: sorted(q) for k, q in seen.items() if len(q) > 1}
    if collisions:
        raise ValueError(f"Found cross-claim source clusters: {collisions}")
    return dict(
        sources=report,
        normalizedDistinctSourceTitles=len(seen),
        sharedEvidenceOrContextSourceTitles=collisions,
        nativeSourceDefinition="https://fever.ai/dataset/feverous.html",
        sharedTaskRule="https://fever.ai/2021/task.html",
    )
