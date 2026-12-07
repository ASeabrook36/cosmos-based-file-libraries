"""After freezing, check complete publisher-marked source rows against affordable actual open options."""

import itertools
import json
import re
import tarfile
from pathlib import Path

from demo.library_transfer.eval import study

from . import fixtures, prepare, service


def marks():
    selected = {q["upstreamQuestion"]: q for q in study.read(fixtures.OUT / "neutral.json")}
    refs = {q["id"]: [] for q in selected.values()}
    reasons = {q["id"]: "Publisher did not give source coordinates." for q in selected.values()}
    for fin in study.read(fixtures.ARCHIVE / fixtures.FILES[0]):
        if fin["id"] not in selected:
            continue
        q = selected[fin["id"]]
        lines = (fixtures.OUT / "corpus" / q["document"]).read_text().splitlines()
        original = fin["table_ori"]
        typed = fin["table"]
        table_lines = [
            i for i, line in enumerate(lines, 1) if line.startswith("| ") and not re.fullmatch(r"[|\s-]+", line)
        ]
        assert len(table_lines) == len(original)
        source_lines = fin["pre_text"] + fin["post_text"]
        proof = set()
        for code in fin["qa"]["gold_inds"]:
            kind, n = code.split("_")
            i = int(n)
            if kind == "text":
                literal = fixtures.norm(source_lines[i])
                matches = [n for n, line in enumerate(lines, 1) if line == literal]
                if len(matches) != 1:
                    break
                proof.add(matches[0])
            elif kind == "table":

                def key(s):
                    return "".join(re.findall(r"[a-z0-9]+", s.casefold()))

                if len(original) != len(typed) or key(original[i][0]) != key(typed[i][0]) or i == 0:
                    break
                proof.update((table_lines[0], table_lines[i]))
            else:
                break
        else:
            if proof:
                refs[q["id"]].append(sorted(proof))
                reasons[q["id"]] = "Exact original narrative or aligned native rows and column header."
                continue
        reasons[q["id"]] = "Published evidence and original grid could not be aligned unambiguously."
    with tarfile.open(fixtures.ARCHIVE / fixtures.FILES[1]) as f:
        for split in ("train", "dev"):
            for paper in json.load(f.extractfile(f"qasper-{split}-v0.3.json")).values():
                for item in paper["qas"]:
                    if item["question_id"] not in selected:
                        continue
                    q = selected[item["question_id"]]
                    lines = (fixtures.OUT / "corpus" / q["document"]).read_text().splitlines()
                    for annotation in item["answers"]:
                        a = annotation["answer"]
                        evidence = a["evidence"]
                        if a["unanswerable"] or not evidence:
                            continue
                        matched = [[n for n, line in enumerate(lines, 1) if line == fixtures.norm(e)] for e in evidence]
                        if all(len(m) == 1 for m in matched):
                            refs[q["id"]].append(sorted({m[0] for m in matched}))
                    reasons[q["id"]] = (
                        "Publisher's exact marked paragraphs."
                        if refs[q["id"]]
                        else "No complete text-only publisher evidence set maps exactly."
                    )
    return refs, reasons


class Body:
    def __init__(self, path):
        self.text = path.read_text()
        self.lines = self.text.splitlines(keepends=True)
        self.at = []
        n = 0
        for line in self.lines:
            self.at.append(n)
            n += len(line)

    def bounds(self, source):
        if "absolute_start" in source:
            a, b = source["absolute_start"], source["absolute_end"]
        else:
            a = self.at[source["start_line"] - 1] + source.get("start_char", 0)
            b = a + len(source["text"])
        assert self.text[a:b] == source["text"]
        return a, b

    def full(self, intervals, n):
        pos = self.at[n - 1]
        end = pos + len(self.lines[n - 1].rstrip())
        for a, b in sorted(intervals):
            if b <= pos:
                continue
            if a >= end or self.text[pos:a].strip():
                break
            pos = max(pos, b)
            if pos >= end:
                return True
        return not self.text[pos:end].strip()


def run():
    out = prepare.OUT
    refs, reasons = marks()
    originals = study.read(out / "packets.json")
    bank = study.read(out / "bank.json")["queries"]
    fixed = {r["id"]: r for r in study.read(study.root_for("capability-menu-passages") / "packets.json")}
    rows = []
    for q in originals:
        i = q["id"]
        doc = q["document"]
        src = Body(fixtures.OUT / "corpus" / doc)
        proofs = refs[i]
        initial = q["verified"]["sources"]

        def covers(parts, filename=doc, origin=src, accepted=proofs):
            if not accepted:
                return None
            ranges = [origin.bounds(s) for s in parts if s["document"] == filename]
            return any(all(origin.full(ranges, n) for n in p) for p in accepted)

        candidates = [(h, k, v["packet"]) for h, oo in bank[i]["hits"].items() for k, v in oo.items()]
        where = None
        for m in (0, 1, 2):
            for combo in itertools.combinations(candidates, m):
                cost = q["verified"]["tokens"] + sum(v["tokens"] for _, _, v in combo)
                if cost <= service.TOTAL and covers([*initial, *[s for _, _, v in combo for s in v["sources"]]]):
                    proposal = {"calls": m, "cost": cost, "actions": [[h, k] for h, k, _ in combo]}
                    if where is None or (m, cost) < (where["calls"], where["cost"]):
                        where = proposal
            if where:
                break
        rows.append(
            {
                "id": i,
                "document": doc,
                "family": q["genre"],
                "proofLines": proofs,
                "mapping": reasons[i],
                "openingComplete": covers(initial),
                "bestReachable": where,
                "flatComplete": covers(fixed[i]["flat"]["sources"]),
                "nearbyComplete": covers(fixed[i]["nearby"]["sources"]),
            }
        )
    summary = {}
    for family in ("all", "financial", "scientific", "fiction"):
        visible = [r for r in rows if family == "all" or r["family"] == family]
        summary[family] = {
            "n": len(visible),
            "keyed": sum(bool(r["proofLines"]) for r in visible),
            "initial": sum(bool(r["openingComplete"]) for r in visible),
            "oracle": sum(bool(r["bestReachable"]) for r in visible),
            "flat": sum(bool(r["flatComplete"]) for r in visible),
            "nearby": sum(bool(r["nearbyComplete"]) for r in visible),
        }
    result = {
        "scope": "Conservative source-coverage diagnostic. A complete mark requires every whole publisher-marked "
        "scientific paragraph or aligned financial row and column header, including every required narrative "
        "line. Some answers can be derived with fewer words. Fiction lacks exact original textual marks. "
        "This post-freeze oracle examines every allowed zero-, one- or two-action combination, and never "
        "supplies its choices to either model.",
        "sourceFreeze": study.filehash(out / "serving-freeze.json"),
        "codeSHA256": study.filehash(Path(__file__)),
        "summary": summary,
        "rows": rows,
    }
    original = out / "published-source-opportunity.json"
    if original.exists():
        # Preserve the originally sealed evaluator receipt, while verifying all inputs, marks and outcomes.
        recorded = study.read(original)
        assert result.keys() == recorded.keys()
        assert all(result[k] == recorded[k] for k in result if k != "codeSHA256")
    else:
        study.write_once(original, result)
    print(summary, flush=True)


if __name__ == "__main__":
    run()
