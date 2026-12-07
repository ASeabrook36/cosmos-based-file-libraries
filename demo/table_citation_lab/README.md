# Run the local table evidence demo

[Open an unchanged answer and its original Excel cells](../../docs/assets/office-table-citation.html) · [Try the saved-answer citation viewer](../../docs/assets/table-citation-demo.html) · [Read the experiment results](../../docs/table-citation-lab-20261206.md)

## Try the answer client without a model

Run these commands from the repository root using the project environment. The first command binds the answer to the evidence returned by that search. The second opens the saved citation in a new process. This example uses an illustrative answer. The Excel viewer above uses an actual recorded answer.

```sh
corpus=demo/table_citation_lab/fixture/noaa/originals
.venv/bin/python -m fli_demo.table_answer_client \
    --corpus "$corpus" --library-id station-normals \
    --search 'Chicago February precipitation and snowfall' \
    --answer 'February has 1.97 inches of precipitation and 10.7 inches of snowfall [chicago-ohare.md:L6].' \
    > /tmp/chicago-table-answer.json
.venv/bin/python -m fli_demo.table_answer_client \
    --corpus "$corpus" --library-id station-normals --open /tmp/chicago-table-answer.json
```

Use one client instance per answer. Each search exposes the ordinary reader's original packet. The client keeps a record of what it actually returned. When the agent finishes, `bind(answer)` preserves the answer and records recognized line references. `open(binding, n)` checks the saved binding, library and source revision. For an imported Office library also pass `--originals` with the original files. A host application must authorize the selected library and source revision before serving the answer or its evidence.

The [compact Markdown MCP server](../../src/fli_demo/compact_table_citations_mcp.py) and [native Office MCP server](../../src/fli_demo/native_table_citations_mcp.py) provide model-visible row citations. Both expose `bind_answer_citations` and `open_row_citation`. The [local archive](storage/README.md) demonstrates retaining an earlier Markdown revision for reopening a saved answer. [Retain an ordinary line citation across edits and revocation](storage/ordinary-lines.md)

## Replay the tests without a model subscription call

```sh
.venv/bin/python demo/table_citation_lab/trial.py --tier luna --verify
.venv/bin/python demo/table_citation_lab/trial.py --tier sol --verify
.venv/bin/python demo/table_citation_lab/audit.py
.venv/bin/python demo/table_citation_lab/review.py
.venv/bin/python demo/table_citation_lab/review.py --series recovery
.venv/bin/python demo/table_citation_lab/line_transfer.py --grade active
.venv/bin/python demo/table_citation_lab/line_transfer.py --grade passive
.venv/bin/python demo/table_citation_lab/verify_reviews.py primary recovery prior fresh native auto transfer
.venv/bin/python demo/table_citation_lab/summarize.py
.venv/bin/python demo/table_citation_lab/decision.py
.venv/bin/python demo/table_citation_lab/mcp_roundtrip.py --verify
.venv/bin/python demo/table_citation_lab/session_inventory.py --verify
.venv/bin/python demo/table_citation_lab/validate_client.py --verify
.venv/bin/python demo/table_citation_lab/show_office_answer.py --verify
.venv/bin/python demo/table_citation_lab/show_evidence.py --verify
```

The [frozen protocol](protocol.md), [native comparison](native/README.md), [row lookup](recovery/results.md), and [automatic retrieval experiment](autolink/results.md) document their methods. The source-coordinate audits distinguish the exact answer-key coordinates from alternative valid evidence. All answering-model timings in the reports include concurrent local experimentation.
