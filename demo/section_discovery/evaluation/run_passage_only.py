"""Supplement the hard accuracy study with a true passage-search-only MCP control."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import run_hard as hard
from mcp_client import LibraryClient
from quota_cli import MODEL, check_login, clean_env, digest, encode, load, save
from run_pilot import ANSWER, BASE, REPO, slug
from score_pilot import verification_receipts

from fli_demo.section_discovery import Library
from fli_demo.section_mcp import Server, serve

STRICT = "passage_only"
REFERENCE_ARMS = {"passages": "passages_with_read", "headings": "headings_with_read"}


def server(corpus):
    rpc = Server(Library(corpus, "passages", None))
    _, properties, required = rpc.tools["search_passages"]
    rpc.tools = {
        "search_passages": (
            "Search all documents for original source passages. Use the returned citation for supported facts.",
            properties,
            required,
        )
    }
    return rpc


class SearchClient(LibraryClient):
    def __init__(self, corpus):
        self.proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--serve", str(corpus)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=REPO,
            env=clean_env(),
            text=True,
            bufsize=1,
        )
        self.sequence = 0
        try:
            r = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fli-passage-only", "version": "1"},
                },
            )
            if r["protocolVersion"] != "2025-06-18":
                raise RuntimeError("Unexpected MCP protocol")
            self.send({"method": "notifications/initialized"})
            self.tools = self.request("tools/list", {})["tools"]
            assert [t["name"] for t in self.tools] == ["search_passages"]
        except Exception:
            self.close()
            raise


class SearchPilot(hard.GuardedPilot):
    def client(self, arm):
        assert arm == "passages"
        if not hasattr(self.local, "client"):
            self.local.client = SearchClient(self.corpus)
            with self.client_lock:
                self.all_clients.append(self.local.client)
        return self.local.client

    def model(self, prompt, schema, folder):
        if folder.parent.parent == self.work / "decisions":
            # The two action instructions specific to a section reference cannot be acted on in this interface.
            prompt = prompt.replace(
                "Read using an exact returned reference. You can search using a more specific phrase.",
                "You can search using a more specific phrase.",
                1,
            )
        return super().model(prompt, schema, folder)


def verify_controls(run, jobs, main_work):
    counted = 0
    for j in jobs:
        key = slug(j)
        item = load(run.work / "answers" / f"{key}.json")
        primary = load(main_work / "answers" / f"{key}.json")
        a, b = item["observations"][0], primary["observations"][0]
        assert a["arguments"] == b["arguments"] and a["result"] == b["result"]
        assert all(o["name"] == "search_passages" for o in item["observations"])
        for i in range(len(item["decisions"])):
            folder = run.work / "decisions" / key / str(i)
            text = (folder / "input.txt").read_text()
            intro, data = text.rsplit("\n", 1)
            assert intro == ANSWER.replace("Read using an exact returned reference. ", "")
            history = json.loads(data)
            tools = [r["name"] for r in history["tools"]]
            assert tools == (["search_passages"] if i < 3 else [])
            assert "read_source" not in text and "find_sections" not in text
            assert load(folder / "schema.json")["properties"]["action"]["enum"] == ["answer", *tools]
            assert history["remainingFollowupCalls"] == 3 - i and len(history["observations"]) == i + 1
            assert history["observations"] == [
                {k: v for k, v in o.items() if k != "seconds"} for o in item["observations"][: i + 1]
            ]
            counted += 1
    return {"openingPacketMatchesPrimary": len(jobs), "decisionPromptsAndActionSchemasChecked": counted}


def publish(run, args, jobs, hashes, checks):
    main = load(args.primary)
    assert main["frozenInputs"] == load(args.main_work / "freeze.json")
    assert main["questions"] == run.questions and len(main["trials"]) == 144
    trials = [{**hard.checked_trial(run, j), "arm": STRICT} for j in sorted(jobs)]
    others = [{**r, "arm": REFERENCE_ARMS[r["arm"]]} for r in main["trials"] if r["arm"] in REFERENCE_ARMS]
    assert len(others) == 96
    arms = [STRICT, *REFERENCE_ARMS.values()]
    paired = hard.comparison([*trials, *others], arms, run.questions_by_id)
    per_repeat = {}
    strict_by_repeat = {(r["id"], r["repeat"]): r["pass"] for r in trials}
    for arm in REFERENCE_ARMS.values():
        outcomes = {"bothPass": 0, "bothFail": 0, "strictOnlyPass": 0, "referenceOnlyPass": 0}
        for row in others:
            if row["arm"] == arm:
                key = strict_by_repeat[row["id"], row["repeat"]], row["pass"]
                name = {
                    (True, True): "bothPass",
                    (False, False): "bothFail",
                    (True, False): "strictOnlyPass",
                    (False, True): "referenceOnlyPass",
                }[key]
                outcomes[name] += 1
        per_repeat[arm] = outcomes
    misses = {r["id"] for r in trials if not r["pass"]}
    oracle = [o for o in main["sourceOnlyDiagnostics"] if o["id"] in misses]
    polls = sorted((run.work / "quota").glob("*.json"))
    result = {
        "study": "Supplementary literal passage-only run against previously frozen main responses",
        "date": "2026-12-03",
        "model": MODEL,
        "reasoning": "medium",
        "modelProvider": "ChatGPT-authenticated Codex",
        "azureSpendUSD": 0,
        "scope": (
            "Two fresh runs per question. Only passage search is available. The opening query and each of up to three "
            "follow-up queries return up to three windows. Each passage retains its heading metadata. The reference "
            "arms ran earlier, so timing comparisons are descriptive."
        ),
        "frozenInputs": hashes,
        "primaryReference": {"file": args.primary.name, "sha256": digest(args.primary.read_bytes())},
        "questions": run.questions,
        "controls": checks,
        "followupBudget": 3,
        "byArm": {a: hard.by_arm([r for r in [*trials, *others] if r["arm"] == a]) for a in arms},
        "trials": trials,
        "pairedQuestionOutcomes": paired,
        "pairedRepeatOutcomes": per_repeat,
        "sourceOnlyDiagnosticsReusedFromPrimary": oracle,
        "missedQuestionIdsWithoutPriorSourceOnlyTest": sorted(misses - {o["id"] for o in oracle}),
        "providerReceipts": {label: verification_receipts(run.work / label) for label in ("decisions", "reviews")},
        "quotaGuard": {
            "polls": len(polls),
            "initial": load(polls[0]),
            "final": load(polls[-1]),
            "stopAtWindowPercent": 80,
        },
    }
    save(args.output, result)
    print(encode({a: (v["strictPasses"], v["trials"]) for a, v in result["byArm"].items()}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "all", "publish"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--main-work", type=Path, required=True)
    parser.add_argument("--primary", type=Path, default=REPO / "records/local-hard-section-accuracy-20261203.json")
    parser.add_argument("--output", type=Path, default=REPO / "records/local-hard-section-passage-only-20261203.json")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.workers <= 16 or args.work.resolve().is_relative_to(REPO):
        parser.error("Use 1–16 workers and a private directory outside the repository")
    args.corpus, args.descriptions = BASE / "hard/corpus", BASE / "hard/descriptions.json"
    evaluation = BASE / "hard/evaluation"
    args.gold, args.questions, args.manifest = (
        evaluation / "gold.json",
        evaluation / "questions.json",
        evaluation / "manifest.json",
    )
    args.protocol = evaluation / "passage-only-protocol.md"
    args.seal_extra = [Path(__file__), args.main_work / "freeze.json", evaluation / "protocol.md"]
    args.seal, args.followup_budget, args.cohort = "freeze.json", 3, STRICT
    run = SearchPilot(args)
    assert len(run.questions) == len(run.questions_by_id) == 24
    hashes = hard.seal(run, args)
    if args.stage == "freeze":
        return
    jobs = hard.make_plan(run.questions_by_id, ("passages",))
    if args.stage == "all":
        check_login()
        run.guard(True)
        run.parallel_map(run.answer, jobs)
    checks = verify_controls(run, jobs, args.main_work)
    run.gold = {q["id"]: q for q in load(run.gold_path)}
    assert set(run.gold) == set(run.questions_by_id)
    if args.stage == "all":
        run.parallel_map(run.grade, jobs)
        run.guard(True)
    publish(run, args, jobs, hashes, checks)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        serve(server(Path(sys.argv[2])))
    else:
        main()
