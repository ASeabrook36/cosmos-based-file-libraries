"""Export only the publisher's active-document handle for the secondary known-file comparison."""

from demo.library_transfer.eval import study

from . import prepare

if __name__ == "__main__":
    for panel in "AB":
        root = prepare.OUT / panel
        inputs = study.read(root / "selection.json")["inputs"]
        assert study.filehash(root / "labels.json") == inputs["labels.json"]
        scope = {v["id"]: v["document"] for v in study.read(root / "labels.json")}
        assert set(scope) == {q["id"] for q in study.read(root / "questions.json")}
        study.write_once(root / "scope.json", scope)
