# Source and evaluation provenance

The twelve Markdown files are normalized reading copies of the Git project's Git 2.53.0 manuals. Git's authors and contributors own the upstream material. The bundled upstream license accompanies these copies. The [source inventory](sources.json) identifies the tagged upstream AsciiDoc and the published manual for each file. Each checksum identifies the exact bytes used here.

The [originals archive](git-originals.zip) contains the twelve complete locally installed HTML documents, their twelve AsciiDoc files and the available top-level AsciiDoc includes. Homebrew distributed these files with Git 2.53.0 (formula revision 1). The linked upstream tag contains additional AsciiDoc includes required to rebuild the original HTML. Reproducing the experiment uses the bundled Markdown and needs no network or upstream rebuild.

## Normalization

The reading copies use the authored heading levels from the manual body and the original document title. Prose occupies one line per source paragraph. Definition terms and titled examples use bold Markdown, ordered and unordered list entries preserve their order, and preformatted blocks retain individual lines. The conversion omits webpage styles, browser metadata, and the generated page footer. It normalizes whitespace and removes zero-width spaces from the visible prose.

The [line map](html-lines.json) maps every 1-based Markdown line to the starting line of its element in the archived HTML. All lines within a preformatted block map to the element start. The copied Markdown provides the exact line ranges cited and scored. The [verification receipt](verification.json) records a second extraction that compares the original visible character stream against the reading copy for each manual. All 145,632 non-whitespace characters matched after accounting for markup and presentation. This check concerns textual content and ordering.

## Held-out questions

The author selected these manuals and froze 24 questions before viewing retrieval rankings, generated descriptions or model answers. The four question groups cover unnamed discovery, comparisons across files, narrow lookups and missing answers. All eight cross-document questions bind claims to at least two distinct originals. Some comparison questions explicitly name the operations being compared. The Git workload has one coherent topic, one version and similarly worded options. Prior model knowledge of Git is plausible. Grounded scoring requires evidence returned to that answerer for substantive claims.

The [question file](../evaluation/questions.json) contains only IDs and question text. Keep the [gold file](../evaluation/gold.json), [freeze manifest](../evaluation/manifest.json) and this provenance directory out of the retrieval index and answering context. Four missing-answer questions each designate an abstention claim. Their nearby citations identify the manual's scope. A relevant passage or an unsuccessful search alone cannot prove corpus-wide absence. The verification receipt records the full-corpus check and the author’s interpretation.

Run the following command from the repository root to verify the complete source texts, question and gold hashes, exact supporting line ranges and recorded absence lookups. It uses the Python standard library and reads only bundled files.

```sh
python3 demo/section_discovery/provenance/verify_source.py
```
