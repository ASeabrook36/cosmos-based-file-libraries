# Strong fixed-window passage controls

All three controls use original source blocks, the shared file/title label, MiniLM and the frozen 70% BM25 / 30% cosine reciprocal-rank fusion. The encoder pools all 254-WordPiece segments of each input, including the tail of long passages. Windows run across authored sections. No section profile, table-header relationship, cross-reference or generated description enters the ranking. Each lookup embeds the question once.

* **raw425** ranks 425-token windows with up to 85 tokens of overlap.
* **raw425_neighbor** uses the same ranked hits. After each hit it offers the higher-ranked of its two immediately adjacent full 425-token windows in the same original file. Original fragments already selected are deduplicated.
* **raw_multiscale** builds 125-token windows with 26 tokens of overlap alongside the 425-token windows. It links a short window to every long window containing at least half its source-token mass, falling back to the largest overlap. At each scale the fused score uses 60% of its own reciprocal rank and 40% of the strongest linked reciprocal rank from the other scale (constant 12). It first offers the best short window and the best long window, then fills remaining capacity with ranked short windows. These weights, order and sizes were fixed before opening the independent transfer panels.

All controls return clipped original excerpts under one 900-token ceiling with the same source locations and rendered-token accounting as the full structural reader. The mixed libraries use whole-library ranks. On the independent named-file library the existing confirmed-title resolver removes the title from the question and builds lexical and dense indexes restricted to the resolved file. The returned structure packet must match the previously sealed comparator byte for byte.

    .venv/bin/python -m demo.library_transfer.raw_controls --fixture ./fixture --questions ./questions.json --output ./raw-packets.json --scope library --cache /tmp/source-vectors.sqlite

Use --scope confirmed for the named-source protocol. This package was frozen after examining the first mixed and published A panels. A rerun on the first mixed panel is an exploratory stress test. The independent mixed library and the published B panel supply prospective tests. No Azure endpoint is used.
