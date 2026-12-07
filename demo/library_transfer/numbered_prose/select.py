"""Select two source-disjoint whole-agreement samples without inspecting headings or rationale labels."""

import hashlib
import json
import zipfile
from pathlib import Path

from demo.library_transfer.eval import study
from demo.library_transfer.menu_replication import select as previous
from demo.library_transfer.mixed_relationships import selection_common, selection_prose

HERE = Path(__file__).resolve().parent
OUT = study.root_for("numbered-prose-transfer")
ZIP = previous.DATA / "contract-nli-original.zip"


def seed(s):
    return hashlib.sha256(("verified-original-serials-20261206/" + s).encode()).hexdigest()


def freeze():
    lock = OUT / "sources-lock.json"
    if lock.exists():
        assert all(study.filehash(study.ROOT / k) == v for k, v in study.read(lock)["files"].items())
        return
    assert study.filehash(ZIP) == previous.HASHES[ZIP.name]
    previous_selection = study.read(previous.OUT / "selection.json")["sources"]
    reserve = {v["upstream"] for v in previous_selection.values()}
    used_titles = {selection_common.title(v["title"]) for v in previous_selection.values()}
    _, _, snapshots, _ = previous.history()
    for name in previous_selection:
        f = previous.OUT / "corpus" / name
        snapshots[study.filehash(f)] = str(f.relative_to(study.ROOT))
    eligible = [d for d in previous.contracts() if d["upstream"] not in reserve]
    excluded = selection_prose.historical_bodies(eligible, {"sourceSnapshots": snapshots})
    selected = []
    used_anchors = set()
    used_urls = set()
    with zipfile.ZipFile(ZIP) as archive:
        data = json.loads(archive.read("contract-nli/train.json"))
        urls = {str(v["id"]): v.get("url") for v in data["documents"]}
        questions = {k: v["hypothesis"] for k, v in data["labels"].items()}
    files = [Path(__file__).resolve(), HERE / "protocol.md", previous.OUT / "selection-lock.json"]
    for d in sorted(eligible, key=lambda v: seed(v["upstream"])):
        title = selection_common.title(d["title"])
        spans = selection_prose.anchors(d)
        url = urls[d["upstream"].split("/")[-1]]
        if (
            d["upstream"] in excluded
            or title in used_titles
            or len(spans & used_anchors) >= 2
            or url
            and url in used_urls
        ):
            continue
        title_id = seed(d["upstream"])[:14]
        doc = "agreement-" + title_id + ".txt"
        p = OUT / "corpus" / doc
        p.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(d["parts"])
        if p.exists():
            assert p.read_bytes() == text.encode()
        else:
            p.write_bytes(text.encode())
        files.append(p)
        selected.append(
            dict(
                panel="AB"[len(selected) % 2],
                document=doc,
                upstream=d["upstream"],
                filename=d["title"],
                sourceSHA256=study.filehash(p),
                originalURL=url,
            )
        )
        used_titles.add(title)
        used_anchors.update(spans)
        if url:
            used_urls.add(url)
        if len(selected) == 64:
            break
    assert len(selected) == 64 and len(questions) == 17
    study.write_once(
        OUT / "selection.json",
        dict(
            documents=selected,
            questions=questions,
            archiveSHA256=study.filehash(ZIP),
            previousRevisions=len(snapshots),
            eligibleBeforeHistoricalBodies=len(eligible),
            matchedHistoricalBodies=sorted(excluded),
        ),
    )
    files.append(OUT / "selection.json")
    study.write_once(lock, dict(files={str(p.relative_to(study.ROOT)): study.filehash(p) for p in files}))
    print("Sealed", len(selected), "agreements and", len(questions), "original hypotheses per file", flush=True)


if __name__ == "__main__":
    freeze()
