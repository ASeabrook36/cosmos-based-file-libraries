# Open the original sentence that identifies a pronoun

The reader keeps the original text in the index. The extra record contains two source addresses, the earlier sentence containing a possible name and the later sentence containing the pronoun. The relation is a model inference. An answer receives the two original excerpts and separately reopenable handles. It can inspect the words that support or contradict that inference. Every opening uses the same revision of the document.

The source trial contains two disjoint 48-file libraries. Each has released narrative extracts from Quoref and ordinary SQuAD articles. There are 190 original questions across them. The whole-library query receives only the original question. The secondary known-file query receives the file handle supplied by the benchmark. All readers receive the same title and share one underlying hybrid search over 100-token passages with 15 tokens of overlap. An additional pair of controls ranks 500-token windows with 50 tokens of overlap. A smaller passage locates the readable part of an oversized 500-token hit.

The source-only model uses the pinned DistilBERT encoder and bilinear weights released by the model author. Our decoder considers explicit third-person pronouns and name-like original strings, requires a score of at least 0.95 and a margin of at least 0.10 over a competing name. These are token-pair scores. The decoder and its thresholds are part of the tested implementation. If the ordinary opening already includes the proposed name, the reader returns its original response. If an inferred earlier sentence fits and the opened packet still includes its pronoun, the experimental reader puts that sentence in the packet. Physically preceding and displaced sentences provide matched controls. Each candidate uses the same total ceiling of 160 or 500 tokens. [Selection and decision rule](protocol.md) · [Model release](https://huggingface.co/mhaugestad/cross-boundary-coref) · [Quoref](https://aclanthology.org/D19-1606/) · [SQuAD](https://aclanthology.org/D16-1264/)

The study uses the public Quoref training/development ZIP and SQuAD 1.1 training JSON in the project’s local public-data cache. The selection script verifies their SHA-256 hashes, excludes overlapping prior sources and writes independently addressable neutral documents and questions. The scope exporter reveals only the benchmark file handle for the known-file sensitivity. Preparing evidence and evaluating the answer offsets are separate stages. Missing or ambiguous publisher offsets stay in the denominator.

Run these commands from the repository root. The visual encoder environment supplies CPU PyTorch, Transformers, safetensors and tokenizers. The project environment supplies the hybrid reader and scoring libraries. After loading the public data and weights, the commands run offline.

```bash
.venv/bin/python -m demo.library_transfer.prose_references.prepare
.venv/bin/python -m demo.library_transfer.prose_references.scope
.venv/bin/python -m demo.library_transfer.prose_references.weights
/private/tmp/library-public-bench/visual-encoder-env/bin/python demo/library_transfer/prose_references/infer.py A
/private/tmp/library-public-bench/visual-encoder-env/bin/python demo/library_transfer/prose_references/infer.py B
.venv/bin/python -m demo.library_transfer.prose_references.search A
.venv/bin/python -m demo.library_transfer.prose_references.search B
.venv/bin/python -m demo.library_transfer.prose_references.outcomes
```

Exact evidence coverage requires a published answer span in its original source. Quoref can require several distinct mentions. A correct name somewhere in the packet may still leave the reason for that answer unclear. Two independent, blind, source-only readers also check sampled referents and plausible alternative expressions. Their judgments and unresolved cases are retained. [Original benchmark and review files](../../../records/library-transfer-20261206/prose-references)
