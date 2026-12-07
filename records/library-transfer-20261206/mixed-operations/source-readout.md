# Finding a source that can do the requested work

Ordinary hybrid search put a relevant source in its first three results on **40 of 48 questions**. Both readers received the same search hits. The difference was what an agent could do with a hit. A software manual could list editions actually present in its series, a table could calculate across its original rows, and an article could reopen the surrounding prose. None of the 48 searches was given the intended filename or a question-type label.

| Question family | Questions | Relevant source ranked first | Relevant source in first three | Whole relevant source available within the reading allowance |
|---|---:|---:|---:|---:|
| Prose | 16 | 10 | 12 | 0 |
| Tables | 16 | 13 | 15 | 14 |
| Edition history | 16 | 11 | 13 | 4 |
| All | 48 | 34 | 40 | 18 |

Ingestion attached a table or edition action to the correct source for **28 of the 32** questions in those two families. A source audit then found that the existing table calculator could directly deliver the requested result on **six of 16** questions. Several others asked for names or lists, which a numeric result could not supply. Fourteen of the 16 table questions also offered a fair test of reading the complete table. Sealed per-question hybrid results · Which questions the calculator could answer

The first library contained 70 source records, including legislation, Wikipedia tables and encyclopedia articles. Hybrid search found a relevant source in the first three on 21 of its 24 questions. The second contained 197 source records, including software editions, native SQL tables and papers. Search reached 19 of 24. Together these are 211 editions, 24 tables and 32 prose sources with about 7.3 million characters of searchable text. The common passage index used 5,334 windows at 425 tokens. The 190-token control used 11,819. An individual database table counts as one source record. First library · Second library

Keyword-only search also reached 40 of 48 overall, with a different distribution across the libraries and document families. Ordinary hybrid ranking at 425 tokens took a median 3.7 milliseconds after the query vector was available. That timing excludes encoding, packet construction, and model response time. Table and edition routing took no additional passage vectors. Compact descriptors and connector manifests added about 31 KB and 95 KB respectively in the two libraries. Keyword-only search · Measured implementation and storage costs

The two-model answer experiment uses 48 reserved question wordings and seven reading methods. Five direct controls cover ordinary passages, neighbors and the complete top source when it fits. Two interactive readers can finish immediately. One also has the table and edition actions. Graders check whether the final answer is complete and supported by what that model saw. Some original questions presumed an active file, and the edition questions come from a benchmark whose authors generated the questions. The balanced sample does not estimate the prevalence of these tasks in a customer library. [Study design](../../../demo/library_transfer/mixed_operations/protocol.md) · [How calls and evidence are charged](../../../demo/library_transfer/mixed_operations/controller-protocol.md)
