"""Fetch pinned public source manifests only. Hidden payloads and original runs have no URLs here."""
import json
import re

from .reserve import BENCH, BUILD, BUILD_REPO, CACHE, HOST, UP, UP_REPO, request


def dataset_metadata(repo, rev):
    url = f"https://huggingface.co/api/datasets/{repo}/revision/{rev}"
    data, _ = request(url)
    assert json.loads(data)["sha"] == rev
    return data


def listing(repo, revision, suffix=""):
    url = f"https://huggingface.co/api/datasets/{repo}/tree/{revision}{suffix}?recursive=true&limit=1000"
    rows = []
    while url:
        data, next_page = request(url)
        rows += json.loads(data)
        link = re.search(r'<([^>]+)>; rel="next"', next_page)
        url = link[1] if link else None
    return json.dumps(rows, sort_keys=True).encode()


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    code = "3189f3307f62b5efee3b77cce550f1686ad56aa1"
    bench_repo = "lhpku20010120/WorkSurface-Bench"
    def save(name, raw):
        path = CACHE / name
        if not path.is_file():
            path.write_bytes(raw)
    save("github.json", request(f"https://api.github.com/repos/haolpku/WorkSurface-Bench/commits/{code}")[0])
    save("build-info.json", dataset_metadata(BUILD_REPO, BUILD))
    save("upstream.json", dataset_metadata(UP_REPO, UP))
    save("tree.json", listing(bench_repo, BENCH))
    save("up-tree.json", listing(UP_REPO, UP, "/task_lite_clean_en"))
    bench_base = HOST + bench_repo + "/resolve/" + BENCH + "/resources/"
    for filename, remote in (("lock.json", "wsb_lock.json"), ("manifest.json", "manifest.json")):
        save(filename, request(bench_base + remote)[0])
    profiles = json.loads((CACHE / "manifest.json").read_bytes())["profiles"]
    build_base = HOST + BUILD_REPO + "/resolve/" + BUILD + "/persona_units/"
    for profile in profiles:
        save(profile + ".unit.json", request(build_base + profile + "/unit.json")[0])


if __name__ == "__main__":
    main()
