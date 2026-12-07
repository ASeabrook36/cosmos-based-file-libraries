"""Flag missing transcriptions for source-only raster checks across both intact 48-page panels."""

import unicodedata

from .audit import BASE, OUT, read, save


def norm(s):
    return "".join(k for k in unicodedata.normalize("NFKC", s).casefold() if k.isalnum())


def main():
    both = []
    for panel in ["A", "B"]:
        root = BASE / panel
        ids = read(root / "scope.json")
        for q in read(root / "gold.json"):
            body = "\n".join((root / "corpus" / ids[q["id"]]).read_text().splitlines()[1:])
            matches = [a for a in q["acceptedAnswers"] if norm(a) and norm(a) in norm(body)]
            both.append(dict(panel=panel, id=q["id"], anyNormalizedOccurrence=bool(matches), matchingAccepted=matches))
    save(
        OUT / "literal-source-check.json",
        dict(
            method="NFKC casefold, strip non-alphanumeric characters, search all accepted variants in the whole "
            "question-independent OCR body. This screening does not test relationship or establish answerability.",
            rows=both,
        ),
    )


if __name__ == "__main__":
    main()
