"""Make repeated ranges in a contiguous same-file citation explicit without changing the cited line numbers."""

import re

FIRST = re.compile(r"(?<![\w.%-])([\w.%-]+\.md):L[1-9]\d*(?:[-–]L?[1-9]\d*)?(?![\w–-])")
MORE = re.compile(r"(\s*[,;]\s*)(L[1-9]\d*(?:[-–]L?[1-9]\d*)?)(?![\w–-])")


def expand_same_file(text):
    edits = []
    for anchor in FIRST.finditer(text):
        end = anchor.end()
        while also := MORE.match(text, end):
            edits.append((also.start(2), anchor[1] + ":"))
            end = also.end()
    output = text
    for at, filename in reversed(edits):
        output = output[:at] + filename + output[at:]
    return output
