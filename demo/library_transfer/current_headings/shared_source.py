"""Sensitivity for original text duplicated across previously used panels."""

from demo.library_transfer.current_baseline.sizes import REGISTRY
from demo.library_transfer.eval import study
from demo.library_transfer.geometry.census import OUT as GEO
from demo.library_transfer.geometry.join import intervals

from .build import ARMS, OUT


def clusters():
    files = study.read(GEO / "panel-files.json")
    keep = {v[0] for v in REGISTRY.values()}
    rows = [r for r in study.read(GEO / "rows.json") if r["panel"] in keep]
    parents = {}

    def root(k):
        while k in parents:
            k = parents[k]
        return k

    def join(a, b):
        x, y = root(a), root(b)
        if x != y:
            parents[max(x, y)] = min(x, y)

    lookup = {}
    for r in rows:
        key = f"q/{r['panel']}/{r['id']}"
        # Source-independent coordinate work already created per-panel shared document components.
        join(key, "z/" + r["cluster"])
        for doc in r["clusters"]:
            if doc in files.get(r["panel"], {}):
                join(key, "d/" + files[r["panel"]][doc])
        lookup[r["panel"], r["id"]] = key
    return {k: root(v) for k, v in lookup.items()}


def main():
    cc = clusters()
    rows = study.read(OUT / "source-rows.json")
    groups = {"all six": rows, "standalone": [r for r in rows if r["panel"] in ("U1", "U2")]}
    report = []
    for name, group in groups.items():
        valid = [r for r in group if r["arms"]["actual"]["complete"] is not None]
        for arm in ARMS[1:]:
            changes = [
                dict(
                    cluster=cc[r["panel"], r["id"]],
                    delta=int(r["arms"]["actual"]["complete"]) - int(r["arms"][arm]["complete"]),
                )
                for r in valid
            ]
            report.append(
                dict(
                    group=name,
                    arm=arm,
                    n=len(changes),
                    connectedSourceComponents=len(set(z["cluster"] for z in changes)),
                    priorPerPanelComponents=len(set(r["cluster"] for r in valid)),
                    sourceCluster95=intervals(changes),
                )
            )
    study.write_once(OUT / "cross-panel-source-intervals.json", report)
    print([r for r in report if r["arm"] == "fileTitleBody"])


if __name__ == "__main__":
    main()
