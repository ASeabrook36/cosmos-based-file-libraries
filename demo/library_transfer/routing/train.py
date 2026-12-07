import argparse
import hashlib
import json
from pathlib import Path

from demo.library_transfer.routing.policy import choose, features, train


def load(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    c = argparse.ArgumentParser(description="Train the predeclared selector on the two opened pilots.")
    c.add_argument("--root", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    samples = []
    hashes = {}
    for name in ["bundle-dev", "external-a-bundle"]:
        d = a.root / name
        rows = load(d / "packets.json")
        votes = {(x["id"], x["arm"], x["tier"]): int(x["supported"]) for x in load(d / "reviews.json")["rows"]}
        for q in rows:
            target = sum(votes[q["id"], "bundle900", t] - votes[q["id"], "nearby", t] for t in ["luna", "sol"]) / 2
            samples.append((name, q, features(q["question"], q["nearby"], q["bundle900"]), target))
        hashes[name] = [sha(d / "packets.json"), sha(d / "reviews.json")]
    fitted = train([v[2] for v in samples], [v[3] for v in samples])
    crossed = {}
    for name in hashes:
        tr = [v for v in samples if v[0] != name]
        te = [v for v in samples if v[0] == name]
        model = train([v[2] for v in tr], [v[3] for v in tr])
        use = [v for v in te if choose(v[1]["question"], v[1]["nearby"], v[1]["bundle900"], model)[0] == "bundle900"]
        crossed[name] = {
            "n": len(te),
            "grouped": len(use),
            "netSupportedModelAnswers": round(2 * sum(v[3] for v in use)),
        }
    root = Path(__file__).resolve().parent
    out = {
        "model": fitted,
        "trainingInputs": hashes,
        "leavePanelOut": crossed,
        "protocolSHA256": sha(root / "protocol.md"),
        "codeSHA256": sha(root / "policy.py"),
        "trainSHA256": sha(Path(__file__)),
    }
    raw = json.dumps(out, indent=2) + "\n"
    if a.out.exists() and a.out.read_text() != raw:
        raise ValueError("Frozen router changed")
    a.out.write_text(raw)
    print("Frozen", sha(a.out), crossed)


if __name__ == "__main__":
    main()
