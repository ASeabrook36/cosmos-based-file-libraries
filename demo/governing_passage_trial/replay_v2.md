# Replay the independent second panel

Run the following from the repository root to rebuild the revised reader's results and verify all native answer and reviewer receipts locally. The verification commands make no model calls.

```sh
PYTHONHASHSEED=0 .venv/bin/python demo/governing_passage_trial/run_v2.py verify-answers
PYTHONHASHSEED=0 .venv/bin/python demo/governing_passage_trial/run_v2.py verify-grades
```

Records for this panel live under `records/governing-passage-trial-20261206/transfer-v2/`. The original primary run lives directly in its parent directory. Both panels use the same serialized evidence presentation, answer prompt, timing definitions, two Codex models and blinded voting procedure. The second panel's `design.json` was written before ranking its new files. The answer packet lock and raw native receipts allow a full offline reconstruction of what every answering and reviewing model received. [Second-panel protocol](protocol_v2.md) · [First-panel replay guide](replay.md)

To repeat the separate warm local timing check, use `.venv/bin/python demo/governing_passage_trial/time_v2.py --verify`. It verifies that every displayed card is byte-identical to the stored one. The nearby comparator receives its already determined budget and performs the search and nearby expansion on demand. The released governing code also performs the nearby work needed to match the two cards. The median difference includes that experimental matching overhead. Wall time varies by run.

Use the fixed Python hash seed in those commands for the offline diagnostic labels. C15's selected sentence contains two referenced defined terms with tied scores. The order of term iteration can change which term appears in the log. Both choices identify the exact same source characters and deliver the same model-visible text. Run `.venv/bin/python demo/governing_passage_trial/hash_replay_v2.py --verify` to reproduce the cross-seed check.
