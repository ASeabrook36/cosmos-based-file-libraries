"""Apply the primary sealed review protocol to the second tier using the same packet file."""

import sys

import grade


def main():
    primary = grade.RECORDS
    secondary = primary / "sol"
    grade_file = secondary / "answer-grades.json"
    if len(grade.load(primary / "answers.json")) != 60 or len(grade.load(secondary / "answers.json")) != 60:
        raise ValueError("Both timed model tiers must finish before grading")
    common = secondary / "packets.json"
    if not common.exists():
        common.symlink_to("../packets.json")
    if common.read_bytes() != (primary / "packets.json").read_bytes():
        raise ValueError("Secondary answers must use the primary frozen packets")
    grade.RECORDS, grade.OUTPUT = secondary, grade_file
    if "--work" not in sys.argv:
        sys.argv.extend(["--work", "/private/tmp/fli-frozen-transfer-sol-grading-20261206"])
    grade.main()


if __name__ == "__main__":
    main()
