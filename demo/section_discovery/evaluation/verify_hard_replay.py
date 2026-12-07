"""Replay published hard-study actions against local MCP and verify their original evidence.

Usage: verify_hard_replay.py --scorecard FILE --corpus DIR [--descriptions FILE]
                             [--raw-run DIR] --output FILE

With --raw-run also compare each complete reply and answer to the private model
transcript. The published action hashes suffice for replay without private files.
"""

import argparse
import json
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import product
from pathlib import Path

from mcp_client import LibraryClient
from quota_cli import digest, encode, load, save
from run_hard import COHORTS, SCOPED, CitedSectionClient
from run_hard_transfer import ARMS as TRANSFER_ARMS
from run_hard_transfer import AnchorClient
from run_passage_only import STRICT, SearchClient
from run_pilot import REPO, citations, delivered_span
from verify_anchored_trace import TransferComparison

from fli_demo.section_links_mcp import LinkedLibrary
from fli_demo.section_row_links_mcp import ARM


def require(value, message):
    if not value:
        raise ValueError(message)


def hash_json(value):
    return digest(encode(value).encode())


def span_text(span):
    doc, start, end = span
    return f"{doc}:L{start}-L{end}"


def compare_source(row, docs, hashes, *, hint):
    name, start, end = row["document"], row["start_line"], row["end_line"]
    require(name in docs and 1 <= start <= end <= len(docs[name]), f"Invalid original range {name}:{start}-{end}")
    require(row["source_sha256"] == hashes[name], f"Incorrect source digest {name}")
    require(row["reference"].startswith(f"{name}@{hashes[name]}#"), f"Incorrect reference {row['reference']}")
    if hint:
        require("text" not in row and "citation" not in row, "Discovery hint is labeled as evidence")
    else:
        cite = span_text((name, start, end))
        require(row["citation"] == cite, f"Source citation disagrees with its lines: {cite}")
        require(row["text"] == "".join(docs[name][start - 1 : end]), f"Source text differs from original: {cite}")


