"""Freeze exactly the existing ranked hits, actual read prices, and independent ordinary passage controls."""

from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.capability_panel import fixtures, prepare, service
from demo.library_transfer.eval import study

from . import select

MAIN = study.RECORDS / "menu-public-verified"
ORDINARY = study.RECORDS / "menu-public-passages"
ALL_DIAG = study.RECORDS / "menu-public-all-prices"
DIAG = study.RECORDS / "menu-public-granularity"


@contextmanager
def mapped():
    original = study.root_for
    aliases = {"capability-menu-granularity": ALL_DIAG, "capability-menu-passages": ORDINARY}

    def where(name):
        return aliases[name] if name in aliases else original(name)

    with (
        patch.object(fixtures, "OUT", select.OUT),
        patch.object(prepare, "OUT", MAIN),
        patch.object(study, "root_for", where),
        patch.object(service, "ARMS", ("static", "verified")),
    ):
        yield


def run():
    select.freeze()
    with mapped():
        prepare.prepare()
    main = {r["id"]: r for r in study.read(MAIN / "packets.json")}
    broad = study.read(ALL_DIAG / "packets.json")
    control = {r["id"]: r for r in study.read(ORDINARY / "packets.json")}
    original = study.read(MAIN / "bank.json")["queries"]
    changed = []
    same = []
    reach = []
    for r in broad:
        uid = r["id"]
        row = main[uid]
        assert uid in control
        assert row["static"]["text"] == row["verified"]["text"] == r["filewide"]["text"] == r["regionwide"]["text"]
        differs = prepare.prompt(r, "filewide") != prepare.prompt(r, "regionwide")
        (changed if differs else same).append(uid)
        ops = original[uid]["hits"]
        reach.append(
            dict(
                id=uid,
                family=r["genre"],
                menuPromptDiffers=differs,
                openingTokens=row["verified"]["tokens"],
                hitActions={h: sorted(a) for h, a in ops.items()},
                anyStructure=any(set(v) - {"nearby"} for v in ops.values()),
                verifiedMenuTokens=row["verified"]["menuTokens"],
                staticMenuTokens=row["static"]["menuTokens"],
            )
        )
    assert len(main) == len(original) == len(broad) == len(control) == len(reach)
    eligible = len(changed) >= 8 and sum(main[k]["genre"] != "contract" for k in changed) >= 4
    chosen = (
        (
            sorted(changed, key=lambda k: select.seed("granularity/" + k))[:16]
            + sorted(same, key=lambda k: select.seed("granularity/" + k))[:4]
        )
        if eligible
        else []
    )
    if eligible:
        study.write_once(DIAG / "packets.json", [r for r in broad if r["id"] in set(chosen)])
    study.write_once(
        MAIN / "granularity-gate.json",
        dict(differs=sorted(changed), same=sorted(same), qualified=eligible, chosen=chosen),
    )
    study.write_once(MAIN / "source-opportunities.json", reach)
    files = [
        select.HERE / "protocol.md",
        Path(__file__),
        Path(select.__file__),
        select.OUT / "selection-lock.json",
        MAIN / "serving-freeze.json",
        MAIN / "granularity-gate.json",
        MAIN / "source-opportunities.json",
    ]
    if eligible:
        files.append(DIAG / "packets.json")
    study.write_once(MAIN / "source-gate.json", {str(p.relative_to(study.ROOT)): study.filehash(p) for p in files})
    print(
        "Frozen",
        len(reach),
        "originals",
        len(changed),
        "different menus, diagnostic",
        eligible,
        dict(Counter(r["family"] for r in reach if r["anyStructure"])),
        flush=True,
    )


if __name__ == "__main__":
    run()
