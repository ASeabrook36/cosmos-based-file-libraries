# Cite the publisher's edition field

An archive can have several rulebooks with the same title and different edition labels printed immediately beneath it. The reader returns the original edition line from each relevant ranked document. An assistant can then check which edition it is quoting. The World Cube Association publishes a concrete example on line 3 of each historic English rulebook. [January 2024 source](https://github.com/thewca/wca-regulations/blob/e3964c4ac009abff19ca055ea0c113049747f52b/wca-regulations.md#L1-L3)

## Supported declarations

| Source form | Example |
| --- | --- |
| Standalone document masthead | `Edition: May 2026` |
| Complete source element | `<edition>May 2026</edition>` |
| Opening element with its field name repeated in visible text | `<revision>Revision: July 2025` |
| HTML metadata | `<meta name="version" content="1.2">` |
| Top-level scalar inside bounded YAML front matter | `edition: "Summer 2026"` between initial `---` delimiters |
| Top-level scalar inside bounded TOML front matter | `version = "2.0"` between initial `+++` delimiters |

The default field spellings are `version`, `edition` and `revision`. Each additional trusted publisher field spelling must be supplied explicitly with `--edition-field NAME`. The metadata scope ends at the first substantive text, lower-level heading or unsupported element. Footers, body examples, code fences and unrelated nested metadata do not furnish document-wide edition labels. A conflicting or unresolvable declaration produces no new evidence. YAML composition reads scalar source marks without constructing application objects. XML-like masthead elements and HTML meta attributes are treated as inert text. [Supported front-matter conventions](https://gohugo.io/content-management/front-matter/) · [Jekyll front matter](https://jekyllrb.com/docs/front-matter/)

The source window is limited to 48 lines and 12,000 characters. Attachments contain the actual bytes on the selected original line, with its filename, node, line numbers, heading path and source SHA-256. A date in an edition label identifies the publication. Establishing a rule's effective date still requires an applicable original statement. Each line comes from a ranked document when the question asks about an edition or date, or when multiple ranked documents share a title and declare different editions. The original passage ranking, tool schema and all supplement budgets stay fixed in this comparison.

The Dublin Core `hasVersion` field describes a related resource. The fixture suite verifies that such a relation does not become an edition declaration for the current source. [DCMI definition](https://www.dublincore.org/specifications/dublin-core/dcmi-terms/terms/hasVersion/)

## Run locally

```sh
.venv/bin/pytest -q tests/test_publisher_metadata.py
.venv/bin/python -m fli_demo.publisher_metadata_mcp --corpus /path/to/markdown --arm publisher_context --explain 'Which edition covers this request?'
```

Leave out `--explain` to run the read-only MCP server over stdio. The raw-source front-matter adapter processes the original Markdown-like source file. PDF, DOCX, provider-normalized HTML pages, multi-line XML trees, arbitrary YAML/TOML structures and a hosted artifact lifecycle each need a separately verified source-coordinate adapter.

## Qualification

A separate tool-disabled author composed 12 positive and 12 negative fixtures before the implementation saw any fixture. The first frozen implementation identified all 24 expected line/value pairs after deterministic shuffling. An additional malformed-field conflict guard and 17 direct negative cases were then added. The final tests also exercise five Unicode/configured-key representations, reject ambiguous or unrelated fields, verify CRLF source bytes and hashes, enforce the existing supplement caps and exercise the common MCP schema using actual stdio. [Independent fixtures](fixtures.json) · [Author receipt](author-receipt.json) · [Tests](../../../tests/test_publisher_metadata.py)

The prior WCA opening audit was already visible when this reader was designed. Treat its WCA comparison as development evidence. On the 21-question WCA set, sources exposing an edition in the opening answer packet rose from three questions to all 21. All labeled source ranges were present for 16 of 33 positive claims, versus 11 before. Substantive rule coverage in the requested document stayed at 16 of 33. Some questions still opened the wrong book or missed the relevant clause. Prospective WCA opening · Development-arm opening


On those 21 original WCA searches, publisher fields added 714 serialized response tokens total compared with the previous reader, using the same 107 extra source ranges. This is 34 additional tokens per opening on average. The local warm median moved from 0.924 to 1.036 ms and p95 from 1.623 to 1.783 ms across 168 measured queries per arm. All 76 previously used questions from the other five libraries returned exactly the previous reader's packets. Their originals lack eligible declarations. [Local timing and token measurements](../../../records/local-publisher-metadata-cost-20261203.json)
