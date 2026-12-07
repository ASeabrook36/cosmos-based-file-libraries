"""Compare literal passage search and heading-guided section reads on a separate long library."""

import argparse
from pathlib import Path

import run_hard as hard
from quota_cli import check_login, encode, load
from run_passage_only import SearchPilot
from run_pilot import BASE, HERE, opaque, slug


class LongPilot(SearchPilot):
    def client(self, arm):
        if arm == "passages":
            return super().client(arm)
        return hard.GuardedPilot.client(self, arm)

    def model(self, prompt, schema, folder):
        if folder.parent.parent == self.work / "decisions" and "-headings-" in folder.parent.name:
            return hard.GuardedPilot.model(self, prompt, schema, folder)
        return super().model(prompt, schema, folder)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", type=Path, default=BASE / "hard/long")
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    args.corpus = args.study / "corpus"
    args.questions, args.gold, args.manifest = (
        args.study / "evaluation" / f"{n}.json" for n in ("questions", "gold", "manifest")
    )
    args.protocol = BASE / "hard/evaluation/long-section-protocol.md"
    args.descriptions = args.study / "unused-descriptions.json"
    args.seal_extra = [Path(__file__), HERE / "run_passage_only.py"]
    args.followup_budget, args.cohort, args.stage, args.seal = 3, "long-sections", "all", "freeze.json"
    run = LongPilot(args)
    assert len(run.questions_by_id) == 8
    hashes = hard.seal(run, args)
    check_login()
    run.guard(True)
    arms = ("passages", "headings")
    plan = hard.make_plan(run.questions_by_id, arms)
    run.parallel_map(run.answer, plan)
    for job in plan:
        raw = load(args.work / "answers" / (slug(job) + ".json"))
        if job[1] == "passages":
            assert all(a["name"] == "search_passages" for a in raw["observations"])
        client = run.client(job[1])
        for obs in raw["observations"]:
            assert client.call(obs["name"], obs["arguments"]) == obs["result"]
        for i in range(len(raw["decisions"])):
            folder = args.work / "decisions" / slug(job) / str(i)
            packet = load(folder / "schema.json")["properties"]["action"]["enum"]
            if job[1] == "passages":
                assert set(packet) <= {"answer", "search_passages"}
                prompt = (folder / "input.txt").read_text()
                assert '"name":"find_sections"' not in prompt and '"name":"read_source"' not in prompt
    for client in run.all_clients:
        client.close()
    run.all_clients.clear()
    run.gold = {q["id"]: q for q in load(args.gold)}
    run.parallel_map(run.grade, plan)
    missed = {j[0] for j in plan if not load(args.work / "reviews" / opaque(j) / "final.json")["pass"]}
    oracle = [(q, "oracle", r) for q in sorted(missed) for r in (1, 2)]
    run.parallel_map(run.oracle, oracle)
    run.parallel_map(lambda j: run.grade(j, True), oracle)
    run.guard(True)
    hard.publish(run, args, plan, arms, hashes, oracle)
    print(encode({"literalPassageSearch": True, "allToolResponsesReplayed": True}), flush=True)


if __name__ == "__main__":
    main()
