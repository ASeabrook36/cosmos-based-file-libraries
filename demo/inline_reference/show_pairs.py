"""Build an offline side-by-side viewer from the recorded reference search trials."""

import argparse

from demo.inline_reference.assess import paths
from demo.inline_reference.evaluate import ARMS, ROOT
from demo.reference_follow.show_pairs import build

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--transfer", action="store_true")
    transfer = cli.parse_args().transfer
    panel = paths(transfer)
    name = "inline-reference-transfer-traces.html" if transfer else "inline-reference-traces.html"
    output = ROOT / "output" / name
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        build(
            panel["trial"],
            panel["score"],
            panel["answers"],
            ARMS,
            {"follow": "Follow on demand", "inline": "Include clear entries in search hits"},
            "Inline reference entries",
            "Both readers have the same four tools and the same ranked passages. Compare what reached each agent.",
        )
    )
    print(output)