class ReserveComparison:
    """Replay both supplemental policies on every observed selection query, including follow-ups."""

    def __init__(self, corpus, clients):
        self.clients = clients
        self.explainer = LinkedLibrary(corpus, "linked_evidence")
        self.queries = {}
        self.by_question = defaultdict(dict)
        self.uses = []

    def compare(self, query):
        if query in self.queries:
            return self.queries[query]
        args = {"query": query}
        searches = {arm: self.clients[arm].call("find_sections", args) for arm in SCOPED | {"headings"}}
        leaves = self.clients["passages"].call("search_passages", args)["sources"]
        require(all(p["sections"] == searches["headings"]["sections"] for p in searches.values()), "Hint mismatch")
        global_rows = searches["global_evidence"]["sources"]
        linked_rows = searches["linked_evidence"]["sources"]
        require(len(linked_rows) == len(global_rows) <= 2, "Supplement slot mismatch")
        opening = {s["citation"]: s for s in leaves}
        for rows in [global_rows, linked_rows]:
            ids = {s["citation"] for s in rows}
            require(len(ids) == len(rows) and ids.isdisjoint(opening), "Duplicate supplement or repeated seed")
        explained = self.explainer.extra(query)
        require([s for s, _ in explained] == linked_rows, "Selection audit differs from linked MCP")
        for target, reason in explained:
            if reason["kind"] == "global_rank":
                require(target == global_rows[reason["rank"] - 4], "Fallback differs from global rank")
                continue
            seed = opening[reason["seed_citation"]]
            require(seed["document"] != target["document"], "Link stays within seed document")
            literal = reason["literal"]
            seed_has = literal in seed["text"]
            target_has = literal in target["text"]
            if reason["kind"] == "shared_code":
                require(seed_has and target_has, "Identifier absent from link endpoints")
            elif reason["kind"].startswith("incoming_"):
                require(target_has, "Incoming reference absent from target")
            else:
                require(seed_has, "Outgoing reference absent from seed")
        control_ids = [s["citation"] for s in global_rows]
        candidates = [{"citation": s["citation"], **reason} for s, reason in explained]
        changed = set(control_ids) != {r["citation"] for r in candidates}
        result = {"global": control_ids, "linked": candidates, "changedSourceSet": changed}
        self.queries[query] = result
        return result

    def trial(self, row, packets, listed):
        question, arm, repeat = row["id"], row["arm"], row["repeat"]
        self.by_question[question].setdefault("pass", {}).setdefault(arm, {})[str(repeat)] = row["pass"]
        opening_listed = sorted(
            c for c, first in listed.items() if first is not None and first < 1 + (arm != "passages")
        )
        by_arm = self.by_question[question].setdefault("openingCompleteListedClaims", {})
        require(
            by_arm.setdefault(arm, opening_listed) == opening_listed, "Opening claim coverage changed across repeats"
        )
        if arm not in SCOPED:
            return
        cited = citations(row["answer"])
        other_sources, new_linked = [], []
        for index, (action, packet) in enumerate(zip(row["actions"], packets, strict=True)):
            if action["name"] != "find_sections" or "error" in packet:
                other_sources.extend(packet.get("sources", []))
                continue
            query = action["arguments"]["query"]
            audited = self.compare(query)
            returned = packet["sources"]
            expected = audited["global"] if arm == "global_evidence" else [s["citation"] for s in audited["linked"]]
            require([s["citation"] for s in returned] == expected, "Matched policy check differs from trial")
            if index == 1:
                self.by_question[question]["opening"] = query
            if arm == "linked_evidence":
                links = []
                for source, trace in zip(returned, audited["linked"], strict=True):
                    if source["citation"] in audited["global"]:
                        other_sources.append(source)
                        continue
                    require(trace["kind"] != "global_rank", "New target labeled global fallback")
                    new_linked.append(source)
                    links.append(
                        {
                            "citation": source["citation"],
                            "containsAnswerCitations": sorted(
                                span_text(c) for c in cited if delivered_span(c, [source])
                            ),
                        }
                    )
                self.uses.append(
                    {"id": question, "repeat": repeat, "index": index, "query": query, "newTargets": links}
                )
        if arm == "linked_evidence":
            exclusive = [c for c in cited if delivered_span(c, new_linked) and not delivered_span(c, other_sources)]
            self.by_question[question].setdefault("citationsOnlyInNewLinkedSupplements", {})[str(repeat)] = sorted(
                span_text(c) for c in exclusive
            )

    def report(self):
        kinds = Counter(trace["kind"] for x in self.queries.values() for trace in x["linked"])
        changed_trials = {(u["id"], u["repeat"]) for u in self.uses if u["newTargets"]}
        cited_trials = {
            (u["id"], u["repeat"])
            for u in self.uses
            if any(link["containsAnswerCitations"] for link in u["newTargets"])
        }
        exclusive = sum(
            bool(cites)
            for q in self.by_question.values()
            for cites in q["citationsOnlyInNewLinkedSupplements"].values()
        )
        gained, displaced = 0, 0
        for q in self.by_question.values():
            claim_sets = q["openingCompleteListedClaims"]
            base, global_claims, linked_claims = (
                set(claim_sets[a]) for a in ("passages", "global_evidence", "linked_evidence")
            )
            require(base == set(claim_sets["headings"]), "Heading cards counted as original evidence")
            q["linkedOnlyOpeningClaims"] = sorted(linked_claims - global_claims)
            q["globalOnlyOpeningClaims"] = sorted(global_claims - linked_claims)
            gained += len(q["linkedOnlyOpeningClaims"])
            displaced += len(q["globalOnlyOpeningClaims"])
        return {
            "distinctScopedQueries": len(self.queries),
            "queriesWithDifferentSourceSet": sum(q["changedSourceSet"] for q in self.queries.values()),
            "openingQuestionsWithDifferentSourceSet": sum(
                self.queries[q["opening"]]["changedSourceSet"] for q in self.by_question.values()
            ),
            "selectionKindsByUniqueQuerySlot": dict(sorted(kinds.items())),
            "linkedTrialsOfferedNewTarget": len(changed_trials),
            "linkedTrialsCitingNewTarget": len(cited_trials),
            "linkedTrialsWithCitationOnlyInNewTargets": exclusive,
            "listedOpeningClaimsGainedVersusGlobal": gained,
            "listedOpeningClaimsDisplacedVersusGlobal": displaced,
            "questions": dict(sorted(self.by_question.items())),
            "selectionsByQuery": self.queries,
            "linkedUses": self.uses,
            "interpretation": "New targets are absent from the global supplement at the same query. An exclusive "
            "citation is contained in one of those targets and in no other original row delivered to that answer. "
            "These counts measure observational access to citable text.",
        }


