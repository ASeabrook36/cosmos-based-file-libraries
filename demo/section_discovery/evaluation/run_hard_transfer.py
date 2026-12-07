"""Third, independent comparison of three equal-budget original-evidence policies."""

import argparse
import subprocess
import sys
from pathlib import Path

import run_hard as hard
from mcp_client import LibraryClient
from quota_cli import check_login, clean_env, encode, load
from run_pilot import BASE, REPO, opaque, slug

ARMS = ("global_evidence", "linked_evidence", "anchored_evidence")


class AnchorClient(LibraryClient):
    def __init__(self, corpus):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "fli_demo.section_row_links_mcp", "--corpus", str(corpus), "--arm", ARMS[2]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=clean_env(),
            text=True,
            cwd=REPO,
            bufsize=1,
        )
        self.sequence = 0
        try:
            reply = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fli-hard-local-evaluation", "version": "1"},
                },
            )
            if reply["protocolVersion"] != "2025-06-18":
                raise ValueError("Unexpected MCP protocol")
            self.send({"method": "notifications/initialized"})
            self.tools = self.request("tools/list", {})["tools"]
        except Exception:
            self.close()
            raise


class TransferPilot(hard.GuardedPilot):
    def client(self, arm):
        if arm != ARMS[2]:
            return super().client(arm)
        if not hasattr(self.local, "clients"):
            self.local.clients = {}
        if arm not in self.local.clients:
            client = AnchorClient(self.corpus)
            with self.client_lock:
                self.all_clients.append(client)
            self.local.clients[arm] = client
        return self.local.clients[arm]


def verify_openings(run, plan):
    # Compare raw result payloads and source slots before publishing the score.
    packets = {}
    for job in plan:
        trace = load(run.work / "answers" / f"{slug(job)}.json")
        first, second = trace["observations"][:2]
        key = encode([first["result"], second["result"]["sections"], len(second["result"]["sources"])])
        packets.setdefault(job[0], set()).add(key)
    if any(len(options) != 1 for options in packets.values()):
        raise ValueError("The three policies did not receive matched passage, heading and source-slot openings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "answer", "grade", "all", "publish"))
    parser.add_argument("--input", type=Path, required=True, help="Frozen root containing corpus/ and evaluation/")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if args.work.resolve().is_relative_to(REPO) or not 1 <= args.workers <= 16:
        parser.error("Use an outside private work directory and 1–16 workers")
    args.corpus = args.input / "corpus"
    args.gold = args.input / "evaluation/gold.json"
    args.questions = args.input / "evaluation/questions.json"
    args.manifest = args.input / "evaluation/manifest.json"
    args.protocol = BASE / "hard/evaluation/transfer-protocol.md"
    args.descriptions = args.input / "unused.json"
    args.seal_extra = [
        Path(__file__),
        REPO / "src/fli_demo/section_row_links_mcp.py",
        BASE / "hard/evaluation/protocol.md",
    ]
    args.seal, args.cohort, args.followup_budget = "freeze.json", "transfer", 3
    hard.SCOPED.add(ARMS[2])
    run = TransferPilot(args)
    if (
        len(run.questions_by_id) != 8
        or len(run.questions) != 8
        or any(set(q) != {"id", "question"} for q in run.questions)
    ):
        parser.error("Expected eight independently authored question-only rows")
    hashes = hard.seal(run, args)
    if args.stage == "freeze":
        return
    plan = hard.make_plan(run.questions_by_id, ARMS)
    if args.stage != "publish":
        check_login()
        run.guard(True)
    if args.stage in {"all", "answer"}:
        run.parallel_map(run.answer, plan)
        if args.stage == "answer":
            return
    verify_openings(run, plan)
    run.gold = {q["id"]: q for q in load(run.gold_path)}
    assert set(run.gold) == set(run.questions_by_id)
    if args.stage != "publish":
        run.parallel_map(run.grade, plan)
        if args.stage == "grade":
            return
    missed = {job[0] for job in plan if not load(run.work / "reviews" / opaque(job) / "final.json")["pass"]}
    diagnostics = [(q, "oracle", r) for q in sorted(missed) for r in (1, 2)]
    if args.stage != "publish":
        run.parallel_map(run.oracle, diagnostics)
        run.parallel_map(lambda job: run.grade(job, True), diagnostics)
        run.guard(True)
    hard.publish(run, args, plan, ARMS, hashes, diagnostics)


if __name__ == "__main__":
    main()
