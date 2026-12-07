"""Blind and grade the dense versus sparse native panel using the same source support rules."""

from demo.table_citation_lab.native import grade
from demo.table_citation_lab.native.sparse.prepare import HERE, RECORD

if __name__ == "__main__":
    grade.HERE, grade.RECORD = HERE, RECORD
    grade.shared.run_answers.ARMS = ("dense", "sparse")
    grade.main()
