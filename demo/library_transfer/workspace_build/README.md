# Build the reader before the questions arrive

This local comparison starts from the original files of two simulated workplaces. Each has one library-wide hybrid search. The ordinary readers can search 190- or 425-token passages, open nearby text, or read an entire first file that fits. The other readers can also open a source row with its headers, a field with its label, or a passage with its authored heading. One uses exactly the ordinary search hits. One also searches the original region labels.

The original corpus and all reader settings were sealed before releasing 208 official questions. All readers can use the original filenames and the same original text, including intact markup in text files and a common physical row projection for native workbooks. The source budgets of 900, 1,900 and 5,000 tokens include citation handles and filenames. The test checks which required source files and locally verifiable original evidence reached the reader. It does not generate answers.

[Study protocol](protocol.md) · [Original source reservation](../../../records/library-transfer-20261206/worksurface-input/readout.md) · [Native extraction and header audit](../../../records/library-transfer-20261206/workspace-build/intake-readout.md) · Frozen search code and inputs

[Held-out results](../../../records/library-transfer-20261206/workspace-build/evaluator/readout.md) · Runtime and index costs

## Local replay

Use the project's Python environment and local MiniLM encoder described in [the transfer reader](../README.md). From the repository root:

```sh
export PYTHONPATH=.:demo/library_transfer/eval:demo/governing_passage_trial
.venv/bin/python -m demo.library_transfer.workspace_build.freeze
.venv/bin/python -m demo.library_transfer.workspace_build.reader product_manager
.venv/bin/python -m demo.library_transfer.workspace_build.reader backend_developer
.venv/bin/python -m demo.library_transfer.workspace_build.evaluate score
```

The [source reservation](../../../records/library-transfer-20261206/worksurface-input/readout.md) includes commands for downloading the pinned public files into a fresh cache. The existing source-coordinate snapshots and freeze records can be reused. To reconstruct an absent local index, run `workspace_build.restore` for each persona using the same module prefix as above. Pass `--check-only` to reconstruct in a separate empty directory and validate every index artifact without installing it. The scorer can fetch missing public evaluator assets with `--download`. Reference materials reside in a separate evaluator directory.

After both full-library retrievals finish, rerunning each reader with `--scoped` provides the publisher's scenario folder for a separate comparison. The reader rebuilds the lexical collection and restricts vector candidates, row lookup, and cross-file destinations to the same folder. Run the scorer with `--mode scenario`. The [latency replay](costs.py) uses three shuffled, isolated warm-index runs and checks each returned text against its original receipt. All embedding and search operations use local CPU.
