# Historical WCA rulebook results

The prospective comparison found no accuracy gain from adding headings or governing-register context to passage search. The smaller model gave 21 fully correct, supported answers out of 42 with passages alone, 19 with headings and 17 with the governing reader. The stronger model scored 36, 34 and 35. These six historical rulebooks contain no governing register recognized by the reader. The two context readers returned identical packets on all 383 distinct queries replayed from this experiment. Their score difference reflects independent answer and review runs. [Primary results](../../../records/local-context-wca-accuracy-20261203.json) · [Fixed-query evidence replay](section-opportunity.md)

A later reader recognized the publisher’s printed edition field. It raised the smaller model from 21 to 26 strict passes and tied the stronger model’s baseline at 36. This reader was designed after examining the WCA markup, so the result is a development comparison. With both repeats kept together in 5,000 question-level resamples, its difference from passage search was +11.9 percentage points for Luna (range −4.8 to +28.6) and 0 for Sol (−9.5 to +9.5). These ranges describe sensitivity to the 21 selected questions. Development comparison and per-question outcomes

| Model and reader | All facts correct / 42 | All facts correct and supported / 42 | Strict passes / 42 | Searches | Mean answer input tokens | Median elapsed time per answer |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna, passages | 25 | 22 | 21 | 73 | 28,709 | 53.5 s |
| Luna, headings and dates | 20 | 19 | 19 | 67 | 27,972 | 52.2 s |
| Luna, governing reader | 21 | 18 | 17 | 67 | 28,676 | 51.7 s |
| Luna, publisher edition | 30 | 27 | 26 | 71 | 28,686 | 62.1 s |
| Sol, passages | 36 | 36 | 36 | 112 | 41,032 | 118.9 s |
| Sol, headings and dates | 36 | 34 | 34 | 108 | 43,199 | 123.4 s |
| Sol, governing reader | 37 | 35 | 35 | 104 | 41,691 | 119.2 s |
| Sol, publisher edition | 38 | 37 | 36 | 96 | 38,756 | 117.7 s |

Each row contains two independent answers to each question. The opening three passages stayed fixed. The reader could issue three further searches. Two blind reviewers checked the final facts and sources, and disagreements went to an adjudicator. Strict scoring also rejects material extras and invalid references. Elapsed times include overlapping provider work on this host. The edition field added a mean 34 serialized tokens per opening compared with the previous context reader. The adaptive input totals above also include follow-ups, repeated history and fixed provider overhead. [Protocol](protocol.md) · [Local packet timings](../../../records/local-publisher-metadata-cost-20261203.json)

## Which errors changed

- **The edition can change the answer.** A pin movement during a Clock inspection had different consequences under the August 2023 and January 2024 rules. Sol answered both editions correctly in both publisher-field runs. It passed once in the two passage-only runs. Luna passed both times with passages and once with the explicit editions. [August 2023 rule](https://github.com/thewca/wca-regulations/blob/d9154b8c4ddd3fff82dff7c750989569b55f8dfe/wca-regulations.md#L536) · [January 2024 rule](https://github.com/thewca/wca-regulations/blob/e3964c4ac009abff19ca055ea0c113049747f52b/wca-regulations.md#L537)
- **A visible date can still be paired with the wrong text.** A 10:12.78 solve becomes 10:13 under the January 2024 rule and 10:12 under the January 2025 rule. The first publisher-field packet labeled the 2025 Regulations, 2024 Guidelines and 2023 Regulations; it lacked the 2024 Regulations passage. Luna stopped after that packet on both attempts and failed both. Sol reformulated and passed both. [2024 rounding rule](https://github.com/thewca/wca-regulations/blob/e3964c4ac009abff19ca055ea0c113049747f52b/wca-regulations.md#L250) · [2025 time rule](https://github.com/thewca/wca-regulations/blob/7d7a27dd1b878853bed4f9b89aa34bd8a443dfde/wca-regulations.md#L252)
- **A valid answer can cross the tool’s excerpt boundary.** Six primary Sol answer citations crossed neighboring returned ranges. Every cited source line was present. Allowing their contiguous union raised Sol’s context score from 34 to 36 and its governing score from 35 to 37. The four recovered passes concern the treatment of an unsigned Fewest Moves solution across two editions. Two blind reviewers independently confirmed all four using only visible evidence. The remaining two cases failed on their content. Luna’s scores and the publisher-field scores stayed the same. [Full coordinate audit](../../../records/local-context-wca-accuracy-20261203.json) · Publisher-field audit
- **A real source reference and a visible edition are separate facts.** The provenance reviewers checked three additional Luna answers on Continental Championship advancement. In two cases, they confirmed that the correct original edition actually supported the answer. The record shown to Luna had omitted its dated masthead. The third answer remained incomplete under the primary rubric. The publisher edition arm had no correct claim citing a listed rule from an edition whose stamp remained unseen in this audit. [Provenance judgments and original coordinates](../../../records/local-context-wca-accuracy-20261203.json)
- **The answer key can demand background the question already supplies.** One sound answer gave the six places that could be reserved in a 12-person final, explained the cap and cited its source, but omitted the ordinary advancement basis that the question invokes. A post-hoc pair of independent readers classified required facts using only the questions and rubric. Both marked five of 36 claims as background. Omitting only these from a secondary score moved Sol from 36 to 38 for both passages and publisher fields. Luna moved from 21 to 22 for passages and stayed at 26 with publisher fields. Sensitivity decisions · [Publisher’s advancement rule](https://github.com/thewca/wca-regulations/blob/7d7a27dd1b878853bed4f9b89aa34bd8a443dfde/wca-regulations.md#L285-L287)

Opening complete matched sections supplied only two additional claims’ annotated rule lines over the initial passages, and both were already within two lines of a hit. Fifteen of 33 claims needed evidence in another section or another document. Returning all three matched sections increased the median original source payload from 3,143 to 15,517 bytes. Finding the right companion rule or edition has more room to help these questions than widening every passage. [Section and document reachability](section-opportunity.md)

## Replay the original tool calls

The primary and development receipts contain exact search hashes, source coordinates, full response hashes, answer hashes and actual answer citation ranges. Their public form reconstructs search text copied from the publisher from character offsets. The private scorecards additionally retain original completions and review evidence. Rebuild the six original files locally using the materializer, then replay either record. The primary covers 252 answers, 531 tool calls and 543 answer citations. The publisher development arm covers 84 answers, 167 calls and 219 citations. [Source materialization](README.md) · Primary replay receipt · Publisher-field replay receipt

```sh
.venv/bin/python demo/source_context/public_rulebooks/portable_replay.py verify \
  --study "$wca_study" --receipt records/local-context-wca-replay-20261203.json
.venv/bin/python demo/source_context/public_rulebooks/portable_replay.py verify \
  --study "$wca_study" --receipt records/local-context-wca-publisher-replay-20261203.json
```
