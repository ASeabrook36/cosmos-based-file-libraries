# What each reader actually opened

Each answer below comes from an independent native model session. Source read receipts record the original document, character offsets, revision, token price and lines returned. The first table combines both models. Each file supplies one question per model and interface.

| Source family | Interface | Supported / answers | Stopped at opening | Nearby / ordinary window opens | Whole inferred sections / chapters opened | Supported answers citing newly opened lines |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Academic | headings | 1 / 8 | 1 | 2 / 2 | 4 / 2 | 1 |
| Academic | windows | 2 / 8 | 0 | 4 / 7 | 0 / 0 | 1 |
| Financial | headings | 4 / 8 | 0 | 1 / 2 | 6 / 0 | 3 |
| Financial | windows | 2 / 8 | 0 | 3 / 6 | 0 / 0 | 2 |
| Governmental | headings | 1 / 8 | 0 | 1 / 5 | 3 / 0 | 0 |
| Governmental | windows | 1 / 8 | 1 | 5 / 4 | 0 / 0 | 0 |
| Legal | headings | 1 / 8 | 0 | 1 / 7 | 1 / 0 | 0 |
| Legal | windows | 1 / 8 | 0 | 0 / 12 | 0 / 0 | 1 |
| Literary | headings | 4 / 6 | 0 | 2 / 1 | 2 / 1 | 2 |
| Literary | windows | 2 / 6 | 0 | 2 / 6 | 0 / 0 | 1 |
| User guide QA | headings | 1 / 8 | 0 | 5 / 3 | 1 / 1 | 1 |
| User guide QA | windows | 1 / 8 | 0 | 6 / 4 | 0 / 0 | 1 |

## Reading the same text twice

**Windows.** The agent made two reads on 14 answers. In 14 of those the opened ranges were disjoint. In 0 one range completely contained the other. Across every answer it received 2,959 rendered source tokens on average, covering 2,734 unique original tokens. The difference includes repeated previews, overlapping reads and citation labels.

**Headings.** The agent made two reads on 8 answers. In 6 of those the opened ranges were disjoint. In 2 one range completely contained the other. Across every answer it received 3,309 rendered source tokens on average, covering 3,073 unique original tokens. The difference includes repeated previews, overlapping reads and citation labels.

## Legal · heading interface supported

The Luna model received the same initial passages for this published question in both sessions. The full question and options are in the linked source record. Question ID `H66fe8eb3bb02136c067ca35f`.

**Windows.** H3M | 296 tokens | contiguous window · legal status of permanent neutrality and the political doctrine of non-alignment. Not only the general public but. The model received 646 source tokens in total. The blind review recorded “The answer selects B even though it identifies the flaw that makes D the correct choice. The cited text describes permanent neutrality as a legal status and non-alignment as a political doctrine.”

**Headings.** H1N | 520 tokens | nearby passage. The model received 870 source tokens in total. The blind review recorded “The answer selects (D). The cited lines describe armed defence as an obligation while other states maintain armed forces and describe disarmament and arms control as priorities for non-aligned states. They establish neither the legal status claimed in (B) nor the legal requirement claimed in (C).”

## Legal · ordinary window supported

The Luna model received the same initial passages for this published question in both sessions. The full question and options are in the linked source record. Question ID `H66fea153bb02136c067ca3e7`.

**Windows.** H1M | 1933 tokens | contiguous window · Article 2 Material scope 1. This Regulation applies to the processing of personal data wholly or partly, then H3M | 1238 tokens | contiguous window · tional measures for ensuring that, by default, only personal data which are necessary for each specific purpose. The model received 3,523 source tokens in total. The blind review recorded “The answer selects D. The cited GDPR provisions support treating identifiable voice and contact data as personal data subject to processing rules and explain why the brief interface description cannot establish that no review is needed.”

**Headings.** H1L | 5000 tokens | contiguous window · This text is meant purely as a documentation tool and has no legal effect. The Union's institutions do. The model received 5,352 source tokens in total. The blind review recorded “The answer selects D. Its citations point to introductory lines, while the definitions and processing requirements it invokes appear later in Articles 4–6.”

## Installation

Across all 540,311 words, the first local hybrid index build took 156.7 seconds. The revised parser reused the cached source vectors and took 5.5 seconds to rebuild its indexes. The installed retrieval path uses deterministic heading detection and a local dense encoder.

Question text, selected ranges and original answer receipts · [Paired answer and cost results](hierarchy-navigation-independent.md)
