# Source presentation at a fixed retrieval budget

Compare two serializations of the exact same search result. One sends full provenance with every source range. The compact serialization sends each document revision and authored section path once, followed by ranked excerpts with ordinary filename and line citations. Reconstructing the complete raw result from the compact result must give an exact match before scoring.

For each question, perform one local MCP search using the unmodified question. Present that result in a fresh session. Give both conditions the same instructions and no follow-up tools. Use both model tiers, two attempts, source-blind grading with two independent reviews and adjudication. Include every question in the historical workbook and confirmation blocks. These are distinct from the three-follow-up interactive study. A later direct Codex MCP client check should measure the real user path with voluntary search reformulation.

Report answer-with-citations accuracy, unresolved answer references, estimated visible packet tokens, and provider input, output, cached input and elapsed time. Credit an equal-evidence efficiency improvement only where accuracy holds up and costs fall. Model overhead, concurrency and available caching can separate the visible packet reduction from the actual input or latency change.

The same one-search protocol can isolate supplemental row search or a nearby-lines control in a separately frozen block. Nearby lines come from the same physical file within 32 lines of an opening hit, have at most the automatic reader's added source-token allowance, and must be supplied as complete original ranges. Report actual token utilization, including any underfilled controls.
