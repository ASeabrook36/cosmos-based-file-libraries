# Source-preserving expansion

Start with the ordinary 900-token structural or 125/425 raw multiscale packet. Group repeated source locations into shorter file-scoped ranges. Use the released space to search for supplementary original excerpts. Every original source locator, character slice and file revision remains visible, and the complete rendered packet stays within the original token ceiling. When no new source fits, the agent receives the exact original prompt.

The selected algorithm is EvidenceExpansion.expand_append. First restore missing original header lines for visible Markdown table rows, including every fragment of an oversized header. Then try the full original units in the first 48 structural ranks. After compacting the display again, try remaining individual source fragments with their complete physical table headers. Each accepted addition is measured with the actual cl100k_base tokenizer. Candidate text is never generated. The seed evidence cannot disappear, although answer quality can still change when a model reads the new text.

The structural seed reuses its existing passage, unit, section and document scores. With the raw multiscale seed, the service also needs the structural indexes. The pair generator records the incremental ranking time separately from the rendering cost. Its table audit counts distinct physically visible data rows, including partially visible long rows, and checks whether every source fragment of that row's original header line is present. The rule covers parsed pipe tables with a header divider. It does not infer a relationship absent from the source parser.

The exploratory development benchmark predates prospective testing of this expansion. It uses five older panels, the first mixed pilot, and published A. The 34-question unscoped panel had earlier baseline-level exposure diagnostics before this algorithm was finalized. Published C was unopened by the algorithm developer at freeze.

    .venv/bin/python -m demo.library_transfer.reinvest --fixture ./fixture --questions ./neutral.json --scope library --output ./pairs.json --audit ./headers-and-time.json --cache /tmp/source-vectors.sqlite

Use --scope confirmed only where the parent library uses verified, file-local ranking. The output includes both original seeds and both augmented packets. The benchmark measures evidence visibility separately from independently graded model answers. All costs reported here are local or included-quota measurements.