def diagnostic_sources(report, docs, hashes, raw_run):
    questions_with_failures = {r["id"] for r in report["trials"] if not r["pass"]}
    remaining = set(product(questions_with_failures, (1, 2)))
    rows, valid_citations, invalid_citations = 0, 0, {}
    for trial in report["sourceOnlyDiagnostics"]:
        q, repeat = trial["id"], trial["repeat"]
        remaining.remove((q, repeat))
        name = f"{q}-oracle-{repeat}"
        originals = []
        for cite in trial["citationsSupplied"]:
            (span,) = citations(cite)
            file, start, end = span
            require(cite == span_text(span) and 1 <= start <= end <= len(docs[file]), f"Diagnostic range: {cite}")
            originals.append(
                {
                    "document": file,
                    "source_sha256": hashes[file],
                    "start_line": start,
                    "end_line": end,
                    "citation": cite,
                    "text": "\n".join(x.rstrip("\r\n") for x in docs[file][start - 1 : end]),
                }
            )
        if raw_run:
            raw = load(raw_run / "oracle" / f"{name}.json")
            require(raw["answer"] == trial["answer"], f"Diagnostic answer differs from private transcript: {name}")
            require(originals == raw["observations"][0]["result"]["sources"], f"Diagnostic original text: {name}")
            prompt, output = decision_io(raw_run / "oracle-decisions" / name, raw["decisions"][0])
            require(
                prompt["originalSources"] == originals and output["answer"] == raw["answer"], f"Oracle input: {name}"
            )
        cited = citations(trial["answer"])
        bad = {c for c in cited if not delivered_span(c, originals)}
        require(not bad or not trial["pass"], f"Passed diagnostic with undelivered citation: {name}")
        rows += len(originals)
        valid_citations += len(cited - bad)
        if bad:
            invalid_citations[name] = sorted(map(span_text, bad))
    require(not remaining, "Missing source-only diagnostic")
    return {
        "answers": len(report["sourceOnlyDiagnostics"]),
        "originalRows": rows,
        "validDeliveredAnswerCitations": valid_citations,
        "undeliveredCitationsByTrial": invalid_citations,
    }


def listed_evidence(row, claims, packets):
    """First action whose accumulated original lines jointly cover every listed region for a claim."""
    needed = {
        claim["id"]: {(r["file"], line) for r in claim["evidence"] for line in range(r["start"], r["end"] + 1)}
        for claim in claims
        if not claim.get("abstention")
    }
    seen, first = set(), dict.fromkeys(needed)
    for index, packet in enumerate(packets):
        for s in packet.get("sources", []):
            seen.update((s["document"], line) for line in range(s["start_line"], s["end_line"] + 1))
        for key, lines in needed.items():
            if first[key] is None and lines <= seen:
                first[key] = index
    published = {
        key: value["listedSourceFirstDelivered"]["index"] if value["listedSourceFirstDelivered"] else None
        for key, value in row["coverage"].items()
    }
    require(first == published, f"First evidence delivery differs: {row['id']}/{row['arm']}/{row['repeat']}")
    return first


