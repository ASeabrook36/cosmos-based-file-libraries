"""Same source-evidence sensitivity on both sides for punctuation discarded by v1 ingestion."""

import bisect
import copy
import re
from collections import Counter

from demo.library_transfer.eval import study
from demo.library_transfer.geometry.coverage import ProofCoverage
from fli.chunking import _SENTENCE_END

from .trial import PANELS

MARKDOWN_PREFIX = re.compile(r"^#{1,6}(?=\s+)", re.M)


def adjusted(original):
    result = copy.copy(original)
    deleted = {}
    for doc, text in original.texts.items():
        # Remove ATX heading decoration and only quotation marks consumed by v1's sentence-boundary rule.
        offsets = {i for m in MARKDOWN_PREFIX.finditer(text) for i in range(m.start(), m.end())}
        offsets.update(
            i for m in _SENTENCE_END.finditer(text) for i in range(m.start(), m.end()) if text[i] in {'"', "'"}
        )
        deleted[doc] = sorted(offsets)

    def retained(doc, lo, hi):
        points = deleted[doc]
        start = lo
        for cut in points[bisect.bisect_left(points, lo) : bisect.bisect_left(points, hi)]:
            if original.texts[doc][start:cut].strip():
                yield (doc, start, cut)
            start = cut + 1
        if original.texts[doc][start:hi].strip():
            yield (doc, start, hi)

    result.proofs = {}
    for q, options in original.proofs.items():
        rewritten = [tuple(s for extent in alt for s in retained(*extent)) for alt in options]
        assert all(rewritten)
        result.proofs[q] = rewritten
    return result


def run(name):
    panel, parent = PANELS[name]
    out = study.root_for("current-v1-" + name)
    ev = adjusted(ProofCoverage(panel))
    _, packets = study.verify_seal(out)
    _, controls = study.verify_seal(study.root_for(parent))
    strict = study.read(out / "source-verification.json")["rows"]
    results = []
    for z in strict:
        q, a = z["id"], z["arm"]
        packet = packets[q].get(a, controls[q].get(a))
        complete = ev.score(q, packet)
        assert not z["complete"] or complete
        results.append(dict(id=q, arm=a, strict=z["complete"], formatInsensitive=complete))
    summary = Counter(z["arm"] for z in results if z["formatInsensitive"] is True)
    study.write_once(out / "format-sensitivity.json", dict(panel=panel, rows=results, completeByArm=summary))
    print(name, len(ev.proofs), dict(summary))


if __name__ == "__main__":
    for name in PANELS:
        run(name)
