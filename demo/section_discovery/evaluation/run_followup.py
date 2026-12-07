"""Confirm alternate delivery of original source with the same pilot answer and grading harness."""

import argparse
import random
import subprocess
import sys
from pathlib import Path

from mcp_client import LibraryClient
from quota_cli import MODEL, check_login, clean_env, digest, encode, load, rate_limits, save
from run_pilot import BASE, HERE, REPO, Pilot
from score_pilot import checks_and_trial, summarize, verification_receipts

ARMS = ("hints", "extra_passages", "section_passages")


class FollowupClient(LibraryClient):
    def __init__(self, corpus, arm, descriptions):
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "fli_demo.section_evidence_mcp",
                "--corpus",
                str(corpus),
                "--arm",
                arm,
                "--descriptions",
                str(descriptions),
            ],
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
            confirmed = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fli-discovery-evaluation", "version": "1"},
                },
            )
            if confirmed["protocolVersion"] != "2025-06-18":
                raise RuntimeError("Unexpected MCP protocol version for follow-up")
            self.send({"method": "notifications/initialized"})
            self.tools = self.request("tools/list", {})["tools"]
        except Exception:
            self.close()
            raise


class Followup(Pilot):
    def client(self, arm):
        if not hasattr(self.local, "clients"):
            self.local.clients = {}
        if arm not in self.local.clients:
            client = FollowupClient(self.corpus, arm, self.descriptions)
            with self.client_lock:
                self.all_clients.append(client)
            self.local.clients[arm] = client
        return self.local.clients[arm]


def seal(pilot, args):
    files = [
        *(pilot.corpus.glob("*.md")),
        pilot.questions_path,
        pilot.gold_path,
        pilot.descriptions,
        args.manifest.resolve(),
        *[HERE / p for p in ("run_pilot.py", "quota_cli.py", "mcp_client.py", "run_followup.py", "protocol.md")],
        *[REPO / "src/fli_demo" / p for p in ("section_discovery.py", "section_mcp.py", "section_evidence_mcp.py")],
    ]
    if args.protocol is not None:
        files.append(args.protocol.resolve())
    hashes = {
        str(p.relative_to(REPO)) if p.is_relative_to(REPO) else p.name: digest(p.read_bytes())
        for p in sorted(set(files))
    }
    where = pilot.work / "freeze.json"
    if where.exists():
        if load(where) != hashes:
            raise ValueError("Follow-up source, reviewed descriptions, questions, rubric or protocol changed")
    elif args.stage in {"freeze", "all"}:
        save(where, hashes)
    else:
        raise ValueError("Follow-up requires an initial freeze")
    return hashes


def publish(pilot, args, plan, hashes):
    primary = [checks_and_trial(pilot.work, pilot.gold[j[0]], j) for j in sorted(plan)]
    assert len(primary) == 48
    by_arm = {a: summarize([r for r in primary if r["arm"] == a]) for a in ARMS}
    for q in pilot.questions:
        subset = [r for r in primary if r["id"] == q["id"]]
        assert len({encode(r["actions"][0]["sources"]) for r in subset}) == 1
        assert len({encode(r["actions"][1]["sections"]) for r in subset}) == 1
    for row in primary:
        for action in row["actions"]:
            if action["name"] == "find_sections":
                limit = 0 if row["arm"] == "hints" else 2
                assert len(action["sources"]) <= limit
        first = {s["citation"] for s in row["actions"][0]["sources"]}
        supplements = {s["citation"] for s in row["actions"][1]["sources"]}
        assert first.isdisjoint(supplements)
    out = {
        "study": "Independent original-source delivery follow-up",
        "date": "2026-12-03",
        "model": MODEL,
        "reasoning": "medium",
        "modelProvider": "ChatGPT-authenticated Codex",
        "azureSpendUSD": 0,
        "frozenInputs": hashes,
        "manifest": load(args.manifest),
        "questions": pilot.questions,
        "byArm": by_arm,
        "trials": primary,
        "allOpeningPassageRanksIdentical": True,
        "allOpeningSectionHintsIdentical": True,
        "providerReceipts": {k: verification_receipts(pilot.work / k) for k in ("decisions", "reviews")},
        "quotaWindows": {p.name: load(p) for p in sorted(pilot.work.glob("quota*.json"))},
        "scope": "Follow-up questions are disjoint from the primary questions. Common reviewed discovery hints, model, "
        "source budgets and choices. All arms have two opportunities per question. No source-only diagnostic "
        "is part of this follow-up.",
    }
    save(args.output, out)
    print(encode({a: s["strictPasses"] for a, s in by_arm.items()}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "all", "answer", "grade", "publish"))
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--corpus", type=Path, default=BASE / "corpus")
    parser.add_argument("--descriptions", type=Path, default=BASE / "descriptions-reviewed.json")
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--gold", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--output", type=Path, default=REPO / "records/local-section-evidence-followup-20261203.json")
    parser.add_argument("--workers", type=int, default=8)
    parser.set_defaults(seal="freeze.json")
    args = parser.parse_args()
    if not 1 <= args.workers <= 16 or args.work.resolve().is_relative_to(REPO):
        parser.error("Use 1-16 workers and keep private receipts outside the checkout")
    run = Followup(args)
    if len(run.questions) != 8 or any(set(q) != {"id", "question"} for q in run.questions):
        raise ValueError("Expected eight reserved question-only rows")
    hashes = seal(run, args)
    if args.stage == "freeze":
        return
    plan = [(q["id"], a, r) for q in run.questions for a in ARMS for r in (1, 2)]
    random.Random(104913).shuffle(plan)
    if args.stage != "publish":
        check_login()
        save(run.work / f"quota-{args.stage}-start.json", rate_limits())
    if args.stage in {"answer", "all"}:
        run.parallel_map(run.answer, plan)
    if args.stage in {"grade", "all", "publish"}:
        run.gold = {q["id"]: q for q in load(run.gold_path)}
        assert set(run.gold) == set(run.questions_by_id)
        if args.stage != "publish":
            run.parallel_map(run.grade, plan)
    if args.stage != "publish":
        save(run.work / f"quota-{args.stage}-finish.json", rate_limits())
    if args.stage in {"all", "publish"}:
        publish(run, args, plan, hashes)


if __name__ == "__main__":
    main()
