"""Verify frozen IANA source views and expected numeric answers against the three pinned publisher archives."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
REGIONS = ["africa", "antarctica", "asia", "australasia", "europe", "northamerica", "southamerica"]
MEMBERS = [*REGIONS, "etcetera", "factory", "backward"]


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def table(cells):
    return "| " + " | ".join(t.replace("|", r"\|") for t in cells) + " |"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def verify(archive_dir):
    sources = read(HERE / "sources.json")
    check(shutil.which("zic") is not None, "Install a local zic compiler for the independent date validation")
    member_cache = {}
    for name, meta in sources["releaseArchives"].items():
        raw = archive_dir / name
        check(sha(raw.read_bytes()) == meta["sha256"], name + " has a different archive digest")
        rel = name.split("2026")[1].split(".")[0]
        version = "2026" + rel
        with tarfile.open(raw) as tar:
            names = (
                set(MEMBERS + ["zone1970.tab", "NEWS", "version", "LICENSE"])
                if name.startswith("tzdata")
                else {"zic.8.txt"}
            )
            for member in names:
                m = tar.getmember(member)
                check(m.isfile() and m.size < 10_000_000, "Unexpected archive member")
                member_cache[(version, member)] = tar.extractfile(m).read()
    for key, h in sources["membersSHA256"].items():
        v, n = key.split("/", 1)
        check(sha(member_cache[v, n]) == h, key + " has a different source member digest")
    index = read(HERE / "line-map.json")
    docmap = read(STUDY / "evaluation/manifest.json")["documents"]
    check(set(index) == set(docmap), "Document inventory differs")
    frequencies = {}
    for file, x in index.items():
        frozen = (STUDY / "corpus" / file).read_bytes()
        check(sha(frozen) == docmap[file], file + " changed")
        v, n = x["release"], x["member"]
        original = member_cache[v, n].decode().splitlines()
        display = frozen.decode().splitlines()
        check(len(display) == len(x["lines"]), "Missing coordinate")
        groups = {}
        owner = None
        if n in REGIONS:
            for no, line in enumerate(original, 1):
                f = line.split("#")[0].strip().split()
                if not f:
                    continue
                if f[0] == "Rule":
                    owner = None
                    groups[no] = ("Rule", f[1], f[1:])
                elif f[0] == "Zone":
                    owner = f[1]
                    groups[no] = ("Zone", owner, [f[1], *f[2:5], " ".join(f[5:])])
                elif f[0] == "Link":
                    owner = None
                elif owner and line[0].isspace():
                    groups[no] = ("Zone", owner, ["", *f[:3], " ".join(f[3:])])
        for i, (printed, coord) in enumerate(zip(display, x["lines"], strict=True), 1):
            typ = coord["type"]
            frequencies[typ] = frequencies.get(typ, 0) + 1
            if "start" in coord:
                a, b = coord["start"], coord["end"]
                check(1 <= a <= b <= len(original), file + " upstream coordinates")
                line = original[a - 1]
            else:
                a = 0
                line = ""
            if typ == "layout":
                check(not printed or all(c in "| -" for c in printed), file + " layout")
                continue
            if typ == "release-and-member":
                check(
                    printed.startswith(
                        "# IANA Time Zone Database "
                        + v
                        + " — "
                        + ("zic input field definitions" if n == "zic.8.txt" else n)
                    ),
                    file + " title",
                )
                continue
            if typ == "native-group":
                k, key, c = groups[a]
                check(printed == "## " + k + " " + key, file + " group")
                continue
            if typ == "source-heading":
                check(printed.lstrip("#").strip() == line.lstrip("#").strip(), file + " authored heading")
                continue
            if typ == "original-prose":
                if n == "zone1970.tab":
                    expected = line.removeprefix("#").removeprefix(" ")
                elif n == "zic.8.txt":
                    expected = line.strip()
                else:
                    expected = line.strip()
                if n == "zic.8.txt" and printed.startswith("## "):
                    printed = printed[3:]
                check(printed == expected, f"{file}:{i} original prose")
                continue
            if typ == "column-header":
                if n == "zone1970.tab":
                    fields = original[b - 1].lstrip("#").split("\t")
                    fields[0] = line.lstrip("#").strip() + fields[0]
                else:
                    fields = line.lstrip("#").split()
                    kind = fields.pop(0)
                    fields = fields[: {"Rule": 9, "Zone": 5, "Link": 2}[kind]]
                check(printed == table(fields), f"{file}:{i} header")
                continue
            check(typ == "record", file + " unknown row type")
            if n in REGIONS:
                kind, key, fields = groups[a]
            elif n == "backward":
                _, target, key = line.split("#")[0].split()
                kind = "Link"
                fields = [target, key]
            else:
                fields = line.split("\t")
                kind = "Place"
                key = fields[2]
            check((kind, key, fields) == (coord["kind"], coord["key"], coord["cells"]), f"{file}:{i} source cells")
            if n == "zone1970.tab":
                fields += [""] * (4 - len(fields))
            check(table(fields) == printed, f"{file}:{i} rendered cells")
    eval_dir = STUDY / "evaluation"
    manifest = read(eval_dir / "manifest.json")
    for n in ["questions", "gold"]:
        check(sha((eval_dir / (n + ".json")).read_bytes()) == manifest[n + "SHA256"], n + " changed")
    ranges = 0
    for q in read(eval_dir / "gold.json"):
        for claim in q["claims"]:
            for evidence in claim["evidence"]:
                lines = (STUDY / "corpus" / evidence["file"]).read_text().splitlines()
                check(
                    evidence["quote"] == "\n".join(lines[evidence["start"] - 1 : evidence["end"]]), q["id"] + " quote"
                )
                ranges += 1
    checks = read(HERE / "independent-checks.json")["checks"]
    with tempfile.TemporaryDirectory(prefix="iana-fresh-data-") as temp:
        root = Path(temp)
        for v in ["2026e", "2026f"]:
            src = root / (v + "-src")
            src.mkdir()
            dest = root / v
            dest.mkdir()
            check(member_cache[v, "version"].decode().strip() == v, v + " source version")
            for m in MEMBERS:
                (src / m).write_bytes(member_cache[v, m])
            subprocess.run(["zic", "-b", "fat", "-d", str(dest), *MEMBERS], cwd=src, check=True, capture_output=True)
            for test in [c for c in checks if c["release"] == v]:
                z = test["zone"]
                if "UTC" in test:
                    utc = datetime.fromisoformat(test["UTC"].replace("Z", "+00:00"))
                    with (dest / z).open("rb") as f:
                        tz = ZoneInfo.from_file(f)
                    local = utc.astimezone(tz)
                    check(
                        local.isoformat(timespec="minutes") == test["local"]
                        and local.tzname() == test["abbreviation"]
                        and local.fold == test["fold"],
                        f"{v}/{z} {utc} compiled cross-check",
                    )
                elif "alias" in test:
                    check((dest / test["alias"]).read_bytes() == (dest / z).read_bytes(), f"{v}/{z} alias")
                else:
                    lines = member_cache[v, "zone1970.tab"].decode().splitlines()
                    check(
                        any(line.split("\t")[:3] == test["zone1970OriginalCells"] for line in lines), f"{v}/{z} place"
                    )
    return {
        "publisherArchiveSHA256": {k: v["sha256"] for k, v in sources["releaseArchives"].items()},
        "documents": len(index),
        "projectedLinesByType": frequencies,
        "verifiedFootnoteRanges": ranges,
        "independentCompiledAndRawChecks": len(checks),
        "zic": subprocess.run(["zic", "--version"], capture_output=True, text=True, check=True).stdout.strip(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = verify(args.archive_dir)
    report = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    print(report)