def decision_io(directory, receipt):
    prompt = (directory / "input.txt").read_bytes()
    output = (directory / receipt["output"]).read_bytes()
    require(digest(prompt) == receipt["inputHash"] and digest(output) == receipt["outputHash"], f"Receipt: {directory}")
    return json.loads(prompt.decode().rsplit("\n", 1)[1]), json.loads(output)


def read_evidence(row, packets, listed):
    existing, reads = [], []
    for i, (action, packet) in enumerate(zip(row["actions"], packets, strict=True)):
        sources = packet.get("sources", [])
        if action["name"] == "read_source":
            cites = citations(row["answer"])
            reads.append(
                {
                    "index": i,
                    "completeSection": packet.get("complete_section", False),
                    "originalSources": [s["citation"] for s in sources],
                    "firstDeliveredAnswerCitations": sorted(
                        span_text(c) for c in cites if delivered_span(c, sources) and not delivered_span(c, existing)
                    ),
                    "listedClaimsFirstComplete": sorted(c for c, first in listed.items() if first == i),
                }
            )
        existing.extend(sources)
    return reads


def decision_transcripts(trial, raw_run, raw, actions, packets, opening, budget, strict=False):
    receipts = raw["decisions"]
    require(len(receipts) == 1 + len(actions) - opening, f"Decisions and actions disagree: {trial}")
    visible = [
        {"name": a["name"], "arguments": a["arguments"], "result": p} for a, p in zip(actions, packets, strict=True)
    ]
    for turn, receipt in enumerate(receipts):
        directory = raw_run / "decisions" / trial / str(turn)
        prompt, output = decision_io(directory, receipt)
        if strict:
            allowed = ["search_passages"] if turn < budget else []
            require([t["name"] for t in prompt["tools"]] == allowed, "Extra tool in literal passage-only prompt")
            require(
                load(directory / "schema.json")["properties"]["action"]["enum"] == ["answer", *allowed], "Action schema"
            )
        require(
            prompt["question"] == raw["question"]
            and prompt["observations"] == visible[: opening + turn]
            and prompt["remainingFollowupCalls"] == budget - turn,
            f"Model input differs from verified MCP history: {trial}/{turn}",
        )
        if turn + 1 == len(receipts):
            require(
                output["action"] == "answer" and output["answer"].strip() == raw["answer"], f"Final answer: {trial}"
            )
        else:
            next_call = actions[opening + turn]
            require(
                output["action"] == next_call["name"]
                and all(output[k] == v for k, v in next_call["arguments"].items()),
                f"Next MCP call differs from model choice: {trial}/{turn}",
            )


