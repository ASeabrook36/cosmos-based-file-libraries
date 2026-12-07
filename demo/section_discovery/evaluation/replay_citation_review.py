"""Replay blinded citation decisions from original model events without an account or provider call."""

from contiguous_review import NOTE, prepare_union_evidence
from quota_cli import digest, encode, load
from run_pilot import GRADE, GRADE_SCHEMA, JUDGES, adjudication_flags, citations, whole_pass
from run_source_context import JUDGE, JUDGE_NOTE, configure_model
from score_pilot import verification_receipts


def replay_review(case, answer, source_rows, corpus, work, sections=None):
    packet, spanning, invalid = prepare_union_evidence(case, answer, source_rows, corpus, sections)
    directory = work / digest(encode(packet).encode())
    configure_model(JUDGE)
    verification_receipts(directory)
    allowed = citations(answer) - set(invalid)
    exempt = {c["id"] for c in case["claims"] if case["unanswerable"] and c.get("abstention")}
    ids = sorted(c["id"] for c in case["claims"])
    grades, receipts = [], []
    rejected = False
    for index, note in enumerate(JUDGES, 1):
        if index == 3 and not rejected and adjudication_flags(grades[0]) == adjudication_flags(grades[1]):
            break
        folder = directory / f"judge-{index}"
        prompt = "\n".join([note, GRADE, JUDGE_NOTE, NOTE, encode(packet)])

        def verified(path, expected):
            r = load(path / "receipt.json")
            assert r["model"] == JUDGE and r["inputHash"] == digest(expected.encode())
            assert r["schemaHash"] == digest(encode(GRADE_SCHEMA).encode())
            assert r["outputHash"] == digest((path / r["output"]).read_bytes())
            return load(path / r["output"]), r

        verdict, r = verified(folder, prompt)
        if sorted(c["id"] for c in verdict["claims"]) != ids:
            verdict, r = verified(
                directory / f"judge-{index}-ids", "Return exactly one claim record per required ID.\n" + prompt
            )
        assert sorted(c["id"] for c in verdict["claims"]) == ids
        for claim in verdict["claims"]:
            refs = set().union(*(citations(s) for s in claim["citations"]))
            approved = bool(
                claim["supported"] and claim["correct"] and refs <= allowed and (refs or claim["id"] in exempt)
            )
            rejected |= bool(claim["supported"] and not approved)
            claim["supported"] = approved
        if invalid:
            verdict["materialExtra"] = True
        grades.append(verdict)
        receipts.append({key: r[key] for key in ("inputHash", "outputHash", "schemaHash", "model", "usage", "attempt")})
    grade = grades[-1] if len(grades) == 3 else grades[0]
    out = {
        "pass": whole_pass(grade),
        "grade": grade,
        "blindVerdicts": [whole_pass(g) for g in grades],
        "adjudicated": len(grades) == 3,
        "receipts": receipts,
        "spanning": spanning,
        "invalid": invalid,
    }
    assert encode(out) == encode(load(directory / "result.json"))
    return out
