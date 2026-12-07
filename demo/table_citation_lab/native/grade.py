"""Blind both models' answers after resolving each actually bound Office citation to visible lines."""

import re
from collections import defaultdict

from demo.row_header_trial import grade as shared
from demo.table_citation_lab.native.prepare import HERE, RECORD, read, sha
from fli_demo.compact_table_citations_mcp import bound_target, render_binding

NATIVE = re.compile(r"office-[0-9a-f]{24}")


def cases():
    keyed = {q["id"]: q for q in read(HERE / "questions.json")}
    packets = {(p["id"], p["arm"]): p for p in read(RECORD / "packets.json")}
    evaluated, groups, lookup = {}, defaultdict(set), {}
    for tier in shared.run_answers.MODELS:
        rows = read(RECORD / tier / "answers.json")
        assert len(rows) == len(packets)
        for answer in rows:
            qid, arm = answer["id"], answer["arm"]
            p = packets[qid, arm]
            q = keyed[qid]
            assert answer["packetSHA256"] == sha(p["packet"].encode()) and answer["status"] == "answered"
            binding = render_binding(answer["answer"], p["targets"])
            resolved = {
                bound_target(alias, binding): ", ".join(p["resolutions"][alias]) for alias in binding["citations"]
            }
            text = NATIVE.sub(
                lambda match, refs=resolved: refs.get(match[0], "unresolved citation"), binding["canonicalAnswer"]
            )
            if binding["unresolved"]:
                for invalid in binding["unresolved"]:
                    text = re.sub(rf"(?<![\w.-]){invalid}(?![\w.-])", "unresolved citation", text)
            docs = []
            for s in p["sources"]:
                lines = s["text"].splitlines()
                assert len(lines) == s["end_line"] - s["start_line"] + 1
                docs.append(
                    {
                        "document": s["document"],
                        "section": s["heading_path"],
                        "lines": "\n".join(f"L{n} {v}" for n, v in enumerate(lines, s["start_line"])),
                    }
                )
            payload = {
                "question": p["question"],
                "referenceAnswer": " ".join(q["facts"]),
                "facts": q["facts"],
                "delivered": docs,
                "additionalDeliveredMetadata": p["metadata"],
                "candidateAnswer": text,
            }
            uid = shared.prior.idhash(payload)[:16]
            case = {"caseId": uid, **payload}
            assert uid not in evaluated or case == evaluated[uid]
            evaluated[uid] = case
            groups[qid].add(uid)
            lookup[tier, qid, arm] = (uid, list(binding["citations"]), binding["unresolved"])
    return evaluated, groups, lookup


def main():
    shared.RECORD = RECORD
    shared.RULES += (
        "\nFor a merged worksheet whose excerpts display physical Excel addresses, an unambiguous explicit "
        "worksheet cell address counts as a citation to that cell. A data-cell address alone does not establish "
        "its column's role. Its printed spanning header anchors count when they cover that cell. The range "
        "may omit intermediate header lines if the original edition's native merged labels on the cited "
        "lines fully specify the distinction requested. Answering alternative structural questions can require "
        "fewer governing labels than a complete path. A native Word or Excel row citation does not implicitly "
        "cite separate prose. A file not named is acceptable if the delivered excerpt is unambiguous."
    )
    shared.load_cases = cases
    shared.main()


if __name__ == "__main__":
    main()
