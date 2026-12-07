# Compare verified reading menus on new public files

The trial uses forty untouched historical sources. Sixteen privacy policies and sixteen original government pages have independent user questions. Eight additional agreements have published legal classifications. The models know which file is active. Each interactive model sees the same three short hits and can make two requests to the same MCP tool. One interface lists general capabilities. The other gives the available operations and original source-token price for each particular hit. The flat and nearby one-response controls have the same 1,200-token ceiling and active file.

## Replay an original question

Run these from the project root. The viewer reads frozen local artifacts. Source reads use the same request handler, revision checks, token accounting and failure handling used by the live stdio server.

```bash
.venv/bin/python -m demo.library_transfer.menu_replication.show --list
.venv/bin/python -m demo.library_transfer.menu_replication.show 51f442cea5 --arm static
.venv/bin/python -m demo.library_transfer.menu_replication.show 51f442cea5 --arm verified --open H1 section
.venv/bin/python -m demo.library_transfer.menu_replication.show 4e6207 --arm flat
```

The first example is a general question about a historical VA benefits page. H1 begins with the original heading. Opening its section completes text cut off in the initial hit. The second is a privacy question about who can access an app user's information. Ordinary passages return original policy text beyond what the two reads from the initial anchors can reach. These are differences in source availability. The optional `--answers` argument shows what each actual model said after all blinded reviews and quota checks have finished.

The source side is kept separate from both genuine reader stages. The [preregistered protocol](protocol.md) states the selection and comparison rules. The source reach audit enumerates every legal two-read path. The independent source audit checks historical references. For offline receipt verification after completion, run the following commands.

```bash
.venv/bin/python -m demo.library_transfer.menu_replication.run interactive verify
.venv/bin/python -m demo.library_transfer.menu_replication.run ordinary verify
.venv/bin/python -m demo.library_transfer.menu_replication.report
```
