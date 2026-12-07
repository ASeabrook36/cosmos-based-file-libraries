"""Print one actual blind trial, with its original evidence, from a sealed local study."""

import argparse

from demo.library_transfer.eval import study


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", default="bundle-dev")
    p.add_argument("--question", default="I03")
    p.add_argument("--model", choices=("luna", "sol"), default="sol")
    p.add_argument("--arms", nargs="+", default=["nearby", "bundle900"])
    p.add_argument("--evidence", action="store_true", help="Print complete original source packet for each answer")
    a = p.parse_args()
    folder = study.root_for(a.stage)
    _, qmap = study.verify_seal(folder)
    if a.question not in qmap:
        p.error("Unknown question ID for this study")
    packets = qmap[a.question]
    answers = {
        r["arm"]: r for r in study.read(folder / "answers.json") if r["tier"] == a.model and r["id"] == a.question
    }
    grades = {
        r["arm"]: r
        for r in study.read(folder / "reviews.json")["rows"]
        if r["tier"] == a.model and r["id"] == a.question
    }
    print(packets["question"])
    for arm in a.arms:
        if arm not in answers:
            p.error("Unknown reader for this question")
        record = answers[arm]
        verified = grades[arm]
        print(
            f"\n{arm} · {packets[arm]['tokens']} retrieved tokens · "
            + ("fully supported" if verified["supported"] else "incomplete or unsupported")
        )
        print(record["answer"])
        if a.evidence:
            print("\n" + packets[arm]["text"])


if __name__ == "__main__":
    main()
