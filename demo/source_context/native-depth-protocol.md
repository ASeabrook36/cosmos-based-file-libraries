# When a native agent chooses to read more

This is a retrospective mechanism test on the four released synthetic libraries. Use each source collection independently. The reader and evaluation author have seen previous experiments on these libraries. Select questions using only original categories and IDs. Include four questions from each collection. The strata, in order, are fixed below.

| Collection | First question | Second question | Third question | Fourth question |
| --- | --- | --- | --- | --- |
| Main | version_clock | scope_exception | table_lookup | missing_answer |
| Confirmation | version_clock | cross_document | detail_control | missing_answer |
| Reserve | version_clock | scope_exception | table_lookup | cross_document |
| Mixed | version_clock | cross_document | detail_control | scope_exception |

Within each cell, choose the case with the lexicographically smallest SHA-256 digest of the UTF-8 string formed by joining the seed, collection name, category and original ID with a slash. Use seed native-depth-first-principles-20261203 and collection names main, confirm, reserve and mixed. Freeze the 16 selections and all original corpus hashes independent of the new model answers.

For every question run two fresh native ChatGPT-authenticated Codex sessions per model, one per configuration. The models are GPT-6.2-Sol and GPT-6-Luna at medium reasoning effort. Both configurations start with the same question and original local title/header-aware search. The search configuration allows passage searches up to the four-call cap. The adaptive configuration also exposes a cited section opener and a sourced governing-context lookup, sharing that cap. Preserve all calls, errors, first-query deviations, unsuccessful answers, original source evidence, timestamps, model usage and native session receipts. Keep the exact first question, byte-identical instruction template, actual first query and first packet hash for comparison. Report any deviations.

The primary outcome is a complete correct answer with cited support and no material unsupported addition. Two independent strong-model readers, blinded to model, configuration and operation names, assess each answer against the narrow frozen rubric and exact original lines. A third independently adjudicates material disagreements. Accept a continuous cited range when all lines in that source revision were delivered. Also show how many passes use a citation that spans multiple separate original results. A genuine absence may earn credit through a scoped acknowledgement. A missing answer or a protocol-invalid session counts as a failed attempt.

Report paired wins and losses by question. Among adaptive sessions distinguish search alone, section opening, governing-context inspection, and use of both tools. Distinguish the requested operation from how much of an authored section it actually delivered. On changed outcomes, show the original evidence newly acquired, whether the final answer cited it, and both policies' answer grades. Report the four-call allowance, actual call counts, source packet tokens, provider input/cached/output tokens and elapsed time. One session per model, configuration and question makes comparisons descriptive. Differences conditional on the agent choosing a tool mix its evidence needs with the effect of that choice.
