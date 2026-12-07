"""Join two independent source-only referent judgments after both original ballots exist."""

import argparse
from collections import Counter

from demo.library_transfer.eval import study

from . import prepare


def run(family):
    dest = prepare.OUT / "mention-audit"
    form = dest / f"{family}-blind.json"
    anonymous = {r["id"] for r in study.read(form)["cards"]}
    source = dest / f"{family}-key.json"
    key = study.read(source)["rows"]
    assert anonymous == set(key)
    votes = []
    hashes = {}
    for reviewer in ("independent", "second"):
        p = dest / f"{family}-review-{reviewer}.json"
        rows = study.read(p)
        by = {v["id"]: v for v in rows}
        assert len(by) == len(rows) and set(by) == anonymous
        assert all(r["decision"] in {"yes", "no", "uncertain"} and r["reason"].strip() for r in rows)
        hashes[reviewer] = study.filehash(p)
        votes.append(by)
    groups = {}
    for category in ("inferred", "alternative"):
        ids = [k for k, v in key.items() if v["kind"] == category]
        decisions = Counter(tuple(v[k]["decision"] for v in votes) for k in ids)
        groups[category] = dict(
            n=len(ids),
            agreeYes=decisions["yes", "yes"],
            agreeNo=decisions["no", "no"],
            agreeUncertain=decisions["uncertain", "uncertain"],
            disagreements=sum(v for choice, v in decisions.items() if choice[0] != choice[1]),
            byPanel={side: len({key[k]["document"] for k in ids if key[k]["panel"] == side}) for side in "AB"},
        )
    study.write_once(
        dest / f"{family}-results.json",
        dict(
            groups=groups,
            form=study.filehash(form),
            key=study.filehash(source),
            votes=hashes,
            note="One hash-chosen inferred link from each included document. Identity judgments "
            "use the supplied original context. Mixed or uncertain judgments are retained. The alternative "
            "is a source expression, and may itself refer to the pronoun. These counts do not measure answer accuracy.",
        ),
    )
    print(family, groups, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("family", choices=["quoref", "squad"])
    run(p.parse_args().family)
