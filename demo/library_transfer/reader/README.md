# Local retrieval reader

The reader indexes UTF-8 Markdown and text files recursively. Every result contains original source text, relative filenames, one-based line numbers, zero-based Unicode offsets within each line, and the SHA-256 digest of the file bytes. Use the offsets when a long line has been divided into smaller spans. Each rendered packet reports its cl100k_base token count, including filename/line labels and spacing.

Run from the repository root with the project Python environment. It needs NumPy, tiktoken (with cl100k_base available locally), and SQLite FTS5. Set library_ENCODER_DIR to a directory containing the pinned model.onnx and tokenizer.json specified in dense.py. Set library_ENCODER_PYTHON to a Python interpreter with onnxruntime, tokenizers, and NumPy. On the development machine both are available in the existing local benchmark cache. Inference uses the CPU. The optional SQLite cache contains content-derived embeddings and should follow the library's data-handling policy.

    .venv/bin/python -m demo.library_transfer.reader --corpus ./library --questions ./questions.json --output ./packets.json --stats ./stats.json --budget 900

The neutral question file is a JSON array of objects with id and question. To try a single question, replace the batch and output arguments with --query "your question" --arm structure. A supplied --cache path can reuse document vectors across restarts. Each timed query still computes its own embedding.

* **flat** ranks overlapping source windows around 190 tokens using MiniLM cosine similarity and SQLite BM25. Both indexes include the file label. On 82 historical questions, 35%, 52%, and 70% lexical weights recovered all required evidence in 59, 63, and 66 flat packets respectively. All arms use the winning 70% lexical weight. The common rank fusion uses a denominator of 12 plus the zero-based rank.
* **nearby** uses the same ranked windows and also offers the preceding and following two source fragments, within the same file.
* **structure** indexes smaller units inside source sections, the associated heading path, the first lines and vocabulary of each section, and an extractive profile of each document. It combines ranks from the unit, containing flat passages, section, and document with weights of 60%, 23%, 13%, and 4%. Original source headings may accompany the first two retrieved units. Markdown table rows can bring their original column headers.
* **aliases** optionally maps extra source-addressed search terms to units. Pass --aliases with an array of objects containing document, start_line, end_line, and text. The engine combines the structural score (62%) and strongest associated alias score (38%). The packet contains the original material exclusively.

All conditions deduplicate identical source fragments and enforce the same rendered evidence ceiling. On dense data they generally fill it. This implementation scores vectors exhaustively and stores its BM25 databases in memory. Timings measure a local in-process prototype, and the benchmark needs a separate deployment test for Cosmos scale.

For follow-up reads, call Engine.packet(question, arm, budget, document=relative_path), Engine.outline(relative_path), or Engine.open_section(document, section, revision, budget=900, start_line=None). The section read requires the source digest from the outline and rejects stale locators. Use one engine per active library, and close the engine and encoder when releasing it. A frozen corpus set should be immutable while the engine is in service.

Run the regression suite with .venv/bin/python -m pytest -q demo/library_transfer/reader/test_reader.py.
