# Reproduce the end-to-end default-reader comparison

The public command below launches a new Codex subscription session against the mixed library. It writes the model prompt, events, answer trace and any verified clickable table sources. The folder must be new. Add `--literal-citations` to run the earlier opening behavior.

```sh
.venv/bin/python scripts/ask_file_library.py \
    --corpus demo/default_citation_trial/fixture/originals \
    --model gpt-6-luna --folder /tmp/new-transit-answer \
    "What is the longitude and latitude in the sample record for stop BULLFROG?"
```

The following replay runs locally with no model requests. It checks frozen inputs, the original native events, library tool calls, file hashes, both blind evaluations, any adjudication, and the stored timing measurements.

```sh
.venv/bin/python demo/default_citation_trial/fixture/project.py --verify
.venv/bin/python demo/default_citation_trial/capture.py --tier luna --verify
.venv/bin/python demo/default_citation_trial/capture.py --tier sol --verify
.venv/bin/python demo/default_citation_trial/replay_reviews.py
.venv/bin/python demo/default_citation_trial/measure.py --verify
```

The saved experiment used the reader’s default library identity, which was the absolute corpus path at the time of capture. The offline reviewer supplies that historical identity when reopening sources from the current checkout. To verify a moved copy of the originals, pass `--corpus PATH` to `replay_reviews.py`.

`records/default-citation-trial-20261206/<tier>/<id>/trace.json` contains the ordinary reader’s source packets plus the answer, usage, model-accessible MCP calls and default source openings. Each question starts a new session. The opt-out repetitions are in `live-control/`. `reviews.json` retains the blind, condition-masked judgements. Each grade requires all requested facts and all material additional claims to be correct and directly supported. `summary.json` joins the results to the measured host overhead and provider tokens. Tokens include cached input as part of total input. The post-answer source opening makes no answering-model request.
