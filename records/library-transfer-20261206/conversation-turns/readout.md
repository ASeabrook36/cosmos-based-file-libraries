# Does recording who spoke help a search agent find attributable evidence?

We searched 240 previously unused originals using 240 published questions. Each of two mixed libraries held 24 business emails or threads, 24 work chats, 24 radio discussions, 24 court transcripts and 24 fictional dialogues. The ordinary reader already saw each original speaker name. The candidate also indexed which words belonged to that speaker. On a question explicitly asking what one identifiable speaker said or thought, it returned up to three excerpts from that person's original turns, then filled the remaining allowance from ordinary search. It used the same passage embeddings and made no model calls. [QAConv release](https://github.com/salesforce/QAConv) · [FriendsQA release](https://github.com/emorynlp/FriendsQA) · [Frozen test](../../../demo/library_transfer/conversation_turns/protocol.md)

We drew 160 questions without requiring attribution language, one per source, and 80 additional questions with attribution wording. The scoring unit is an original answer span and its original speaker label in one citation block. The conversation collection supplies reference answers and a target segment. The fictional dialogue collection supplies exact labeled utterances. Eight ordinary and three additional questions were unanswerable. Two ordinary and four additional questions had no verified span under the literal scoring rule. The reader used all files and questions. The denominator below counts scorable answer locations. This metric measures what the agent could read. Fully supported model answers would require a separate trial.

| File scope | Questions | Budget | Scorable | Passage | Near 190 | Near 425 | Whole if it fits | Large parent around hit | Speaker | Ignore identity | Shift identity |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| library | natural | 160 | 150 | 56 | 56 | 38 | 56 | 51 | 58 | 57 | 56 |
| library | natural | 900 | 150 | 112 | 108 | 104 | 116 | 110 | 112 | 113 | 112 |
| library | natural | 5000 | 150 | 123 | 124 | 132 | 131 | 133 | 123 | 123 | 123 |
| library | attribution | 160 | 73 | 33 | 33 | 19 | 33 | 31 | 38 | 36 | 28 |
| library | attribution | 900 | 73 | 58 | 54 | 49 | 59 | 53 | 59 | 59 | 59 |
| library | attribution | 5000 | 73 | 65 | 64 | 68 | 68 | 67 | 66 | 66 | 66 |
| given | natural | 160 | 150 | 71 | 71 | 50 | 71 | 68 | 72 | 72 | 69 |
| given | natural | 900 | 150 | 122 | 120 | 123 | 129 | 126 | 124 | 123 | 122 |
| given | natural | 5000 | 150 | 128 | 129 | 138 | 140 | 142 | 129 | 128 | 128 |
| given | attribution | 160 | 73 | 37 | 37 | 22 | 37 | 37 | 45 | 44 | 35 |
| given | attribution | 900 | 73 | 63 | 64 | 56 | 65 | 59 | 64 | 65 | 64 |
| given | attribution | 5000 | 73 | 67 | 67 | 69 | 70 | 69 | 68 | 69 | 68 |

At 900 tokens across each whole library, ordinary short passages and the speaker reader both returned **112/150** attributable answers. The counts matched in each of the five families. The candidate changed the opening on 13 of the 160 ordinary questions. Returning the entire highest-ranked document when it fit scored 116/150. Removing two transcripts of the same court proceeding that shared 89% of their substantial turns gave 111/149 for both short passages and the candidate, and 115/149 for whole-if-it-fits. The paired 95% interval versus the best ordinary reader was **-6.43 to 0.0 percentage points** after this exclusion. Two models were not called on this reader because it missed the predeclared natural-question threshold. Original-source and overlap audit · Overlap sensitivity · [Paired intervals](paired-intervals.json)

At 160 tokens on the extra attribution questions, whole-library ordinary search scored 33/73, the speaker tool 38/73, and the same excerpt selection with speaker identity ignored 36/73. Giving the tool a different turn's speaker for *ranking only* reduced it to 28/73. Every displayed name still matched the original speaker. This shows the choice of person can matter at a tight limit, though the gain attributable specifically to the correct speaker over simply ranking short turns was two questions.

With a 5,000-token allowance on ordinary whole-library questions, the large parent around the best passage kept the answer and speaker together on 133/150. Short passages reached 123/150. Short passages still returned the answer span somewhere more often, 143/150 versus 135/150. Returning a long contiguous excerpt can improve attribution while reducing the variety of relevant passages.

The speaker index added 6,176,768 bytes of local full-text indexes and 313,480 compressed bytes of addresses across the two libraries, and took 1.23 seconds combined to build after passage indexing. Primary median local retrieval and rendering took 10.8 ms with speaker-aware excerpts and 9.7 ms for ordinary short passages. Both averaged 899.9 source tokens. The original budget-fitting routine occasionally retried many excerpts that could not fit in the last few tokens, reaching 5.9 seconds for the slowest primary search with either method. All figures are local, excluding ingestion from per-query time. [Full metrics and per-family breakdown](results.json) · Per-question measurements

The tested releases supply speaker names and turn boundaries explicitly. Extracting reliable speakers from an arbitrary uploaded email, scan or script remains an independent ingestion question. The two collections and the equal family weighting also differ from the mix a customer might upload.
