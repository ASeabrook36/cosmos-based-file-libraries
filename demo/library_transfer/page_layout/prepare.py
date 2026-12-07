"""Build two complete, selected-page scan libraries from the locked public DocVQA OCR selection."""

import argparse
import hashlib
import json
from pathlib import Path


def write(path, data):
    if path.exists() and path.read_bytes() != data:
        raise ValueError(f"Immutable fixture changed: {path}")
    path.write_bytes(data)


def save(path, value):
    write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def main():
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--download", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    a = c.parse_args()
    selected = json.loads((a.download / "selection.json").read_bytes())
    assert selected["revision"] == "13619c00b32b50729b6e50b4bb0aa4b355698f3f"
    assert (
        len(selected["selected"]) == 96
        and len({q["other_metadata"]["ucsf_document_id"] for q in selected["selected"]}) == 96
    )
    for j, name in enumerate(["A", "B"]):
        target = a.out / name
        corpus = target / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        gold = []
        geometry = {}
        files = {}
        scope = {}
        for q in selected["selected"][48 * j : 48 * (j + 1)]:
            qid = "V" + str(q["question_id"])
            meta = q["other_metadata"]
            raw = (a.download / (str(q["question_id"]) + ".json")).read_bytes()
            doc = meta["ucsf_document_id"] + "-p" + meta["ucsf_document_page_no"] + ".md"
            ocr = json.loads(raw)
            lines = [ln["text"].replace("\r", " ").replace("\n", " ") for ln in ocr["lines"]]
            title = doc.removesuffix(".md")
            body = ("# " + title + "\n" + "\n".join(lines) + "\n").encode()
            write(corpus / doc, body)
            rev = hashlib.sha256(body).hexdigest()
            files[doc] = {
                "title": title,
                "sourceSHA256": rev,
                "originalImage": meta["image"],
                "originalRecord": q["question_id"],
                "upstreamOCR_SHA256": hashlib.sha256(raw).hexdigest(),
                "sourceWords": sum(len(t.split()) for t in lines),
            }
            geometry[doc] = {
                "revision": rev,
                "width": ocr["width"],
                "height": ocr["height"],
                "lines": ocr["lines"],
                "sourcePage": ocr["page"],
            }
            scope[qid] = doc
            answers = list(dict.fromkeys(q["answers"]))
            gold.append(
                {
                    "id": qid,
                    "question": q["question"],
                    "genre": "scanned business and institutional documents",
                    "kind": "human-authored selected-page lookup",
                    "answer": " / ".join(answers),
                    "facts": [
                        {
                            "text": "Give the answer. The accepted original annotations are "
                            + json.dumps(answers, ensure_ascii=False)
                            + ".",
                            "evidence": [],
                        }
                    ],
                    "acceptedAnswers": answers,
                }
            )
        save(target / "gold.json", gold)
        save(target / "scope.json", scope)
        save(target / "geometry.json", geometry)
        save(
            target / "provenance.json",
            {
                "dataset": "pixparse/docvqa-single-page-questions",
                "revision": selected["revision"],
                "selectionPoolQuestions": selected["originalValidationRecords"],
                "files": files,
            },
        )
        print(name, len(files), sum(f["sourceWords"] for f in files.values()), "OCR words", flush=True)


if __name__ == "__main__":
    main()
