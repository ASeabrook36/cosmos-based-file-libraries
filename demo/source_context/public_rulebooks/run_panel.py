"""Run the frozen WCA comparison with the shared read-only MCP evaluator and private receipt paths."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE.parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("freeze", "all", "answer", "grade", "publish", "replay"))
    p.add_argument("--study", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument(
        "--output", type=Path, required=True, help="Private scorecard path, which may contain quoted source text"
    )
    p.add_argument("--quota-state", type=Path, required=True, help="Shared account-wide allowance ledger")
    p.add_argument("--until", required=True, help="Timezone-aware hard deadline for new included-quota calls")
    p.add_argument("--model", choices=("gpt-6.2-sol", "gpt-6-luna"), default="gpt-6.2-sol")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument(
        "--publisher-development", action="store_true", help="Use the separate retrospective publisher field arm"
    )
    a = p.parse_args()
    field = BASE.parent / "publisher_metadata"
    module = "fli_demo.publisher_metadata_mcp" if a.publisher_development else "fli_demo.governing_source_mcp"
    arms = ["publisher_context"] if a.publisher_development else ["plain", "context", "governing_context"]
    if a.output.resolve().is_relative_to(REPO):
        p.error("Store the complete scorecard outside the checkout")
    args = [
        sys.executable,
        str(REPO / "demo/section_discovery/evaluation/run_source_context.py"),
        a.stage,
        "--study",
        str(a.study),
        "--work",
        str(a.work),
        "--output",
        str(a.output),
        "--name",
        "wca-publisher-development" if a.publisher_development else "wca-historical",
        "--protocol",
        str((field if a.publisher_development else BASE) / "protocol.md"),
        "--quota-state",
        str(a.quota_state),
        "--until",
        a.until,
        "--module",
        module,
        "--arms",
        *arms,
        "--repeats",
        "2",
        "--workers",
        str(a.workers),
        "--model",
        a.model,
    ]
    extras = (
        [
            REPO / "src/fli_demo/publisher_metadata.py",
            REPO / "src/fli_demo/governing_source_mcp.py",
            field / "fixtures.json",
        ]
        if a.publisher_development
        else []
    )
    for f in (
        *extras,
        REPO / "src/fli_demo/governing_context.py",
        REPO / "src/fli_demo/source_context_mcp.py",
        REPO / "src/fli_demo/nearby_control_mcp.py",
        BASE / "sources.json",
        BASE / "gold-references.json",
        BASE / "review-receipts.json",
    ):
        args.extend(["--seal-extra", str(f)])
    return subprocess.run(args, cwd=REPO, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
