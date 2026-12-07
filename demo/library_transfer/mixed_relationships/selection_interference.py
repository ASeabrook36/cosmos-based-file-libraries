"""Choose questions by original article-title collisions and a fixed ordering, without inspecting answers."""

from collections import Counter, defaultdict

import pyarrow.parquet as pq

from . import selection_common as c


def sources():
    tree = c.read(c.DATA / "nq-official-manifest.json")
    manifest = {r["rfilename"]: r for r in tree["siblings"]}
    assert tree["sha"] == "e8103d566bef4154c2c12b17c6095ec5275840cc"
    for p in sorted(c.DATA.glob("nq-official-*.parquet")):
        filekey = "default/validation-" + p.stem.rsplit("-", 1)[1] + "-of-00007.parquet"
        assert c.digest(p.read_bytes()) == manifest[filekey]["lfs"]["sha256"]
        yield p


def select():
    dst = c.OUT / "interference-selection.json"
    if dst.is_file():
        return
    groups = c.read(c.OUT / "table-selection.json")["groups"]
    hist = c.history()
    oldq = set(hist["questions"])
    oldids = set(hist["ids"])
    earlier_prose = c.read(c.OUT / "prose-selection.json")["groups"]
    targetsubjects = {c.title(z["title"]) for rs in earlier_prose.values() for z in rs}
    origins = {}
    for p, rs in groups.items():
        for t in rs:
            for link in c.read(c.DATA / "hybridqa-corpus" / (t["passageBlob"] + ".json")):
                key = c.title(link)
                assert key not in origins or origins[key] == p
                origins[key] = p
    qby = defaultdict(list)
    count = Counter()
    for file in sources():
        src = pq.ParquetFile(file)
        for i, r in enumerate(src.read(columns=["id", "document.title", "question.text"]).to_pylist()):
            key = c.title(r["document"]["title"])
            if key not in origins:
                continue
            p = origins[key]
            count[p + "/nqTitleMatchedRows"] += 1
            q = r["question"]["text"]
            uid = r["id"]
            if c.norm(q) in oldq or uid in oldids or ("nq-" + uid.replace("-", "n")) in oldids or key in targetsubjects:
                continue
            qby[p, key].append(
                dict(
                    namespace="nq-revision",
                    upstream=uid,
                    question=q,
                    title=r["document"]["title"],
                    file=file.name,
                    index=i,
                    matchingNormalizedTitle=key,
                    originalScope="supplied Wikipedia revision",
                )
            )
    for r in c.read(c.DATA / "SQuAD.json")["data"]:
        key = c.title(r["title"])
        if key in origins:
            count[origins[key] + "/squadMatchedTopics"] += 1
    assert not any("squadMatchedTopics" in k for k in count), (
        "An applicable independent SQuAD collision requires capture."
    )
    selected = {p: [] for p in "AB"}
    for (p, _), vs in sorted(qby.items()):
        selected[p].append(min(vs, key=lambda r: c.order("nq-title-question", r["upstream"])))
    c.write(
        dst,
        dict(
            criterion="Normalized title among the newly selected table destinations. Retain one previously "
            "unused, original question per distinct subject in the two cached shards, selected using its "
            "opaque ID hash. No answer, annotation, lead or retrieval result was read during selection.",
            counts=dict(count),
            groups=selected,
        ),
    )
    print({p: len(v) for p, v in selected.items()}, flush=True)


if __name__ == "__main__":
    select()
