"""Reserve only immutable workspace source files. This program has no downstream task-file URL."""

import argparse
import hashlib
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen


CACHE = Path("/private/tmp/library-public-bench/worksurface")
OUT = Path("records/library-transfer-20261206/worksurface-input")
BUILD = "b6beed8ed2d0cb212872d6cf09db016363a0897c"
UP = "60b08b1cc2e8054afbc3ca2160d37876b4f0765c"
BENCH = "3b3aef45f1e8f69416d6112c46e6e873cf522315"
HOST = "https://huggingface.co/datasets/"
BUILD_REPO = "lhpku20010120/WorkSurface-Build"
UP_REPO = "Workspace-Bench/Workspace-Bench-Lite"


def read(name):
    return json.loads((CACHE / name).read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def request(url):
    with urlopen(Request(url, headers={"User-Agent": "public-workspace-source-audit/1"}), timeout=90) as response:
        return response.read(), response.headers.get("Link", "")


def resources(allow_network):
    full = CACHE / "build-tree-complete.json"
    if not full.exists():
        if not allow_network:
            raise FileNotFoundError(full)
        url = f"https://huggingface.co/api/datasets/{BUILD_REPO}/tree/{BUILD}?recursive=true&limit=1000"
        rows = []
        while url:
            data, header = request(url)
            rows.extend(json.loads(data))
            link = re.search(r'<([^>]+)>; rel="next"', header)
            url = link[1] if link else None
        full.write_text(json.dumps(rows, sort_keys=True))
    tree = {e["path"]: e for e in read(full.name) if e["type"] == "file"}
    assert set(tree) == {r["rfilename"] for r in read("build-info.json")["siblings"]}
    return tree


def verify_original(raw, entry):
    assert len(raw) == entry["size"]
    if "lfs" in entry:
        assert sha(raw) == entry["lfs"]["oid"]
    else:
        assert hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == entry["oid"]
    if "originalEntry" in entry:
        verify_original(raw, entry["originalEntry"])


def resolve(task):
    profile, suffix, name, entry, locked_sha, allow_network, directory = task
    base = CACHE / directory / profile
    loc = base.joinpath(*PurePosixPath(suffix).parts)
    assert loc.resolve().is_relative_to(base.resolve()) and not loc.is_symlink()
    if not loc.exists():
        if not allow_network:
            raise FileNotFoundError(loc)
        repo, pin = (BUILD_REPO, BUILD) if directory == "input" else (UP_REPO, UP)
        raw, _ = request(f"{HOST}{repo}/resolve/{pin}/{quote(name)}")
        verify_original(raw, entry)
        if locked_sha:
            assert sha(raw) == locked_sha
        loc.parent.mkdir(parents=True, exist_ok=True)
        loc.write_bytes(raw)
    raw = loc.read_bytes()
    verify_original(raw, entry)
    digest = sha(raw)
    if locked_sha:
        assert digest == locked_sha
    return {"source_id": sha((profile + "/" + suffix).encode())[:20],
            "path": suffix, "bytes": len(raw), "sha256": digest}


def persist(path, value):
    b = (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
    if path.exists():
        assert path.read_bytes() == b
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b)
    return sha(b)


def run(allow_network):
    source_lock = read("lock.json")
    assert (source_lock["wsb_commit"], read("build-info.json")["sha"]) == (UP, BUILD)
    upstream = {r["path"]: r for r in read("up-tree.json") if r["type"] == "file"}
    assert set(upstream) == {r["rfilename"] for r in read("upstream.json")["siblings"]
                             if r["rfilename"].startswith("task_lite_clean_en/")}
    build = resources(allow_network)
    bench = {r["path"]: r for r in read("tree.json") if r["type"] == "file"}
    profiles = read("manifest.json")["profiles"]
    candidates, summary = {}, {}
    for profile, meta in profiles.items():
        unit = read(profile + ".unit.json")
        ids = {str(r["source_task_id"]) for r in unit["workspace_sources"]}
        assert ids == set(meta["task_ids"])
        declared = {f"task_units/task_{int(k):03}/workspace/{fname}": (k, fname, digest)
                    for k in ids for fname, digest in source_lock["task_id_to_file_hashes"][k].items()}
        available = {p for p in build if re.fullmatch(r"task_units/task_\d+/workspace/.+", p)
                     and str(int(p.split("/")[1][5:])) in ids}
        assert available == set(declared)
        native, optional = [], []
        original_clean = {}
        for p, rec in upstream.items():
            parts = PurePosixPath(p).parts
            if len(parts) != 4 or parts[1] not in ids or parts[2] != "data":
                continue
            fname = re.sub("^[a-fA-F0-9]{16}_", "", parts[-1])
            assert (parts[1], fname) not in original_clean
            original_clean[parts[1], fname] = rec
            if fname not in source_lock["task_id_to_file_hashes"][parts[1]]:
                suffix = f"task_{int(parts[1]):03}/{parts[-1]}"
                optional.append((profile, suffix, p, rec, None, allow_network, "optional-input"))
        for p, (k, fname, digest) in declared.items():
            rel = PurePosixPath(fname)
            assert len(rel.parts) == 1 and rel.name not in {".", ".."}
            orig, rec = original_clean[k, fname], build[p]
            assert orig["size"] == rec["size"]
            if ("lfs" in orig) == ("lfs" in rec):
                assert orig.get("lfs", {}).get("oid", orig["oid"]) == rec.get("lfs", {}).get("oid", rec["oid"])
            for item in (orig, rec):
                if "lfs" in item:
                    assert "sha256:" + item["lfs"]["oid"] == digest
            suffix = f"task_{int(k):03}/{fname}"
            native.append((profile, suffix, p, dict(rec, originalEntry=orig), digest.removeprefix("sha256:"), allow_network, "input"))
        candidates[profile] = sorted(native), sorted(optional)
        canonical = [r for p, r in bench.items() if p.startswith("resources/profiles/" + profile + "/")]
        summary[profile] = {
            "sourceScenarios": len(ids), "declaredRawFiles": len(native), "rawBytes": sum(t[3]["size"] for t in native),
            "additionalUpstreamFiles": len(optional), "additionalUpstreamBytes": sum(t[3]["size"] for t in optional),
            "fileExtensions": dict(Counter(PurePosixPath(t[1]).suffix.lower() for t in native)),
            "canonicalFilesIncludingRegistries": len(canonical), "canonicalBytes": sum(r["size"] for r in canonical),
            "canonicalDocCount": meta["n_kb_docs"], "canonicalTables": meta["n_table_views"],
            "canonicalGraphNodes": meta["n_graph_nodes"], "canonicalGraphEdges": meta["n_graph_edges"],
            "hiddenCount": unit["hidden_task_count"], "hiddenTaskCommitment": unit["hidden_task_commitment"],
            "numberOfPublicCalibrationExamples": len(unit["calibration_episodes"]),
        }
    order = sorted(profiles, key=lambda p: (sha(("library/worksurface/v1/" + p).encode()), p))
    selected = [p for p in order if summary[p]["rawBytes"] <= 160_000_000][:2]
    assert len(selected) == 2
    hashes, sets = {}, {}
    for profile in selected:
        native, optional = candidates[profile]
        for group, tasks in (("input", native), ("optional-input", optional)):
            with ThreadPoolExecutor(5) as pool:
                items = list(pool.map(resolve, tasks))
            assert len({i["source_id"] for i in items}) == len(items)
            assert {f.relative_to(CACHE / group / profile).as_posix() for f in (CACHE / group / profile).rglob("*")
                    if f.is_file()} == {i["path"] for i in items}
            name = profile + ".json" if group == "input" else "optional/" + profile + ".json"
            hashes[name] = persist(OUT / name, {"profile": profile, "files": items})
            if group == "input":
                sets[profile] = {i["sha256"] for i in items}
    assert not sets[selected[0]].intersection(sets[selected[1]])
    persist(OUT / "reservation.json", {
        "buildRepo": BUILD_REPO, "buildCommit": BUILD, "sourceCommit": UP, "benchCommit": BENCH,
        "codeCommit": read("github.json")["sha"], "hashOrder": order, "profiles": summary, "selected": selected,
        "sourceManifestSHA256": hashes, "overlapAcrossSelectedOriginalPayloads": 0,
        "protocolSHA256": sha(Path(__file__).with_name("protocol.md").read_bytes()),
        "inputProgramSHA256": sha(Path(__file__).read_bytes()), "downstreamTaskPayloadsOpened": False,
    })
    print(json.dumps({"selected": selected, "profiles": summary, "manifests": hashes}, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--download-public-sources", action="store_true")
    run(p.parse_args().download_public_sources)
