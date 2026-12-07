# Human follow-up questions across four real corpora

These two test panels contain 80 original follow-up questions from 80 different human conversations in IBM's MTRAG benchmark. Both panels have ten questions each about Wikipedia, IBM Cloud documentation, financial discussion and government information. The reader gets a domain, the question exactly as the user wrote it and the actual earlier messages in that conversation. It never receives a title or passage ID added by the evaluator. The original domain corpus is shared, while recorded reference passages, their known source identities and normalized titles are disjoint across panels. [IBM benchmark](https://github.com/IBM/mt-rag-benchmark/tree/e0970de1b1207c2a9506adf238e6e1a22037e38a) · [Peer-reviewed study](https://aclanthology.org/2025.tacl-1.36/)

The published human release has 842 tasks from 110 accepted conversations. Removing 110 first turns and nine remaining purely conversational turns left 723 eligible questions. Selection was deterministic, with one question per conversation and a preference for an equal mixture of early and later turns. Within each domain and panel, the sample contains six labeled answerable, two partial and two unanswerable turns. The incomplete cases are deliberately more common than in the parent collection. The 80 questions do not estimate what proportion of real users need a clarification or abstention. Panel A contains 32 follow-ups and eight clarifications by the author's labels. Panel B contains 33 and seven.

All 80 selected user messages are explicitly human-authored in the original metadata. All 80 released target responses are tagged with their generating model. Seventy-seven are tagged Mixtral and three Flan-T5. The full conversation records separately preserve the model's original text on 79 of the 80 selected turns. In each of those 79, the final accepted response differs from that recorded original. The remaining turn records an accepted response without the original model text, leaving the extent of editing unknown. These targets come from conversations in which annotators could correct agent responses. They require an independent source check even after editing. The supplied prior agent messages are accepted dataset history. The benchmark measures continuation from that state. [Original human task schema](https://github.com/IBM/mt-rag-benchmark/tree/e0970de1b1207c2a9506adf238e6e1a22037e38a/mtrag-human/generation_tasks) · [IBM on its annotation process](https://research.ibm.com/blog/conversational-RAG-benchmark)

## Inputs and scoring

In each panel, `queries.json` is the retrieval-facing input. It contains a neutral ID, domain, verbatim current question and earlier conversation for each turn. The evaluator's separate `references.json` preserves upstream IDs, public target text, model and edit provenance and the passages marked relevant in the original annotation. It omits publisher retrieval-score and generated-query metadata. There are 87 marked passages for A and 83 for B. The published unanswerable turns have no marked passages. This identifies a source limitation in the original task. Other documents in the library can still establish the requested fact.

A source editor first prepares the conditions and required facts. A second, independent session checks the draft against the original question, history, target and every marked passage. Each quality decision retains a rationale. A required source-specific fact links to verifiable character intervals in the original marked passage text or to a historical message for a claim about the conversation. The target's own wording cannot serve as proof. An answer may give a responsive alternative supported by other material that the actual reader surfaced. The criterion for abstention is conditional on the evidence available to the answering agent.

The per-panel `rubrics.json` maps each original question ID to a nonempty list of grader conditions. `gold.json` contains the complete evaluation key. `validity.json` identifies source disagreements and underdetermined tasks while retaining every original row. Report the complete sample first, distinguish justified abstention from factual support, and report sensitivity to source validity separately. [Selection protocol](protocol.md) · Panel A inputs · Panel B inputs

## Frozen source review

| Source finding | A | B |
|---|---:|---:|
| Gradeable directly | 23 | 27 |
| Gradeable with stated qualifications | 11 | 9 |
| Material problem with the published target or references | 6 | 4 |
| Total retained | 40 | 40 |
| Grounded facts with exact source/history intervals | 53 | 59 |
| Conditions for the grader, including one acceptance condition per turn | 93 | 99 |

The validity sensitivity retains 34 and 36 turns. The ten other rows remain in the primary set with the issue explained and a fairer condition where possible. In one cloud conversation, VPC described a Virtual Private Cloud. The published answer supplied a blockchain price per virtual processor core. The evaluator records this change of subject. Four facts across both samples use only earlier conversation as their witness. Each identifies the subject of the user's current request or describes what was previously said. The other 108 factual requirements include external source witnesses. Both independent source-review stages, upstream source identities and every final quote coordinate were verified locally.

Complete panel locks · Panel A validity decisions · Panel B validity decisions
