# Do exact navigation suggestions change when an assistant reads more?

This native comparison uses sixteen questions from the four independently authored synthetic source libraries. Every question appeared previously in passage and automatic-context studies. None appeared in the first native depth comparison. Select cases using only the official question IDs and family labels. Selection excludes all sixteen IDs listed in the first native selection. Keep the original seed and SHA-256 sort order. Within a category, select the next available ID with the smallest hash. The four cases within each collection use the strata below, in order.

| Collection | First | Second | Third | Fourth |
| --- | --- | --- | --- | --- |
| Main | version_clock | scope_exception | table_lookup | missing_answer |
| Confirmation | version_clock | cross_document | detail_control | scope_exception |
| Reserve | version_clock | detail_control | detail_control | missing_answer |
| Mixed | version_clock | cross_document | detail_control | scope_exception |

The first comparison exhausted the confirmation missing-answer stratum and three reserve strata. The four reserve slots therefore consume all remaining reserve IDs. Freeze the selection, sources and protocol before seeing any guided retrieval or model answers.

Use two native configurations that expose the same search, section and governing-context tools. In the guided configuration a result can offer up to two exact next calls, with arguments that come from the current original evidence. Each original evidence packet before recommendations is identical for equal calls in the two configurations. Neither the question nor the instruction prompt tells the model to prefer a tool. Use the natural first query verbatim, at most four successful calls in a single Codex session, one run per configuration and question for each of GPT-6.2-Sol and GPT-6-Luna at medium effort. Interleave configurations in a deterministic shuffled order. Save raw prompts, native events, model usage and receipt hashes.

Two independent GPT-6.2-Sol reviewers blinded to model, configuration and tool choices grade each answer against the frozen question and exactly the original evidence delivered. A third adjudicates material disagreement. Accept a continuous citation only if every line in one original revision appeared in a result. Give priority to fully supported correct answers and report factual correctness separately. Include protocol-invalid sessions as attempted failures. Keep the original questions, selection and grade criteria even if no suggestions appear.

For every question compare paired facts, full support, actual call count, reader wall time, provider input/cached/output tokens and source packet size. Count suggestions available, exact accepted next calls, same operation and source anchor with an edited optional argument, and suggestions ignored. Track actual whole-section and governing lookup choices, additional original lines delivered and when citations use those lines. Count availability and uptake by model tier. An exposed suggestion is a change to presentation even when the final text and source lines match. Following a suggestion can reflect the kind of question asked, so a conditional pass rate alone does not measure the effect of acting on that suggestion.
