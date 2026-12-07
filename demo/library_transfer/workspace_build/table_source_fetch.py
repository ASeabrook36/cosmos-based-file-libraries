"""Retrieve verified publisher views for evaluation only after both original workspace searches are sealed."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from demo.library_transfer.eval import study
from demo.library_transfer.worksurface import reserve

PANELS = ("product_manager", "backend_developer")
ROOT = study.RECORDS / "workspace-build"
OUT = ROOT / "evaluator/table-source"
EVAL = reserve.CACHE / "evaluator"


def inputs():
    if not all((ROOT / p / "packets.jsonl.gz").is_file() for p in PANELS):
        raise ValueError("Both independently frozen search packets are required before evaluator-only access.")
    tree = {v["path"]: v for v in reserve.read("tree.json") if v["type"] == "file"}
    jobs = {}
    for panel in PANELS:
        gold = json.loads((EVAL / panel / "gold.json").read_bytes())
        names = {e["table"] for q in gold for e in q["gold_evidence"] if e["surface"] == "table"}
        path = Path("resources/profiles") / panel / "tables"
        registry = EVAL / path / "registry.json"
        reserve.verify_original(registry.read_bytes(), tree[str(path / "registry.json")])
        reg = json.loads(registry.read_bytes())
        for name in sorted(names):
            filename = reg[name]["parquet"]
            assert Path(filename).name == filename and filename.endswith(".parquet")
            key = str(path / filename)
            jobs[key] = tree[key]
    return jobs


def main():
    jobs = inputs()

    def fetch_one(item):
        key, info = item
        path = EVAL / key
        if not path.exists():
            url = reserve.HOST + "lhpku20010120/WorkSurface-Bench/resolve/" + reserve.BENCH + "/" + quote(key, safe="/")
            raw, _ = reserve.request(url)
            reserve.verify_original(raw, info)
            temp = path.with_suffix(".parquet.part")
            temp.write_bytes(raw)
            temp.replace(path)
        reserve.verify_original(path.read_bytes(), info)
        return key, dict(sha256=study.filehash(path), git=info["oid"], bytes=path.stat().st_size)

    with ThreadPoolExecutor(max_workers=3) as pool:
        files = dict(pool.map(fetch_one, jobs.items()))
    study.write_once(
        OUT / "publisher-views.json",
        dict(
            revision=reserve.BENCH,
            files=files,
            scope="Evaluation-only files; independently frozen search packets never use these Parquet views.",
        ),
    )
    print("Verified", len(files), "published table projections", flush=True)


if __name__ == "__main__":
    main()
