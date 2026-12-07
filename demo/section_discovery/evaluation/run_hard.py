"""Blind accuracy study over a frozen unfamiliar library, using ChatGPT quota and local MCP."""

import argparse
import itertools
import json
import random
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from mcp_client import LibraryClient
from quota_cli import MODEL, check_login, clean_env, digest, encode, load, rate_limits, save
from run_pilot import (
    ANSWER,
    ARMS,
    BASE,
    HERE,
    REPO,
    Pilot,
    answer_schema,
    check_source_values,
    citations,
    delivered_span,
    opaque,
    original_rows,
    slug,
    whole_pass,
)
from score_pilot import action_row, coverage, summarize, verification_receipts

COHORTS = {"main": (ARMS, 24), "reserve": (("passages", "headings", "global_evidence", "linked_evidence"), 12)}
SCOPED = {"global_evidence", "linked_evidence"}


class CitedSectionClient(LibraryClient):
    """Start the scoped-evidence server with the same wire contract as the baseline."""

    def __init__(self, corpus, arm):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "fli_demo.section_links_mcp", "--corpus", str(corpus), "--arm", arm],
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
                raise ValueError("Unexpected protocol version")
            self.send({"method": "notifications/initialized"})
            self.tools = self.request("tools/list", {})["tools"]
        except Exception:
            self.close()
            raise


class GuardedPilot(Pilot):
    def __init__(self, args):
        super().__init__(args)
        self.quota_lock = threading.Lock()
        self.usage_checks = 0
        self.next_check = 0.0
        self.paused = False
        self.followups = args.followup_budget

    def guard(self, force=False):
        with self.quota_lock:
            if self.paused:
                raise RuntimeError("Included allowance guard stopped new work")
            if force or self.usage_checks >= 24 or time.monotonic() >= self.next_check:
                try:
                    limits = rate_limits()
                    save(self.work / "quota" / f"{time.time_ns()}.json", limits)
                    windows = [v for v in (limits.get("primary"), limits.get("secondary")) if v]
                    if not windows or any(w.get("usedPercent", 100) >= 80 for w in windows):
                        raise RuntimeError("Pause before using the remaining included allowance; contact the user.")
                except Exception:
                    self.paused = True
                    raise
                self.next_check = time.monotonic() + 50.0
                self.usage_checks = 0
            self.usage_checks += 1

    def model(self, prompt, schema, folder):
        if self.followups == 1 and folder.parent.parent == self.work / "decisions":
            # Only the conditional one-follow-up stress test changes the opening allowance and final tool list.
            prefix, raw = prompt.rsplit("\n", 1)
            assert prefix == ANSWER
            history = json.loads(raw)
            remaining = 1 - int(folder.name)
            assert remaining >= 0
            history["remainingFollowupCalls"] = remaining
            if remaining == 0:
                history["tools"] = []
                schema = answer_schema([])
            prompt = ANSWER + "\n" + encode(history)
        if not (folder / "receipt.json").exists():
            self.guard()
        value, receipt = super().model(prompt, schema, folder)
        if folder.name.startswith("judge-"):
            prefix, encoded = prompt.rsplit("\n", 1)
            required = sorted(c["id"] for c in json.loads(encoded)["claims"])
            if sorted(c["id"] for c in value["claims"]) != required:
                # Keep the malformed receipt and repeat the blind review only on an incomplete claim-ID list.
                instruction = "Return one and only one claim record for each required fact ID."
                repair = folder.with_name(folder.name + "-format-retry")
                if not (repair / "receipt.json").exists():
                    self.guard()
                return super().model(prefix + "\n" + instruction + "\n" + encoded, schema, repair)
        return value, receipt

    def client(self, arm):
        if arm not in SCOPED:
            return super().client(arm)
        if not hasattr(self.local, "clients"):
            self.local.clients = {}
        if arm not in self.local.clients:
            client = CitedSectionClient(self.corpus, arm)
            with self.client_lock:
                self.all_clients.append(client)
            self.local.clients[arm] = client
        return self.local.clients[arm]


