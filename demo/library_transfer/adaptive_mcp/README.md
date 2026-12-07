# One search tool for a mixed library

Run the local demonstration from the repository root using the existing Python environment and pinned local text encoder.

```sh
.venv/bin/python -m demo.library_transfer.adaptive_mcp.replay
```

The demo searches eleven files in the same library. Each search starts with the user's words. The result includes ordinary passages and original source addresses. A verified table in a hit adds a calculation action. An original file in a connector's authenticated edition catalog adds an action to list that series. A prose passage offers a nearby read. A single hit can offer both table and edition operations when its source supports both.

| Search result | What the replay verifies |
|---|---|
| A legislative snapshot whose title includes “Schedule 10 Part 1” | The edition action lists the four indexed dates for the exact series even though a different “Part 1” series occupies the same library. Opening each edition reproduces its original header. |
| An Excel worksheet of earthquakes | The table action checks all 1,000 original rows. Exactly 96 have depth at least 600. A separate workbook read verifies the count. |
| A table in a Word travel schedule | The same table action sums the three qualifying lunch amounts to $71. Its receipt reopens the contributing operands. |
| A standalone text note | A nearby read reopens the original sentence using the passage’s own address. |

The calculation receipt and edition address both reopen after the MCP server restarts. This is a scripted integration check. Separate blinded trials measure what happens when models answer questions with different evidence. Recorded mixed-library replay · [Edition answer trial](../../../records/library-transfer-20261206/versioned-library/native-readout.md) · [Table answer trial](../../../records/library-transfer-20261206/ordinary-vs-calculated-tables.md)

## Two different reads inside the original proposal

```sh
.venv/bin/python -m demo.library_transfer.adaptive_mcp.proposal_replay
```

The repo's first-principles proposal contains both narrative instructions and a table of format adapters and genre profiles. Searching across twelve local files finds that table. Its hit already says it has nine entries. Opening the calculation receipt verifies every original row. A second search asks about concurrent rebuilds. An ordinary section read in the same proposal opens the author's instruction to coalesce uploads into one rebuild and validate dependencies before publication. The script selects tools using the columns and headings displayed with the hits. [Original proposal](../../../docs/consults/2026-10-28-document-understanding-proposal.md) · Both search and source receipts

## Try a local library

```sh
.venv/bin/python -m demo.library_transfer.adaptive_mcp.service --originals /path/to/library --cache /tmp/library-local-vectors.sqlite
```

To enable edition history, add `--manifest /path/to/connector.json --manifest-sha256 TRUSTED_DIGEST`. Supply the digest independently through the connector. The catalog identifies which original revisions belong to each series. The server verifies the original bytes and only attaches the edition action when the search hit has the same file and content hash. Dates describe indexed editions. The registry can contain gaps. [Connector format and examples](../version_mcp/README.md) · [Supported table operations and source receipts](../table_mcp/README.md)

the study can use the same contract with Cosmos. Retrieve passages inside the authorized library, look up optional operations by original source revision and range, and return the applicable operations on each hit. In a deployment with document-level permissions, resolve and list editions only within the caller’s authorized source set. The demo operates on one local directory supplied by its caller. A production Cosmos deployment and its costs are outside this demonstration.
