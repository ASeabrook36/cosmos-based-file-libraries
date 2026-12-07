# Local section discovery pilot

## Decision

Can searching original section titles or generated descriptions improve an assistant's fully cited answers when it searches a library of overlapping manuals? Compare accuracy first, end-to-end elapsed time second, and cost third. This is a development pilot in one domain. A broad production claim requires confirmation on untouched document families.

## Corpus, source, and independence

Use 12 complete, versioned Git manual pages in Markdown with mappings to the original HTML. The source author freezes 24 new questions, required facts, allowed source lines, and corpus-bounded absence criteria before any measured answer. The retrieval implementer has no access to the held-out questions or rubric during development. Generate the section descriptions from the corpus alone, once. Use the same frozen file bytes for every arm and mark descriptions as discovery hints.

A model may already know Git. A fact earns support only from relevant original evidence received in that specific session. A correct guess from memory does not pass a source requirement. For unanswerable questions, score appropriately limited abstention and any prescribed evidence for that conclusion. One search with no hits does not establish global absence.

## Comparison

| Condition | Initial retrieval and available search |
| --- | --- |
| Passages | Direct passage search |
| Headings | The same passages plus ranked original heading paths |
| Descriptions | The same passages plus headings indexed with source-only generated descriptions |

Each arm has the same passage ranking, version-pinned original source reads and source budgets. Use the same initial user query with three passage results. In both discovery arms, also show up to three bounded section candidates at the opening, so a relevant passage need not rank first for the assistant to see its section. Count both underlying searches. Original passage evidence and generated navigational text are separately labelled. Allow up to three further MCP calls per session. Match the model, prompts, limits, and two fresh runs per question and arm. Preserve incomplete answers, failed calls and refusals. The pilot evaluates the whole offered interface, including additional discovery text and work.

## Measurements

- Grade 144 answers against the original line-bound rubric. Use two independent blind reviews and resolve disagreements. Require a complete, supported answer without a materially false addition. Attribute results by question, arm and repeat, including wrong scope and abstention. Record disclosure of a citation with no corresponding evidence.
- Trace where evidence first appeared. Measure candidate ranking, which tool the assistant chose, how much original source it actually received and when. A generated description alone cannot satisfy a source-grounded fact.
- On questions with failed answers, run an independent source-only diagnostic with the adjudicated original lines supplied. This tests whether an answerer can use the required evidence when it receives it directly. For absence questions a finite set of selected lines has limited diagnostic power.
- Report per-arm elapsed time (including model and retrieval), model input/output usage, total calls, and source and description indexing work. Label wall-clock effects of concurrent quota-backed calls. Local timings and token counts cannot be converted into measured Azure latency, RU or dollars. No Azure is used.
- Inspect paired changes on the same questions, with both repeats kept together. A recommendation to change the default requires a repeatable accuracy improvement and inspection of losses, especially newly false answers. A tie or an uncertain result supports keeping a feature optional. If a question, grader or retrieval implementation is defective, keep the initial receipt and document the repair. Use separate cases to confirm a post-reveal product change.

## Frozen runner details

The model is gpt-6.2-sol at medium reasoning. Each decision receives only its question, available MCP schemas, and its own original observations, in a new ephemeral CLI context. The host disables all external model tools and dispatches the chosen action to the local MCP stdio server. The two reviewers see only anonymous answers, required facts, and the original source lines actually delivered. A third blind reviewer adjudicates differing flags. A supported fact must be correct and have real, delivered citations attached to the answer, with an explicit exemption for abstention-only facts. Two source-only diagnostic runs per question missed at least once measure whether the answerer can use the known original lines.

Question-level comparisons pair the two repeats. Report which exact annotated line ranges entered the initial or subsequent results, whether enough original evidence arrived, and what the answerer did with it. Latency includes all measured searches and answer decisions with warm local server processes. CLI startup and concurrent model load affect the end-to-end numbers. Generic connection startup and grading are outside per-answer latency.
