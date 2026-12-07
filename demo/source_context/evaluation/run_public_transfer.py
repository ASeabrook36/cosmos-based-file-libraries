"""Freeze, run or replay a public workbook comparison against an imported local library."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
RUNNER = ROOT / "demo/section_discovery/evaluation/run_packet_views.py"
PLANS = {
    "editions": (
        "public_rates/edition_transfer",
        "public_rates/edition_transfer/README.md",
        "tabular_packet_mcp",
        ("passages", "indexed", "tabular"),
        (
            "flat_tabular_rows",
            "tabular_library_mcp",
            "indexed_library_mcp",
            "file_library_mcp",
            "table_lookup",
            "table_search",
            "native_key_records",
            "native_source",
            "worksheet_grid_mcp",
            "worksheet_grid",
            "workbook_source",
        ),
    ),
    "earlier-census": (
        "public_census/earlier_editions",
        "dated-values-protocol.md",
        "dated_worksheet_mcp",
        ("plain", "grid_paths", "dated_cells"),
        ("worksheet_grid_mcp", "worksheet_grid", "native_source_excel", "workbook_source"),
    ),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=PLANS)
    p.add_argument("stage", choices=("freeze", "all", "publish", "replay"))
    for field in ("library", "work", "quota-state", "output"):
        p.add_argument("--" + field, type=Path, required=True)
    p.add_argument("--until", required=True, help="Timezone-aware deadline recorded when the experiment is frozen")
    p.add_argument("--model", choices=("gpt-6-luna", "gpt-6.2-sol"), default="gpt-6.2-sol")
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    if not 1 <= a.workers <= 12:
        p.error("Choose 1–12 workers")
    inputs, protocol, module, methods, dependencies = PLANS[a.panel]
    fixture = HERE / inputs
    paths = [ROOT / "src/fli_demo" / (name + ".py") for name in dependencies]
    if a.panel == "editions":
        paths.append(fixture / "provenance/native-audit.json")
    else:
        paths.extend(sorted((fixture / "provenance").glob("*.grid.json")))
    # The evaluator uses a single study directory. Keep an existing imported library read-only.
    with tempfile.TemporaryDirectory(prefix="fli-public-workbook-") as temp:
        study = Path(temp)
        for key in ("corpus", "provenance"):
            source = (a.library / key).resolve(strict=True)
            (study / key).symlink_to(source, target_is_directory=True)
        (study / "evaluation").symlink_to((fixture / "evaluation").resolve(strict=True), target_is_directory=True)
        cmd = [
            sys.executable,
            str(RUNNER),
            a.stage,
            "--study",
            str(study),
            "--name",
            a.panel,
            "--protocol",
            str(HERE / protocol),
            "--work",
            str(a.work.resolve()),
            "--quota-state",
            str(a.quota_state.resolve()),
            "--output",
            str(a.output.resolve()),
            "--until",
            a.until,
            "--repeats",
            "2",
            "--workers",
            str(a.workers),
            "--model",
            a.model,
        ]
        for path in paths:
            cmd.extend(["--seal-extra", str(path)])
        for method in methods:
            cmd.extend(["--method", method, "fli_demo." + module, method])
        sys.exit(subprocess.run(cmd, cwd=ROOT, check=False).returncode)


if __name__ == "__main__":
    main()
