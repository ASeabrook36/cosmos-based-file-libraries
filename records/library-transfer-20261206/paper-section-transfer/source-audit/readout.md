# Independent review of original question and evidence quality

One fresh source-only Codex reviewer assessed each question, all published alternatives, the paper title and publisher-marked source paragraphs. Twelve batches were independently replayed against their hashes. The reviewer saw no retrieval choices or generated answers. Keep all rows in primary results. The valid-only sensitivity is separate. A partial or unresolved reference can still accompany a defensible answer elsewhere in the paper.

| Sample | N | Valid | Partial | Contradicted | Ambiguous | Unresolved |
| --- | --- | --- | --- | --- | --- | --- |
| A | 36 | 27 | 5 | 1 | 0 | 3 |
| B | 36 | 28 | 5 | 0 | 0 | 3 |
| All | 72 | 55 | 10 | 1 | 0 | 6 |

## Flagged source references

| Sample | Question | Original source assessment | Source reviewer’s reason |
| --- | --- | --- | --- |
| B | How does PolyResponse architecture look like? | partial | The reference names a prior paper and the photo backbone but omits how PolyResponse represents context and replies and projects the photo features. |
| A | How does KANE capture both high-order structural and attribute information of KGs in an efficient, explicit and unified manner? | partial | The reference covers structural propagation but omits attribute-value embeddings and how the resulting representations are used together. |
| A | It looks like learning to paraphrase questions, a neural scoring model and a answer selection model cannot be trained end-to-end. How are they trained? | unresolved | The cited paragraph describes training for a prior neural translation model. It leaves the training of the three components in the question unestablished. |
| A | What benchmarks are created? | partial | The reference gives an accuracy definition and omits the reasoning-chain evaluations described for HotpotQA and MedHop. |
| B | What were their results on the classification and regression tasks | partial | Both references give the supported classification test F1 of 0.8099 and omit the requested regression result. |
| A | How is performance measured? | partial | The reference gives the ROC visualization and cross-validation procedure but omits AUC, the numerical measure used to compare models. |
| A | What are current state-of-the-art methods that consider the two tasks independently? | unresolved | The paragraph lists the named methods as state-of-the-art baselines but does not establish which treat the two tasks independently. |
| A | What are state of the art methods authors compare their work with?  | contradiction | The sole reference names LLVM for ISOT, while the cited paragraph identifies LSVM. Its LIAR baselines are supported. |
| B | Does the professional translation or the machine translation introduce the artifacts? | partial | “Yes” does not identify which translation methods introduce artifacts. The paragraph attributes the effect to both human and machine translation. |
| B | what keyphrase extraction models were reassessed? | unresolved | The reference describes preprocessing, and the supplied paragraph mentions three preprocessing levels without identifying any reassessed keyphrase extraction models. |
| A | Which components of QA and QG models are shared during training? | partial | The reference confirms parameter sharing but leaves out which QA and QG components are shared. |
| A | Do they compare to previous models? | unresolved | The paragraph reports comparisons against a newly built baseline using features similar to those in prior studies. It leaves open whether the authors also compared against previous models. |
| B | which chinese datasets were used? | unresolved | The supplied section heading contains no dataset details, so it cannot verify the cited Chinese Penn Treebank version. |
| B | Which models/frameworks do they compare to? | partial | Lines 30–31 establish three comparators. One alternative gives only MLP, and the other gives only Eusboost and MWMOTE. |
| B | What criteria are used to select the 8,640 English sentences? | partial | Line 17 calls for short, grammatically simple sentences and includes both emotional and neutral templates. The first alternative makes emotion mandatory, and the second omits these design criteria. |
| B | what NMT models did they compare with? | unresolved | The excerpts describe both named models but do not establish which models were used in the comparison. |
| A | Why is this work different from text-only UNMT? | partial | The reference gives the visual-pivot motivation but omits how the proposed method actually incorporates images through a shared feature extractor and uses cycle consistency. |