def seal(run, args):
    documents = {p.name: digest(p.read_bytes()) for p in run.corpus.glob("*.md")}
    manifest = load(args.manifest)
    if (
        not documents
        or documents != manifest["documents"]
        or digest(run.questions_path.read_bytes()) != manifest["questionsSHA256"]
        or digest(run.gold_path.read_bytes()) != manifest["goldSHA256"]
    ):
        raise ValueError("Authored intake manifest differs from the study materials")
    files = list(run.corpus.glob("*.md")) + [
        run.questions_path,
        run.gold_path,
        args.manifest,
        args.protocol,
        Path(__file__),
        HERE / "run_pilot.py",
        HERE / "mcp_client.py",
        HERE / "quota_cli.py",
        HERE / "score_pilot.py",
        REPO / "src/fli_demo/section_discovery.py",
        REPO / "src/fli_demo/section_mcp.py",
        REPO / "src/fli/structure_lab.py",
        REPO / "src/fli/chunking.py",
        REPO / "src/fli/extraction.py",
    ]
    if args.cohort == "main":
        receipt = load(args.generation_receipt)
        if (
            receipt["authentication"] != "ChatGPT"
            or receipt["incrementalAzureSpendUSD"] != 0
            or receipt["outputSHA256"] != digest(run.descriptions.read_bytes())
            or set(receipt["documents"]) != set(documents)
        ):
            raise ValueError("Description-generation receipts do not bind this source collection")
        files += [run.descriptions, args.generation_receipt, REPO / "scripts/section_discovery_descriptions.py"]
    else:
        files += [REPO / "src/fli_demo/section_links_mcp.py"]
    files += args.seal_extra
    hashes = {}
    for path in files:
        path = path.resolve()
        key = str(path.relative_to(REPO)) if path.is_relative_to(REPO) else f"inputs/{path.name}"
        if key in hashes:
            raise ValueError(f"Ambiguous source identifier in freeze: {key}")
        hashes[key] = digest(path.read_bytes())
    hashes["configuration"] = digest(encode({"cohort": args.cohort, "followupBudget": run.followups}).encode())
    expected = run.work / "freeze.json"
    if expected.exists():
        if load(expected) != hashes:
            raise RuntimeError("Frozen source or protocol changed after intake")
    elif args.stage in {"all", "freeze"}:
        save(expected, hashes)
    else:
        raise RuntimeError("Study requires a freeze before answering")
    return hashes


def make_plan(questions, arms):
    plan = list(itertools.product(sorted(questions), arms, (1, 2)))
    random.Random(21212026).shuffle(plan)
    return plan


def checked_trial(run, job):
    q, arm, repeat = job
    item = load(run.work / "answers" / f"{slug(job)}.json")
    assert (item["id"], item["arm"], item["repeat"]) == job and item["question"] == run.questions_by_id[q]
    opened = 1 if arm == "passages" else 2
    observed = item["observations"]
    assert observed[0]["name"] == "search_passages" and observed[0]["arguments"] == {"query": item["question"]}
    assert len(observed[0]["result"]["sources"]) <= 3
    assert opened <= len(observed) <= opened + run.followups
    if opened == 2:
        assert observed[1]["name"] == "find_sections" and observed[1]["arguments"] == observed[0]["arguments"]
    for o in observed:
        if o["name"] == "find_sections":
            assert len(o["result"].get("sections", [])) <= 3
            assert len(o["result"].get("sources", [])) <= (2 if arm in SCOPED else 0)
    rows = list(original_rows(item))
    check_source_values(rows, run.corpus)
    folder = run.work / "reviews" / opaque(job)
    final = load(folder / "final.json")
    grade = final["grade"]
    assert final["pass"] == whole_pass(grade)
    assert not final["pass"] or (item["status"] == "answer" and item["answer"].strip())
    invalid = [str(c) for c in sorted(citations(item["answer"])) if not delivered_span(c, rows)]
    assert not invalid or not final["pass"]
    reviews = [load(f) for f in sorted(folder.glob("grade-*.json"))]
    assert len(reviews) == 2 + int(final["adjudicated"])
    actions = [action_row(o) for o in observed]
    for action, ob in zip(actions, observed, strict=True):
        action["responseSHA256"] = digest(encode(ob["result"]).encode())
    model_calls = []
    for n, receipt in enumerate(item["decisions"]):
        dirpath = run.work / "decisions" / slug(job) / str(n)
        events = (dirpath / f"events-{receipt['attempt']}.jsonl").read_text()
        model_calls.append(
            {
                "usage": receipt["usage"],
                "seconds": receipt["seconds"],
                "attempts": receipt["attempt"],
                "httpsFallback": "Falling back from WebSockets to HTTPS transport" in events,
            }
        )
    assert len(model_calls) == len(actions) - opened + 1
    return {
        **{
            k: item[k]
            for k in (
                "id",
                "arm",
                "repeat",
                "answer",
                "status",
                "wallSeconds",
                "modelSeconds",
                "mcpSeconds",
                "usage",
                "reconstructedActiveTime",
            )
        },
        "category": run.gold[q]["category"],
        "decisions": len(model_calls),
        "modelCalls": model_calls,
        "sourceTokens": sum(a["sourceTokens"] for a in actions),
        "followupCalls": len(actions) - opened,
        "pass": final["pass"],
        "claims": grade["claims"],
        "gradeReason": grade["reason"],
        "materialExtra": grade["materialExtra"],
        "adjudicated": final["adjudicated"],
        "blindReviews": [
            {
                "wholePass": whole_pass(g),
                **{k: g[k] for k in ("claims", "reason", "materialExtra", "invalidSupport", "invalidAnswerCitations")},
            }
            for g in reviews
        ],
        "invalidCitations": invalid,
        "actions": actions,
        "coverage": coverage(item, run.gold[q], arm),
    }