def replay(args):
    report = load(args.scorecard)
    arms = {r["arm"] for r in report["trials"]}
    cohorts = {
        **COHORTS,
        "transfer": (TRANSFER_ARMS, 8),
        STRICT: ([STRICT], 24),
        "long-sections": (["passages", "headings"], 8),
    }
    cohort = next((name for name, (a, _) in cohorts.items() if set(a) == arms), None)
    require(cohort is not None, "Unknown cohort arms")
    primary_opening = {}
    if cohort == STRICT:
        source = args.scorecard.parent / Path(report["primaryReference"]["file"]).name
        require(digest(source.read_bytes()) == report["primaryReference"]["sha256"], "Primary reference mismatch")
        primary = load(source)
        require(primary["questions"] == report["questions"], "Strict passage queries changed")
        report["manifest"] = primary["manifest"]
        primary_opening = {
            (r["id"], r["repeat"]): r["actions"][0]["responseSHA256"]
            for r in primary["trials"]
            if r["arm"] == "passages"
        }
        misses = {r["id"] for r in report["trials"] if not r["pass"]}
        reused = [r for r in primary["sourceOnlyDiagnostics"] if r["id"] in misses]
        require(reused == report["sourceOnlyDiagnosticsReusedFromPrimary"], "Reused source-only diagnostic mismatch")
    for name, sha in report["frozenInputs"].items():
        if name.startswith("src/"):
            require(digest((REPO / name).read_bytes()) == sha, f"Retrieval source differs from study freeze: {name}")
    docs = {p.name: p.read_bytes() for p in args.corpus.glob("*.md")}
    hashes = {n: digest(raw) for n, raw in docs.items()}
    docs = {n: raw.decode("utf-8").splitlines(keepends=True) for n, raw in docs.items()}
    require(hashes == report["manifest"]["documents"], "Corpus differs from frozen manifest")
    if "descriptions" in arms:
        require(
            digest(args.descriptions.read_bytes()) == report["descriptionSetup"]["outputSHA256"],
            "Descriptions differ from frozen publication",
        )
    questions = {q["id"]: q["question"] for q in report["questions"]}
    require(digest(args.gold.read_bytes()) == report["manifest"]["goldSHA256"], "Gold differs from frozen manifest")
    gold = {q["id"]: q for q in load(args.gold)}
    require({key: row["question"] for key, row in gold.items()} == questions, "Rubric question differs")
    require(len(questions) == cohorts[cohort][1], "Incorrect question count")
    remaining = set(product(questions, arms, (1, 2)))
    counts, calls, invalid = Counter(), Counter(), {}
    openings, packet_hashes, long_reads = {}, {}, {}
    with ExitStack() as stack:
        clients = {}
        for arm in sorted(arms):
            if arm == STRICT or (cohort == "long-sections" and arm == "passages"):
                clients[arm] = SearchClient(args.corpus)
            elif arm == ARM:
                clients[arm] = AnchorClient(args.corpus)
            elif arm in SCOPED:
                clients[arm] = CitedSectionClient(args.corpus, arm)
            else:
                clients[arm] = LibraryClient(args.corpus, arm, args.descriptions)
            stack.callback(clients[arm].close)
        reserve = ReserveComparison(args.corpus, clients) if cohort == "reserve" else None
        transfer = TransferComparison(args.corpus, clients, docs) if cohort == "transfer" else None
        for row in report["trials"]:
            q, arm, rep = row["id"], row["arm"], row["repeat"]
            remaining.remove((q, arm, rep))
            trial = f"{q}-{arm}-{rep}"
            raw_trial = f"{q}-passages-{rep}" if arm == STRICT else trial
            actions = row["actions"]
            opening = 1 + int(arm not in ("passages", STRICT))
            search_only = arm == STRICT or (cohort == "long-sections" and arm == "passages")
            if search_only:
                require(all(a["name"] == "search_passages" for a in actions), "Non-passage action in literal control")
            if arm == STRICT:
                require(
                    primary_opening[q, rep] == actions[0]["responseSHA256"], "Opening differs from earlier controls"
                )
            require(opening <= len(actions) <= opening + report["followupBudget"], f"Tool budget: {trial}")
            require(actions[0]["name"] == "search_passages", f"Expected opening passage search: {trial}")
            if opening == 2:
                require(actions[1]["name"] == "find_sections", f"Expected opening section search: {trial}")
            require(
                all(a["arguments"] == {"query": questions[q]} for a in actions[:opening]), f"Opening query: {trial}"
            )
            raw = load(args.raw_run / "answers" / f"{raw_trial}.json") if args.raw_run else None
            if raw:
                require(
                    raw["answer"] == row["answer"] and len(raw["observations"]) == len(actions),
                    f"Private transcript disagrees: {trial}",
                )
            packets, sources = [], []
            for index, act in enumerate(actions):
                result = clients[arm].call(act["name"], act["arguments"])
                require(hash_json(result) == act["responseSHA256"], f"Published reply disagrees: {trial}/{index}")
                if raw:
                    obs = raw["observations"][index]
                    require(
                        (act["name"], act["arguments"], result) == (obs["name"], obs["arguments"], obs["result"]),
                        f"Private reply disagrees: {trial}/{index}",
                    )
                require(
                    [s["citation"] for s in result.get("sources", [])] == [s["citation"] for s in act["sources"]],
                    f"Published original citations disagree: {trial}/{index}",
                )
                for name, hint in (("sections", True), ("sources", False)):
                    entries = result.get(name, [])
                    for s in entries:
                        compare_source(s, docs, hashes, hint=hint)
                    counts["sectionCardRows" if hint else "originalSourceRows"] += len(entries)
                sources.extend(result.get("sources", []))
                packets.append(result)
                calls[act["name"]] += 1
            require(len(packets[0]["sources"]) <= 3, f"Opening passage budget exceeded: {trial}")
            first = hash_json(packets[0])
            require(openings.setdefault(q, first) == first, f"Opening passages differ across arms or repeats: {q}")
            if raw:
                decision_transcripts(
                    raw_trial, args.raw_run, raw, actions, packets, opening, report["followupBudget"], search_only
                )
            counts["answerDecisions"] += len(actions) - opening + 1
            cites = citations(row["answer"])
            bad = {c for c in cites if not delivered_span(c, sources)}
            require(
                sorted(str(c) for c in bad) == row["invalidCitations"] and not (bad and row["pass"]),
                f"Undelivered citations differ from grading disposition: {trial}",
            )
            if bad:
                invalid[trial] = sorted(map(span_text, bad))
            counts["distinctAnswerCitationsPerTrial"] += len(cites)
            counts["validDeliveredAnswerCitations"] += len(cites - bad)
            packet_hashes[trial] = [hash_json(packet) for packet in packets]
            listed = listed_evidence(row, gold[q]["claims"], packets)
            if cohort == "long-sections" and arm == "headings":
                long_reads[trial] = {"pass": row["pass"], "reads": read_evidence(row, packets, listed)}
            if reserve:
                reserve.trial(row, packets, listed)
            if transfer:
                transfer.trial(row, packets, listed)
    require(not remaining, "Missing trial cells")
    return {
        "cohort": cohort,
        "scorecardSHA256": digest(args.scorecard.read_bytes()),
        "trials": len(packet_hashes),
        "questionsWithIdenticalOpeningPassages": len(openings),
        "replayedCalls": sum(calls.values()),
        "callsByTool": dict(sorted(calls.items())),
        **counts,
        "undeliveredCitationsByTrial": invalid,
        "orderedResponsesSHA256": hash_json(packet_hashes),
        **(
            {"sourceOnlyDiagnostics": diagnostic_sources(report, docs, hashes, args.raw_run)}
            if cohort != STRICT
            else {
                "identicalOpeningResponsesVersusEarlierPrimary": len(primary_opening),
                "sourceOnlyDiagnosticsReusedFromVerifiedPrimary": len(reused),
            }
        ),
        "method": "Fresh stdio MCP returned the original response digest for every action. Every original row matched "
        "its frozen source bytes, line range, citation, and version digest. The first passage response matched across "
        "all arms and repeats of each question. Citation counts are distinct per answer. Section cards are navigation.",
        **({"matchedReserve": reserve.report()} if reserve else {}),
        **({"matchedTransfer": transfer.report()} if transfer else {}),
        **({"longSectionReads": long_reads} if long_reads else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--gold", type=Path, help="Frozen scoring rubric (defaults to CORPUS/../evaluation/gold.json)")
    parser.add_argument("--descriptions", type=Path)
    parser.add_argument("--raw-run", type=Path)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=Path, help="Write a portable replay receipt")
    destination.add_argument("--check", type=Path, help="Check that replay exactly reproduces an existing receipt")
    args = parser.parse_args()
    args.corpus = args.corpus.resolve()
    args.gold = args.gold or (args.corpus.parent / "evaluation" / "gold.json")
    if args.descriptions:
        args.descriptions = args.descriptions.resolve()
    result = replay(args)
    if args.output:
        save(args.output, result)
    else:
        require(result == load(args.check), "Replay disagrees with the specified receipt")
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k
                not in {
                    "matchedReserve",
                    "matchedTransfer",
                    "longSectionReads",
                    "method",
                    "undeliveredCitationsByTrial",
                }
            }
        )
    )


if __name__ == "__main__":
    main()
