# Ask the time-zone source library to calculate an answer

At 07:00 UTC on November 1, 2026, the 2026e release gives Havana 02:00 at UTC−05:00. Release 2026f gives 03:00 at UTC−04:00 for the same instant. Both answers come from compiling that release’s native Zone, Rule and Link records. The MCP tool returns the result, the source rows that contributed to it, and a receipt for the underlying calculation. The briefing uses an identified release because the question is about what that data encoded. [IANA release archive](https://data.iana.org/time-zones/releases/)

The following command works offline from the repository root with a local zic compiler. It reports the two possible UTC instants for a Sydney clock reading that occurred twice.

~~~sh
.venv/bin/python -m fli_demo.tz_mcp --request \
  '{"release":"2026f","zone":"Australia/Sydney","direction":"local_to_utc","timestamps":["2026-04-05T02:15"]}'
~~~

The candidates are 15:15 and 16:15 UTC on April 4. A skipped local clock reading returns an empty candidate list with the gap status. For a UTC input, use the utc_to_local direction. Each conversion accepts up to twelve timestamps in the same zone and release. Starting the module without the request argument serves MCP over stdio. The server exposes search_passages for original source questions and convert_time for transformations. The search-only flag starts the matching ordinary-search control. The [local Codex client](../../scripts/ask_time_library.py) supports the same configurations.

## Source and calculation receipts

The [source certificate](libraries/iana/provenance/compute-sources.json) covers both releases, 13 canonical zones and 16 aliases per release. A standalone verifier checks that the projections contain every native row of each included Zone or Rule group and all required referenced groups. Published data files and their provenance maps carry exact SHA-256 bindings. A missing release, zone, rule group, altered source, unsafe path component or unexpected compiler directive fails before an answer is returned.

The normal compiler input is reconstructed from the same visible cells that passage search reads. Each release is compiled once per server process. The Python reader opens those isolated compiler outputs with ZoneInfo.from_file. For a local timestamp it tests both folds and retains each distinct UTC instant that round-trips to the requested wall clock. [Python zoneinfo](https://docs.python.org/3/library/zoneinfo.html) · [IANA data and tools](https://data.iana.org/time-zones/tz-link.html)

Five separate attribution builds change only abbreviation tags. The tags identify the active original Zone era and the Rule row from which zic drew its current letter or saving. Every request checks that all tagged builds have the same UTC offset as the normal binary and that the cited base offset plus saving reproduces the result. The receipt includes any alias chain, the preceding Zone row that sets the era boundary, the active records and compressed exact ranges for the entire dependency closure. The Rule attribution identifies a compiler input. A historical abbreviation can inherit a default letter before a rule’s first scheduled transition.

## Reproduce the numerical qualification

Start with the three public archives named in the [source inventory](libraries/iana/provenance/sources.json). With a local C compiler and make installed, these commands build the pinned official zic and validate both the projected source membership and time calculations.

~~~sh
.venv/bin/python demo/source_context/libraries/iana/provenance/build_pinned_zic.py \
  --archive /path/to/archives/tzcode2026f.tar.gz --output /tmp/fli-zic-2026f

.venv/bin/python demo/source_context/libraries/iana/provenance/verify_compute_closure.py \
  --archive-dir /path/to/archives

.venv/bin/python demo/source_context/evaluation/benchmark_tz_compute.py \
  --study demo/source_context/libraries/iana --archive-dir /path/to/archives --zic /tmp/fli-zic-2026f
~~~

All 26 canonical timezone binaries matched byte-for-byte with those built from the complete official releases. The verifier also checked 2,383,576 daily instants, 10,050 instants immediately around transitions, 4,947 ambiguous local clocks, 1,679 nonexistent local clocks and 384 alias instants. These are numerical checks. The separate reader comparison measures whether a model requests the right operation, interprets the result and cites it. This is a specialist adapter for certified IANA sources and a development experiment on the known 12-question library. Numerical qualification · [Frozen native-reader protocol](native-time-protocol.md)

## What the native readers did

Each model answered all twelve questions in both conditions. Each question and condition received a fresh Codex session, in a preshuffled order. Both models selected computation for all ten numerical questions and used ordinary search for both questions about the printed source. The smaller reader’s factual whole-answer score rose from 4/12 to 12/12. Its fully supported score rose from 2/12 to 7/12. The stronger reader went from 9/12 to 12/12 on both measures. Scoring includes all requested facts, the source citations and any material extra claim. Two independent strong reviewers graded anonymized answers, and a third reviewed disagreements. Reviewers could recognize a calculation receipt from its contents. All native answers, calls and grades · Paired comparisons

For example, a Sydney field card says 02:15 on 5 April 2026. The stronger search-only reader found Sydney’s standard offset but said it lacked the rule needed to resolve the repeated hour. With the computation tool it returned and cited both candidate UTC instants. On five other questions the smaller reader gave the correct number but cited a base offset without the daylight-saving rule used in the calculation. There were three strict paired gains and zero losses on the stronger tier, and five gains and zero losses on the smaller tier. Twelve selected development questions give limited precision.

Median end-to-end seconds went from 30.4 to 25.9 on the stronger tier and from 40.3 to 37.5 on the smaller tier. Total provider input tokens went from 778,383 to 684,584 and from 697,038 to 463,229 respectively. These include cold session startup and the Codex client context. Across all 48 sessions, a separate offline replay reproduced all 114 MCP packets byte-for-byte using the pinned compiler. The numerical qualification also passed with a second local compiler. Independent system-zic qualification

To replay the published native MCP calls offline, use the compiler built above. The shared runner accepts the original end time and placeholder run directories for this read-only replay.

~~~sh
.venv/bin/python demo/section_discovery/evaluation/run_native_time_panel.py replay \
  --study demo/source_context/libraries/iana --output records/local-native-time-computation-20261203.json \
  --work /tmp/fli-time-replay --quota-state /tmp/fli-time-replay/quota \
  --until 2026-12-03T23:00:00+00:00 --zic /tmp/fli-zic-2026f
~~~

## Source receipts for individual conversions

An optional variant issues a short citation for each input timestamp in a batch. When the reader copies that citation next to its answer, the client expands it in place to the original contributing rows. The receipt binds the exact input, result, zone or alias, release, original archive and compiled zone object. For an ambiguous local time, the receipt covers both possible UTC instants for that one clock reading. A guessed receipt or a changed output fails verification. Ordinary citations remain available for textual and numeric questions. [Local MCP adapter](../../src/fli_demo/tz_receipts.py) · [Frozen follow-up protocol](native-time-receipt-protocol.md)

The following offline command prints a complete source-bound result for a historical clock. The **citeResult** field is the marker the reader can use. Its entry in **resultSources** identifies each original source filename, snapshot line, upstream member and upstream line.

~~~sh
.venv/bin/python -m fli_demo.tz_receipts --request \
  '{"release":"2026f","zone":"America/Sao_Paulo","direction":"utc_to_local","timestamps":["1965-03-31T12:00Z"]}'
~~~

The receipt audit checked 17,656 conversions across 58 release, zone and alias combinations, including all 3,350 independently decoded binary transition instants in the tested window. It verified 59,402 contributing records against the original archive cells. Replaying each conversion separately confirmed each batched result’s source rows. Incremental warm receipt construction took a median 0.217 ms per batched request and 0.439 ms at the 95th percentile on the test machine. Reproduce the check with this command. [Recorded qualification](../../records/local-iana-result-citation-qualification-20261203.json)

~~~sh
.venv/bin/python demo/source_context/evaluation/benchmark_tz_receipts.py \
  --archive-dir /path/to/iana-archives --zic /tmp/fli-zic-2026f
~~~

In the follow-up, the smaller reader answered each of the twelve known questions twice with each citation interface. All 24 answers in each condition got the requested facts right. Whole-answer source support rose from 16/24 with ordinary citations to 24/24 with result receipts. Eight paired attempts improved across five different questions and none declined. The reader used 44 explicit handles across all 20 numerical trials in the receipt condition, and used passage search for all four textual-control trials. These are fresh attempts on the same twelve development questions. [First-attempt answers and blinded grades](../../records/local-native-iana-result-receipts-20261203.json)

The new receipts added evidence metadata. Total provider input tokens rose from 940,259 to 1,051,178 and visible tool-packet tokens from 69,647 to 82,730. Median end-to-end time was 34.8 versus 34.5 seconds. All 48 prompts and rendered answers and all 81 source-returning MCP packets replayed offline. The public verifier also supports independently built compilers that produce the same version string, source-derived results, TZif objects and attribution payloads. It accounts for the two cryptographic receipt fields that change when the compiler executable itself has different bytes.

~~~sh
.venv/bin/python demo/source_context/evaluation/replay_tz_receipts.py --zic /tmp/fli-zic-2026f
~~~
