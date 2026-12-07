"""Regenerate the frozen mixed-panel selections, sources, scopes and evaluator keys in two isolated workspaces."""

import contextlib
import difflib
import importlib
import shutil
import sys
import tarfile
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

from . import selection_common as live

NAMES = (
    "table-selection.json",
    "prose-selection.json",
    "interference-selection.json",
    "selection-history.json",
    "source-lock.json",
    "selection-lock.json",
    "A/eval/gold.json",
    "B/eval/gold.json",
)


def run():
    seal = live.read(live.OUT / "selection-lock.json")
    src = live.read(live.OUT / "source-lock.json")
    archive = live.OUT / "selection-code-at-freeze.tar.gz"
    report = {}
    dst = live.OUT / "compatibility-v1"
    dst.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mixed-intake-replay-") as tmp:
        scratch = Path(tmp)
        frozen = scratch / "frozen"
        frozen.mkdir()
        with tarfile.open(archive) as tar:
            assert set(tar.getnames()) == seal["program"].keys()
            for f, h in seal["program"].items():
                b = tar.extractfile(f).read()
                assert live.digest(b) == h
                (frozen / f).write_bytes(b)
        proto = live.CODE / "protocol.md"
        assert live.digest(proto.read_bytes()) == live.read(live.OUT / "table-selection.json")["protocol"]
        shutil.copy(proto, frozen / "protocol.md")
        changes = {}
        patchtext = []
        for f, old in seal["program"].items():
            original = (frozen / f).read_text()
            now = (live.CODE / f).read_text()
            changes[f] = dict(frozen=old, current=live.digest(now), changed=original != now)
            patchtext.extend(
                difflib.unified_diff(
                    original.splitlines(True), now.splitlines(True), fromfile="frozen/" + f, tofile="current/" + f
                )
            )
        (dst / "exact-generator-changes.diff").write_text("".join(patchtext))
        for name, code in [("frozen", frozen), ("current", live.CODE)]:
            dest = scratch / (name + "-output")
            dest.mkdir()
            pkg = "_mixed_clean_" + name
            module = types.ModuleType(pkg)
            module.__path__ = [str(code)]
            sys.modules[pkg] = module
            common = importlib.import_module(pkg + ".selection_common")
            common.ROOT = live.ROOT
            common.R = live.R
            common.DATA = live.DATA
            common.OUT = dest
            common.CODE = code
            shutil.copy(live.OUT / "selection-history.json", dest / "selection-history.json")
            with (
                contextlib.redirect_stdout(sys.stderr),
                patch("urllib.request.urlopen", side_effect=AssertionError("offline replay")),
            ):
                for short, fn in [
                    ("links", "select"),
                    ("prose", "select"),
                    ("interference", "select"),
                    ("material", "material"),
                    ("keys", "build"),
                ]:
                    getattr(importlib.import_module(pkg + ".selection_" + short), fn)()
            targets = (
                [f for f in NAMES if f != "selection-lock.json"]
                + list(src["core"])
                + ["blobs/" + f for f in src["blobs"]]
            )
            hashes = {f: live.digest((dest / f).read_bytes()) for f in sorted(set(targets))}
            mismatches = [f for f, h in hashes.items() if h != live.digest((live.OUT / f).read_bytes())]
            assert not mismatches, (name, mismatches)
            made = live.read(dest / "selection-lock.json")
            assert {k: v for k, v in made.items() if k != "program"} == {
                k: v for k, v in seal.items() if k != "program"
            }
            natural = live.digest((dest / "selection-lock.json").read_bytes())
            if name == "frozen":
                assert natural == live.digest((live.OUT / "selection-lock.json").read_bytes())
            else:
                # Verify the actual original seal and its preserved software bytes.
                shutil.copy(live.OUT / "selection-lock.json", dest / "selection-lock.json")
                shutil.copy(archive, dest / archive.name)
                importlib.import_module(pkg + ".selection_keys").build()
            assert (dest / "selection-lock.json").read_bytes() == (live.OUT / "selection-lock.json").read_bytes()
            report[name] = dict(
                matchingDataAndProvenanceFiles=len(hashes),
                recreatedHashes=hashes,
                naturalFreshSelectionLockSHA256=natural,
                matchingFrozenLockAfterReplay=live.digest((dest / "selection-lock.json").read_bytes()),
                newlyGeneratedFinalLockDiffersOnlyInProgramMetadata=made["program"] != seal["program"],
            )
        live.write(
            dst / "receipt.json",
            dict(
                version=1,
                comparison=report,
                code=changes,
                codeArchiveSHA256=live.digest(archive.read_bytes()),
                diffSHA256=live.digest((dst / "exact-generator-changes.diff").read_bytes()),
                assumptions="Start with the frozen historical exclusion snapshot and pinned raw public inputs. "
                "Both independently recompute all ordinary, interference and table selections, source surfaces, "
                "question lists, scopes, references and the source lock. Network is disabled. A brand-new current "
                "final seal records the actual current program version. In compatibility mode the original final "
                "seal and original six archived hashes remain unchanged. No case, key, scope or source is changed.",
                inputExclusionSnapshotSHA256=live.digest((live.OUT / "selection-history.json").read_bytes()),
            ),
        )
    print({k: v["matchingDataAndProvenanceFiles"] for k, v in report.items()}, flush=True)


if __name__ == "__main__":
    run()
