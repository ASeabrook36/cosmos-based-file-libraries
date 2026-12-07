# Replay the governing passage model trial

From the repository root, replay both answering conditions and the blind evaluations locally. Each command reconstructs the held-out packets and compares their digest to the pre-answer lock. The replay verifies actual Codex completion events, model usage and answer text from compressed native logs. It makes no model calls.

```sh
.venv/bin/python demo/governing_passage_trial/run_models.py verify
.venv/bin/python demo/governing_passage_trial/grade_models.py
```

In `records/governing-passage-trial-20261206`, `packets.json` contains every question's original hits, paired source text, source coordinates and detector decisions. `freeze.json` identifies the reader, fixture, prompt, voting method dependencies, model choices and counterbalanced schedule. `answers.json` records each answer, native timing and token counts. `reviews.json` contains two blind reviews of every distinct answer/presentation and a deciding review of disputes. `sessions/` stores the original provider events and receipts for both answering and grading.

Both readers make one search and deliver one evidence packet before the answering model's single turn. Times in `answers.json` cover the Codex model process, including any transport attempts. They exclude the separate quota check, one-time index build, evidence generation and grading. `retrieval-timing.json` times local index building, paired evidence generation and its component phases. Both openings are generated together to equalize their available evidence. The recorded `input_tokens` include cached input and the Codex session wrapper. `output_tokens` include reasoning output where reported. The public `cl100k_base` tokenizer controls the amount of source text including addresses; the provider reports actual model usage independently.