def comparison(rows, arms, questions):
    result = {}
    for a, b in itertools.combinations(arms, 2):
        counts = Counter()
        all_questions = {}
        for q in questions:
            scores = {k: [r["pass"] for r in rows if r["id"] == q and r["arm"] == k] for k in (a, b)}
            a_pass, b_pass = sum(scores[a]), sum(scores[b])
            counts["tie" if a_pass == b_pass else (a if a_pass > b_pass else b)] += 1
            all_questions[q] = [a_pass, b_pass]
        result[f"{a}_versus_{b}"] = {"questions": all_questions, "greaterRepeatPassCount": dict(counts)}
    return result


def by_arm(rows):
    summary = summarize(rows)
    decisions = {}
    for r in rows:
        reads = [a for a in r["actions"] if a["name"] == "read_source"]
        if any(a.get("complete_section") for a in reads):
            choice = "openedWholeSection"
        elif any(a["sources"] for a in reads):
            choice = "readPartOfSection"
        elif reads:
            choice = "unsuccessfulSectionRead"
        elif r["followupCalls"]:
            choice = "searchedFurtherWithoutSectionRead"
        else:
            choice = "answeredFromOpening"
        cell = decisions.setdefault(choice, {"trials": 0, "strictPasses": 0})
        cell["trials"] += 1
        cell["strictPasses"] += int(r["pass"])
    summary["readingDecisions"] = decisions
    uninterrupted = [
        r["wallSeconds"] for r in rows if all(not c["httpsFallback"] and c["attempts"] == 1 for c in r["modelCalls"])
    ]
    summary["transportSensitivity"] = {
        "trialsWithoutHTTPSFallbackOrRetry": len(uninterrupted),
        "medianSecondsOnThoseTrials": round(statistics.median(uninterrupted), 2) if uninterrupted else None,
        "p95SecondsOnThoseTrials": round(statistics.quantiles(uninterrupted, n=20, method="inclusive")[18], 2)
        if len(uninterrupted) > 1
        else None,
        "trialsWithReconstructedActiveTime": sum(r["reconstructedActiveTime"] for r in rows),
    }
    return summary


