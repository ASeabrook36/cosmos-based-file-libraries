# Frozen reader transfer test

Before library selection we copied and hashed the current local reader and importer. See the manifest and archive in records/frozen-transfer-20261206. The tested public search is the default structured search in demo/source_context/ask.py (TabularServer) and its existing passage-only comparison (IndexedServer). No rule, query, source layout or ranking adjustment in response to results. Two independent selectors choose existing, redistributable source collections and write ten questions each from their sources before seeing any search output. They record expected facts and quotations. Questions are authored for this study, not historical customer logs.

## Three conditions

Every condition starts from the same three ranked source passages for the verbatim question. We verify equality through the public tool call. Structure gets the frozen service's added source ranges and any indexed-row descriptions. Nearby gets previously unseen text from the same hit documents, closest line first (ties by hit rank, preceding then following). Match the structured supplement's original-text token count for each question; the final adjacent line may be shown in part. Log any shortfall. File names, source line numbers, grouping and returned metadata can cost different numbers of presentation tokens. Count complete delivered packets separately. The same compact renderer shows heading paths and source locations throughout. A clipped line can only support what the model actually sees. Preserve plain hits when no expansion fires.

## Measurement

One independent answer per question per condition with the same model, instruction and single search budget. Hold model calls sequential and interleave arm order to avoid systematic time-of-day differences. Log actual model input, cached input, output and elapsed time. No tools for the answering model: this isolates the service's first response. Retrieval is measured separately with warm indexes, repeated and interleaved on one local machine. The nearby control is given the already computed token allowance; report selection time separately from any cost of computing that counterfactual allowance. Local timing excludes ingestion.

Grade question-level factual completeness and whether delivered sources and the answer's citations support every requested fact. Record complete evidence retrieval separately using the original snapshots and source quotations. Treat overlapping or equivalent original evidence as valid after review; report any deviations from the locked answer key. Across small panels use counts and descriptive paired outcomes; do not extrapolate traffic-weighted savings or production Cosmos costs from these libraries.

## Reproduction

From the repository root, run the experiment scripts with the project Python environment. The packet runner verifies the frozen source hashes and uses that frozen reader. The quota runner requires a ChatGPT login and refuses metered API billing. Original provenance, question keys, model packets, results and scoring are retained alongside the report.

Verify the released reader and regenerate all 60 evidence packets without replacing the recorded timings:

```sh
.venv/bin/python demo/frozen_transfer/packets.py --verify --repeats 1
.venv/bin/python demo/frozen_transfer/verify_answers.py --tier luna
.venv/bin/python demo/frozen_transfer/verify_answers.py --tier sol
.venv/bin/python demo/frozen_transfer/summarize.py --tier luna
.venv/bin/python demo/frozen_transfer/summarize.py --tier sol
```

The answer plan and graded records preserve the original timed trials. Fresh answer sessions will vary. The report distinguishes complete evidence delivered, factual correctness of the final answer and complete support from the answer's citations.
