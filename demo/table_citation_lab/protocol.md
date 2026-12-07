# Compact citations, retrieval recovery and original table evidence

## Questions to decide

1. Can the agent keep the earlier row-and-header citation benefit at lower input cost by seeing short, session-bound labels and saving durable references outside the prompt?
2. If the first search misses evidence, do the three presentations differ in how often the agent searches again and produces a fully supported answer within the same budget?
3. Can a native source reader actually reopen the governing Excel cells or Word table rows, including header layers or units, and reject unverifiable bindings?

## Markdown transfer

An independent source selector chooses two unfamiliar real source families, preserves source provenance, and fixes the questions and minimal fact/evidence keys before retrieving anything. Retain all cases. Record absence cases, known competing sources, and whether the first response included the necessary evidence. A separate reviewer may flag over-specified answer keys before calls. Original keys and any pre-run corrections must remain visible.

The three conditions use the same structured search. **Current** exposes document names and source lines. **Long** also prints the previous durable row identifier beside eligible rows. **Compact** uses a shorter session-local identifier for the same eligible rows, then binds the final answer's citations to durable source coordinates. Ordinary document/line citations remain valid in all arms. No summaries or values are synthesized by the retriever. Compare the actual base source packets for each query observed in any condition and verify all row expansions against source. Preserve results from cases where the service cannot issue any combined citation.

The automatic first query is the question verbatim. After inspecting the results the model can answer or request up to two further searches using its own query. Same instructions, tool budget, answer contract, no outside tools. Both GPT-6-Luna and GPT-6.2-Sol answer every question in every condition, each trial starts a new retrieval session and isolated subscription model calls. Counterbalance condition order and track all calls, provider usage, full prompt text, search times, elapsed time excluding quota checks, missed or malformed actions, and amount of original text. Follow-up histories are resent between model calls. Cost and latency here include that client behavior. No in-place tuning after the run starts.

The primary outcome is a correct answer whose own citations cover all requested facts and any material extra claim. Resolve combined citations to original source locations first. Blind graders to reader labels, model, timings and competing answers. Accept direct coverage from ordinary citations or alternative valid evidence. Assess factual correctness separately and keep retrieval misses in the denominator. For absence questions score only what the original sources establish, respecting scope. Compare by model and family first, and report paired changes. A post-hoc mechanism check can replay the same queries under each option to isolate formatting overhead from differences in model decisions.

## Source, quota and scope

Native Office qualification is a separate study with its own originals, coordinate audit, negative cases and recorded protocol. The Markdown study does not establish extraction fidelity for original Office files. Both studies use local retrieval and included Codex subscription quota only. A live guard reads the quota window before each model call. No Azure/Cosmos requests, third-party paid model providers, or credit purchases.
