"""Run the prespecified second model on the same packets, in reverse order, with the unchanged primary harness."""

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from demo.frozen_transfer import run_answers as primary  # noqa: E402


def main():
    records = primary.RECORDS
    target = records / "sol"
    work = Path("/private/tmp/fli-frozen-transfer-sol-20261206")
    packets = records / "packets.json"
    primary_jobs = primary.jobs
    rows = primary.qc.load(packets)
    original_plan = primary.qc.load(records / "answer-plan.json")
    original = primary.qc.load(records / "answers.json")
    order = [{"id": row["id"], "arm": row["arm"]} for row in primary_jobs(rows)]
    if len(original) != len(order) or any(row["status"] != "answered" for row in original):
        raise ValueError("The first model must finish before the second timed tier starts")
    if (
        order != original_plan["conditionOrder"]
        or primary.qc.digest(packets.read_bytes()) != original_plan["packetsSHA256"]
    ):
        raise ValueError("The second model requires the identical packet schedule and inputs")
    if primary.qc.digest(Path(inspect.getfile(primary)).read_bytes()) != original_plan["scriptSHA256"]:
        raise ValueError("Primary answer harness was modified after the first tier was frozen")
    plans = {
        "model": "gpt-6.2-sol",
        "reasoning": "medium",
        "packetsSHA256": original_plan["packetsSHA256"],
        "primaryRunnerSHA256": original_plan["scriptSHA256"],
        "replicationRunnerSHA256": primary.qc.digest(Path(__file__).read_bytes()),
        "order": "exact reverse of the primary matched schedule",
    }
    record = target / "replication.json"
    if record.is_file() and primary.qc.load(record) != plans:
        raise ValueError("Replication differs from the saved configuration")
    primary.qc.save(record, plans)
    primary.runner.MODEL = plans["model"]
    primary.jobs = lambda rows: reversed(list(primary_jobs(rows)))
    sys.argv = [__file__, "--packets", str(packets), "--records", str(target), "--work", str(work)]
    primary.main()


if __name__ == "__main__":
    main()
