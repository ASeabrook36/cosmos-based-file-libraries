"""Reserve the three remaining raw-only personas without addressing the hidden question resource."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
import json
import re
import time
from urllib.error import HTTPError, URLError

from . import reserve as original


OUT = original.OUT.parent / "worksurface-transfer-input"


def raw_requests(panel, ids, locked, build, upstream, allow_download):
    expected = {}
    for scenario in ids:
        for name, commitment in locked[scenario].items():
            assert PurePosixPath(name).name == name and name not in {".",".."}
            filename = f"task_units/task_{int(scenario):03}/workspace/{name}"
            expected[filename] = (scenario, name, commitment)
    available = {name for name in build if re.fullmatch(r"task_units/task_\d+/workspace/.+", name)
                 and str(int(name.split("/")[1][5:])) in ids}
    assert set(expected) == available
    tasks = []
    for path,(scenario,name,commitment) in sorted(expected.items()):
        source, entry = upstream[(scenario,name)], build[path]
        assert source["size"] == entry["size"]
        for r in (source,entry):
            if "lfs" in r:
                assert "sha256:"+r["lfs"]["oid"] == commitment
        suffix = f"task_{int(scenario):03}/{name}"
        tasks.append((panel,suffix,path,dict(entry,originalEntry=source),commitment.removeprefix("sha256:"),
                      allow_download,"input"))
    return tasks


def resolve(task):
    for attempt in range(4):
        try:
            return original.resolve(task)
        except (TimeoutError, URLError) as error:
            if isinstance(error,HTTPError) and (error.code < 500 and error.code != 429):
                raise
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def run(allow_download):
    baseline = original.read("lock.json")
    assert baseline["wsb_commit"] == original.UP
    assert original.read("build-info.json")["sha"] == original.BUILD
    locked = baseline["task_id_to_file_hashes"]
    manifests = original.read("manifest.json")["profiles"]
    build = original.resources(allow_download)
    upstream = {}
    for ref in original.read("up-tree.json"):
        parts = PurePosixPath(ref["path"]).parts
        if ref["type"] == "file" and len(parts) == 4 and parts[2] == "data":
            key = (parts[1],re.sub("^[a-fA-F0-9]{16}_","",parts[3]))
            assert key not in upstream
            upstream[key] = ref
    earlier = json.loads((original.OUT/"reservation.json").read_bytes())
    assert earlier["selected"] == ["product_manager","backend_developer"]
    order, seen, all_scenarios = earlier["hashOrder"], set(), set()
    profiles, hashes, seen_by_profile, shared = {}, {}, {}, {}
    for panel in [*earlier["selected"],*[n for n in order if n not in earlier["selected"]]]:
        unit = original.read(panel+".unit.json")
        ids = {str(s["source_task_id"]) for s in unit["workspace_sources"]}
        assert ids == set(manifests[panel]["task_ids"]) and not ids.intersection(all_scenarios)
        all_scenarios.update(ids)
        by_scenario = {s:{value.removeprefix("sha256:") for value in locked[s].values()} for s in ids}
        file_shas = set.union(*by_scenario.values())
        for prior,old in seen_by_profile.items():
            shared[f"{prior}/{panel}"] = sorted(file_shas & old)
        seen_by_profile[panel] = file_shas
        if panel in earlier["selected"]:
            seen.update(file_shas)
            continue
        request = raw_requests(panel,ids,locked,build,upstream,allow_download)
        with ThreadPoolExecutor(6) as pool:
            files = list(pool.map(resolve,request))
        base = original.CACHE/"input"/panel
        assert {f["path"] for f in files} == {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}
        assert len({f["source_id"] for f in files}) == len(files)
        hashes[panel] = original.persist(OUT/(panel+".json"),{"profile":panel,"files":files})
        local, excluded = set(), {}
        for s in sorted(ids,key=int):
            external, internal = by_scenario[s] & seen, by_scenario[s] & local
            if external or internal:
                excluded[s] = {"earlierPersonaDigests":sorted(external),"earlierScenarioDigests":sorted(internal)}
            local.update(by_scenario[s])
        ordered = sorted(ids,key=lambda s:original.sha(f"worksurface-build-v0.1:{unit['persona']}:{s}".encode()))
        cut = max(1,min(len(ids)-1,round(len(ids)*.2)))
        official = set(ordered[cut:])
        # Task-unit counts are public publisher metadata; no downstream question data is necessary.
        profiles[panel] = {
            "sourceScenarios":len(ids), "fileCount":len(files),"rawBytes":sum(f["bytes"] for f in files),
            "extensions":dict(Counter(PurePosixPath(f["path"]).suffix.lower() for f in files)),
            "distinctSourceDigests":len(file_shas), "fullHiddenTaskCount":unit["hidden_task_count"],
            "fullHiddenCommitment":unit["hidden_task_commitment"],"fullHiddenSourceScenarios":sorted(official,key=int),
            "overlapScenarioExclusions":excluded, "strictHiddenScenarios":sorted(official-set(excluded),key=int),
        }
        seen.update(file_shas)
    assert len(all_scenarios)==100 and len({v["fullHiddenCommitment"] for v in profiles.values()})==3
    decision = {
        "officialSourceCommit":original.UP,"officialBuildCommit":original.BUILD,
        "sourceOrder":[p for p in order if p not in earlier["selected"]],
        "earlierReservation":original.sha((original.OUT/"reservation.json").read_bytes()),
        "sourceManifestDigests":hashes,"sourceScenarioOverlapAcrossPersonas":0,
        "sharedSourceDigestsAcrossPersonas":shared,"profiles":profiles,
        "protocolSHA256":original.sha(Path(__file__).with_name("transfer_protocol.md").read_bytes()),
        "sourceProgramSHA256":original.sha(Path(__file__).read_bytes()),
    }
    print("Reservation SHA-256",original.persist(OUT/"reservation.json",decision))
    for name,s in profiles.items():
        print(name,s["fileCount"],s["rawBytes"],s["fullHiddenTaskCount"],len(s["strictHiddenScenarios"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-public-sources",action="store_true")
    run(parser.parse_args().download_public_sources)
