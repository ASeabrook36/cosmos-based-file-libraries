# Who approves the pump order?

Port Juniper Works and all purchasing rules in this example are fictional. This acceptance demonstration is separate from the scored retrieval pilot.

A duty pump failure has stopped service. Only the maker supplies a replacement cartridge compatible with the installed housing. Can we order from just the maker, what do we need to record, and which role must give final written approval before the order goes out?

## What the study can check

The purchasing rule permits a single supplier in these circumstances. The purchaser must record the time service stopped, attach the engineer's compatibility note and obtain written approval under R-17 before sending the order. The approving role appears in another document. The library also contains a refit handbook whose P-12 authority applies to a planned replacement. [Exception and records](v1/purchasing-rules.md#returning-a-stopped-pump-to-service) · [Planned replacements](v1/planned-refits.md#planned-pump-replacements)

| Snapshot | Native agent's answer for R-17 | Original evidence |
| --- | --- | --- |
| First | East Dock Controller | [First delegation register](v1/delegation-register.md#written-purchasing-approvals) |
| Second | Works Assurance Lead | [Revised delegation register](v2/delegation-register.md#written-purchasing-approvals) |

The two three-document snapshots differ in exactly one table cell. In separate fresh Codex sessions, each assistant found the exception and identified the role in its own snapshot. Both answers cite purchasing rules lines 11 and 13 and register line 9 within the ranges they received. The recorded sessions consumed ChatGPT quota. Azure spend was $0. [Actual answers, tool calls and source digests](receipt.json)

## Run it live

From the repository root, with the project environment installed and Codex signed in through ChatGPT, ask the same question in two independent sessions. Each command uses your ChatGPT quota.

```sh
example_dir=demo/section_discovery/example-policy
pump_question="$(cat "$example_dir/question.txt")"
.venv/bin/python -m scripts.ask_section_library --arm headings --corpus "$example_dir/v1" "$pump_question"
.venv/bin/python -m scripts.ask_section_library --arm headings --corpus "$example_dir/v2" "$pump_question"
```

For an offline replay, the command below starts each local MCP server, repeats the ten recorded tool calls, checks the exact responses and cited lines, and tries the other version's register reference in both directions. Both stale reads must fail. This uses local CPU only.

```sh
.venv/bin/python demo/section_discovery/example-policy/verify.py
```
