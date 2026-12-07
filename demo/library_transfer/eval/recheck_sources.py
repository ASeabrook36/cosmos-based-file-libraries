"""Replay published source scores against existing immutable JSON receipts."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from demo.library_transfer.eval import study
from demo.library_transfer.overview_transfer import trial as overview
from demo.library_transfer.report_tables import trial as reports


def same_json(path, value):
    # JSON writes tuple sequences as arrays and integer object keys as strings.
    if not path.is_file() or study.read(path) != json.loads(json.dumps(value)):
        raise ValueError(f"The stored source result could not be reproduced: {path}")


def replay(data):
    seals = {}
    for module, folder, panels in (
        (overview, "overview-transfer", ("gov", "bills", "screen")),
        (reports, "report-tables", ("dev", "test")),
    ):
        root = study.RECORDS / folder
        for panel in panels:
            with patch.object(study, "write_once", same_json):
                if module is overview:
                    module.score(data, root, panel)
                else:
                    module.evaluate(data, root, panel)
            seals[f"{folder}/{panel}"] = study.filehash(root / panel / "outcomes.json")
            print("Reproduced", folder, panel, flush=True)
    study.write_once(study.RECORDS / "overview-financial-source-replay.json", seals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    replay(parser.parse_args().data)
