# Searching scientific papers by their actual sections

Imagine someone opens a paper and asks which languages its authors tested. A conventional reader searches overlapping, fixed-length passages. The candidate also indexes the full contents of every section that the authors marked. It searches those sections directly. When a selected section fits, it returns the entire section with an original-source citation. A smaller passage search locates a relevant excerpt within any selected section that is too large. No model supplies the headings or rewrites the paper.

## How far the source result transferred

The first study used 85 papers. Seventy questions had complete evidence locations. At 900 tokens, authored sections retrieved a complete human-highlighted answer in 37 of those 70. Fixed 500-token chunks did so in 27. Moving the section boundaries made that count fall to 23. This motivated the second study. First study

We then froze the readers and selected 72 entirely different papers with original human questions and evidence locations, spread over two published QASPER splits. At 900 rendered tokens, direct section search retrieved the complete annotated evidence for 29 of the 72. Moving the section boundaries produced 21. Moving the boundaries while keeping every paragraph intact produced 25. Fixed 500-token chunks produced 26. The paired differences against all three controls have uncertainty intervals that include zero. Replication and intervals

| Reader under the 900-token cap | Complete highlighted answers out of 72 |
| --- | ---: |
| Full authored section, with a shorter excerpt when necessary | 29 |
| Fixed 190-token passages plus nearby text | 29 |
| Fixed 500-token passages, with a shorter excerpt when necessary | 26 |
| Ordinary passage search | 26 |
| Original paragraphs grouped with displaced boundaries | 25 |
| Fixed 5,000-token passages returned as an affordable excerpt | 23 |
| Fixed 425-token passages plus nearby text | 22 |
| Sections with displaced, character-length-matched boundaries | 21 |
| Fixed 190-token leaves and the same filling policy as the section reader | 20 |

Retesting sections with each ordinary comparator's actual per-question token allowance kept the outcomes above. In the closest comparison, sections and nearby text both finished at 29, gaining eight cases each over the other. They used 884.8 and 885.2 tokens per question. At a 5,500-token allowance, the same comparison reached 71 and 70. An individual paper often fits largely within that allowance. [Actual-cost comparison](matched-cost/readout.md)

The section reader opened its first choice in full on 64 of 72 questions at the 900-token allowance. That first choice contained the complete designated proof on 12. Later selections raised the total to 29, averaging 3.2 original source ranges per question. With 5,000-token chunks, the 900-token model saw one anchored excerpt per question. What each reader actually opened

Which grouping makes a complete answer physically possible varies across samples. In the first 70 source-labeled papers, one affordable whole section could carry the complete evidence for 51 questions, compared with 49 for a fixed 500-token chunk. In the replication, the corresponding counts were 46 and 52 out of 72. The ranking still has to find that text. A reader may also succeed by combining smaller pieces. Evidence placement before search

The 72 papers contain 375,893 source tokens. Median local retrieval took 12.38 milliseconds for original sections, 11.65 for fixed 500-token chunks and 11.28 for ordinary nearby text. The local full-text indexes, vectors and ranges occupied 16.26 MB for the section reader, 16.64 MB for fixed 500 and 9.01 MB for fine leaves. Authored section boundaries were available in the source release, and each reader already knew which paper was open. These measurements cover local within-file retrieval on NLP research papers. Source timings · Local index sizes

A separate timing check rotated the order of five readers and repeated each query five times. With fresh display-token counts for every request, the local 900-token median was 14.10 ms for authored sections, 14.95 ms for fixed 500 and 18.80 ms for fixed 5,000. When repeated requests reused token counts, their medians were 5.12, 5.20 and 5.17 ms. At the larger allowance, fixed 5,000 produced fewer, longer excerpts and took 14.59 ms with fresh counts, compared with 41.69 ms for authored sections. All 7,200 replays matched the original displayed source exactly. Fresh request costs · Repeated request costs

## What counts as success

The source measure requires a published paragraph or highlighted span. Two reasonable passages can support the same answer. For instance, several readers retrieve all six language names in the example above even when they miss the designated paragraph. In a separate source-only audit, an independent reviewer found complete, supportable human references for 55 of the 72 questions. All 72 remain in the primary result. The two-model answer test evaluates what the reader cited and said, accepting equivalent grounded answers throughout. [Reference quality](source-audit/readout.md) · [Replay real questions](../../../demo/library_transfer/paper_replication/README.md)

## What the two answering models actually did

The second study produced 720 independent answers on 72 previously unused papers. Both models did better with 500-token passages than with authored sections on each separate half. At the 900-token reading allowance, sections beat 5,000-token windows by 13 fully supported answers for Luna and 12 for Sol. Moving real section boundaries while preserving their lengths changed the final supported-answer count by one for each model. The result supports using a fine reading unit for narrow questions when the model receives a small amount of evidence. Full blind answer comparison

| Source representation | Fully supported Luna / 72 | Fully supported Sol / 72 |
| --- | ---: | ---: |
| Fixed 500-token passages | 42 | 54 |
| Fine 190-token leaves | 41 | 50 |
| Authored sections | 39 | 48 |
| Same-length displaced sections | 38 | 47 |
| Fixed 5,000-token passages | 26 | 36 |

The section and 500-token readers each supplied about 900 source tokens per question. With the same model, the mean total provider-token difference was under seven tokens. Their median end-to-end times were 18.89 and 17.91 seconds with Luna, or 18.58 and 20.48 with Sol. Original highlighted evidence measured only one source of valid answers. On Sol, 20 fully supported section answers used other or incomplete highlighted text. The 500-token reader produced 29 such answers. Evidence versus supported answers

The accounting includes 1,096 total provider attempts across answers and review, with 16,450,199 input tokens (12,703,104 cached) and 288,203 output tokens. One four-case review had a mistyped opaque ID. Its full receipt was preserved and a fresh reviewer received the identical blind prompt. Fifty otherwise valid cases needed a third review to resolve disagreement. Every attempt used the included Codex guard. All provider attempts