def publish(run, args, plan, arms, hashes, diagnostics):
    trials = [checked_trial(run, j) for j in sorted(plan)]
    assert len(trials) == len(arms) * 2 * len(run.questions)
    for q in run.questions:
        rows = [r for r in trials if r["id"] == q["id"]]
        assert len({r["actions"][0]["responseSHA256"] for r in rows}) == 1
        if args.cohort == "reserve":
            candidates = [r for r in rows if r["arm"] != "passages"]
            assert len({encode(r["actions"][1]["sections"]) for r in candidates}) == 1
            with_source = [r for r in candidates if r["arm"] in SCOPED]
            assert len({len(r["actions"][1]["sources"]) for r in with_source}) == 1
    oracle = []
    for j in diagnostics:
        name = slug(j)
        raw = load(run.work / "oracle" / f"{name}.json")
        check_source_values(original_rows(raw), run.corpus)
        verdict = load(run.work / "oracle-reviews" / opaque(j) / "final.json")
        oracle.append(
            {
                "id": j[0],
                "repeat": j[2],
                "answer": raw["answer"],
                "usage": raw["usage"],
                "citationsSupplied": [x["citation"] for x in original_rows(raw)],
                "pass": verdict["pass"],
                "adjudicated": verdict["adjudicated"],
                "grade": verdict["grade"],
            }
        )
    qpaths = sorted((run.work / "quota").glob("*.json"))
    report = {
        "study": f"Unfamiliar competing rules and revisions ({args.cohort})",
        "date": "2026-12-03",
        "model": MODEL,
        "reasoning": "medium",
        "followupBudget": run.followups,
        "modelProvider": "ChatGPT-authenticated Codex",
        "azureSpendUSD": 0,
        "frozenInputs": hashes,
        "manifest": load(args.manifest),
        "questions": run.questions,
        "byArm": {a: by_arm([r for r in trials if r["arm"] == a]) for a in arms},
        "trials": trials,
        "allOpeningPassageRanksIdentical": True,
        "allOpeningPassagePayloadsIdentical": True,
        "pairedQuestionOutcomes": comparison(trials, arms, run.questions_by_id),
        "sourceOnlyDiagnostics": oracle,
        "quotaGuard": {
            "stopAtWindowPercent": 80,
            "polls": len(qpaths),
            "initial": load(qpaths[0]),
            "final": load(qpaths[-1]),
        },
        "providerReceipts": {
            n: verification_receipts(run.work / n)
            for n in ("decisions", "reviews", "oracle-decisions", "oracle-reviews")
        },
        "scope": "Scores measure the two capped Codex answer traces per question and condition. Local lexical "
        "ranking, SDK and CLI overhead, concurrent host timing. Source-only reads include original lines "
        "for all annotated facts, never the desired answers. Targeted resampling by question is descriptive.",
    }
    if args.cohort == "main":
        report["descriptionSetup"] = load(args.generation_receipt)
    save(args.output, report)
    print(encode({a: (s["strictPasses"], s["trials"]) for a, s in report["byArm"].items()}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "all", "answer", "grade", "diagnose", "publish"))
    parser.add_argument("--cohort", choices=COHORTS, default="main")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, default=BASE / "hard/corpus")
    parser.add_argument("--questions", type=Path, default=BASE / "hard/evaluation/questions.json")
    parser.add_argument("--gold", type=Path, default=BASE / "hard/evaluation/gold.json")
    parser.add_argument("--manifest", type=Path, default=BASE / "hard/evaluation/manifest.json")
    parser.add_argument("--descriptions", type=Path, default=BASE / "hard/descriptions.json")
    parser.add_argument(
        "--generation-receipt", type=Path, default=Path("/private/tmp/fli-hard-discovery/descriptions/generation.json")
    )
    parser.add_argument("--protocol", type=Path, default=BASE / "hard/evaluation/protocol.md")
    parser.add_argument("--seal-extra", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--followup-budget", type=int, choices=(1, 3), default=3)
    parser.set_defaults(seal="freeze.json")
    args = parser.parse_args()
    if args.followup_budget == 1 and args.cohort != "main":
        parser.error("The one-follow-up stress condition is defined for primary questions only")
    arms, num_questions = COHORTS[args.cohort]
    if not 1 <= args.workers <= 16 or args.work.resolve().is_relative_to(REPO):
        parser.error("Use 1-16 workers and a private working directory outside the repository")
    run = GuardedPilot(args)
    if (
        len(run.questions_by_id) != num_questions
        or len(run.questions) != num_questions
        or any(set(q) != {"id", "question"} for q in run.questions)
    ):
        parser.error(f"Expected {num_questions} independently frozen question-only rows")
    hashes = seal(run, args)
    if args.stage == "freeze":
        return
    plan = make_plan(run.questions_by_id, arms)
    if args.stage != "publish":
        check_login()
        run.guard(True)
        if args.stage in {"all", "answer"}:
            run.parallel_map(run.answer, plan)
    if args.stage not in {"answer", "freeze"}:
        run.gold = {q["id"]: q for q in load(run.gold_path)}
        assert set(run.gold) == set(run.questions_by_id)
        if args.stage in {"grade", "all"}:
            run.parallel_map(run.grade, plan)
        if args.stage in {"all", "diagnose", "publish"}:
            missed = {
                q for q, a, r in plan if not load(run.work / "reviews" / opaque((q, a, r)) / "final.json")["pass"]
            }
            diagnostics = [(q, "oracle", r) for q in sorted(missed) for r in (1, 2)]
            if args.stage != "publish":
                run.parallel_map(run.oracle, diagnostics)
                run.parallel_map(lambda j: run.grade(j, True), diagnostics)
                run.guard(True)
            if args.stage in {"publish", "all"}:
                publish(run, args, plan, arms, hashes, diagnostics)


if __name__ == "__main__":
    main()
