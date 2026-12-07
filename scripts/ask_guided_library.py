"""Run the optional source-navigation suggestions with the same native prompt and tool allowance."""

import argparse
from pathlib import Path

import native_library_session

TEMPLATE = native_library_session.TEMPLATE


def run(corpus, config, model, question, folder):
    return native_library_session.run(
        corpus, config, model, question, folder, module="fli_demo.guided_library_mcp", modes=("adaptive", "guided")
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--mode", choices=("adaptive", "guided"), default="guided")
    p.add_argument("--model", choices=("gpt-6-luna", "gpt-6.2-sol"), default="gpt-6.2-sol")
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("question")
    a = p.parse_args()
    t = run(a.corpus, a.mode, a.model, a.question, a.folder)
    print(t["answer"])
    if t["attemptStatus"] != "completed" or not t["evidenceCalls"] or t["citationIssue"]:
        p.exit(1, (t["citationIssue"] or "No completed source-backed session") + "\n")


if __name__ == "__main__":
    main()
