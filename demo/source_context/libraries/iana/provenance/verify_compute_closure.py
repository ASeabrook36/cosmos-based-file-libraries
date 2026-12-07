"""Certify that every compiler dependency for the projected zones is present from the complete pinned IANA archives."""

import argparse
import hashlib
import json
import tarfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGIONS = (
    "africa",
    "antarctica",
    "asia",
    "australasia",
    "europe",
    "northamerica",
    "southamerica",
    "etcetera",
    "factory",
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_member(text):
    zone = None
    for line_number, line in enumerate(text.splitlines(), 1):
        values = line.split("#", 1)[0].split()
        if not values:
            continue
        first = values[0]
        if first == "Zone":
            zone = values[1]
            yield ("Zone", zone), line_number, [zone, *values[2:5], " ".join(values[5:])]
        elif first == "Rule":
            zone = None
            yield ("Rule", values[1]), line_number, values[1:]
        elif first == "Link":
            zone = None
            yield ("Link", values[2]), line_number, values[1:]
        elif zone and line[0].isspace():
            yield ("Zone", zone), line_number, ["", *values[:3], " ".join(values[3:])]
        else:
            raise ValueError(f"Unsupported raw tzdata directive at line {line_number}: {first}")


def make(archive_dir):
    sources = json.loads((HERE / "sources.json").read_bytes())
    mapping = json.loads((HERE / "line-map.json").read_bytes())
    cert = {
        "schema": "fli.tz-source-closure.v1",
        "lineMapSHA256": sha((HERE / "line-map.json").read_bytes()),
        "releases": {},
    }
    for edition in sorted({v["release"] for v in mapping.values()}):
        archive_name = f"tzdata{edition}.tar.gz"
        raw = (archive_dir / archive_name).read_bytes()
        if sha(raw) != sources["releaseArchives"][archive_name]["sha256"]:
            raise ValueError("Archive hash differs")
        original = defaultdict(list)
        with tarfile.open(archive_dir / archive_name) as tf:
            for member in (*REGIONS, "backward"):
                for group, n, cells in parse_member(tf.extractfile(member).read().decode()):
                    original[group].append((member, n, cells))
        observed = defaultdict(list)
        files = {}
        for name, descriptor in mapping.items():
            if descriptor["release"] != edition or descriptor["member"] not in {*REGIONS, "backward"}:
                continue
            data = (HERE.parent / "corpus" / name).read_bytes()
            files[name] = {"sha256": sha(data), "member": descriptor["member"]}
            lines = data.decode().splitlines()
            for n, r in enumerate(descriptor["lines"], 1):
                if r["type"] != "record":
                    continue
                cells = [v.strip().replace("\\|", "|") for v in lines[n - 1].strip("|").split("|")]
                if cells != r["cells"]:
                    raise ValueError("Printed/native worksheet cells differ")
                observed[r["kind"], r["key"]].append((descriptor["member"], r["start"], cells))
        for key, entries in observed.items():
            if entries != original[key]:
                raise ValueError(f"Incomplete or reordered original closure for {key}")
        zones = {key for kind, key in observed if kind == "Zone"}
        rules = {key for kind, key in observed if kind == "Rule"}
        aliases = {key: group[0][2][0] for (kind, key), group in observed.items() if kind == "Link"}
        for z in zones:
            for _, _, values in observed["Zone", z]:
                ref = values[2]
                if ref not in rules and ref != "-" and not ref.lstrip("+-").replace(":", "").isdigit():
                    raise ValueError("Missing rule group " + ref)
        if set(aliases.values()) - zones:
            raise ValueError("Missing alias target")
        cert["releases"][edition] = {
            "archiveSHA256": sha(raw),
            "files": files,
            "groups": {kind + " " + key: len(entries) for (kind, key), entries in sorted(observed.items())},
        }
    return cert


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--emit", type=Path)
    a = p.parse_args()
    v = make(a.archive_dir)
    if a.emit:
        a.emit.write_text(json.dumps(v, indent=2) + "\n")
    elif v != json.loads((HERE / "compute-sources.json").read_bytes()):
        raise SystemExit("The published certificate differs from the freshly checked dependency closure")
    else:
        print("Verified all projected zones, rules and links against both complete IANA releases.")
