"""Register the untouched LongBench B source set against the exact already graded A navigation implementation."""

import argparse

import study


def register():
    prior = study.root_for("navigation-longbench-a")
    design, _ = study.verify_seal(prior)
    fixture = study.RECORDS / "longform/B"
    future = study.root_for("navigation-longbench-b")
    code = {name: digest for name, digest in design["files"].items() if not name.startswith(design["fixture"] + "/")}
    inputs = {str(p.relative_to(study.ROOT)): study.filehash(p) for p in fixture.rglob("*") if p.is_file()}
    cases = study.read(fixture / "gold.json")
    assert len(cases) == 24 and len({q["genre"] for q in cases}) == 6
    plan = dict(
        questionCount=24,
        families=6,
        sourceFiles=len(list((fixture / "corpus").glob("*.md"))),
        sourceFixture=str(fixture.relative_to(study.ROOT)),
        frozenSourceInputs=inputs,
        software=code,
        priorFreezeSHA256=study.filehash(prior / "freeze.json"),
        candidate=design["arms"],
        criteria="All published questions, same menu algorithm, local model tiers, budgets, outcome and replay.",
        nativeLane="after interactive-bundle-unscoped is graded and replayed, at most four workers",
    )
    study.write_once(future / "registration.json", plan)
    return plan


def verify():
    plan = register()
    out = study.root_for("navigation-longbench-b")
    d, _ = study.verify_seal(out)
    assert all(d["files"][p] == sha for p, sha in (plan["software"] | plan["frozenSourceInputs"]).items())
    assert d["fixture"] == plan["sourceFixture"] and d["arms"] == plan["candidate"]
    print("Verified original A software and precommitted B input digests.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("register", "verify"))
    if p.parse_args().action == "register":
        register()
    else:
        verify()
