"""Judge comparison claims after resolving individual or whole-set links to their original lines."""

import re

from demo.table_citation_lab.native import grade
from demo.table_citation_lab.native.groups.prepare import HERE, RECORD

RULE = (
    "\nA maximum, minimum, spread, or tied extreme across a named group requires citations covering the "
    "values for every member, or an explicit source statement of the extrema. A citation just to the "
    "winning row supports its value; it does not by itself show that no competitor is larger or smaller. "
    "A list of group member identities in additional metadata establishes membership but does not supply "
    "their values. A singleton only needs its own row and header. Never treat an absent member as seen."
)


if __name__ == "__main__":
    grade.HERE, grade.RECORD = HERE, RECORD
    grade.NATIVE = re.compile(r"office-set1-[a-zA-Z0-9_.-]+|office-[0-9a-f]{24}")
    grade.shared.run_answers.ARMS = ("individual", "set")
    grade.shared.RULES += RULE
    grade.main()
