# Build only the indexes the local reader uses

Conditional indexing cut new embeddings by 59–74% against the earlier mixed reader while preserving search and source opens. On a separate native answer comparison across 16 named files, the single response with passages and nearby text gave 26 fully supported answers across both models, compared with 21 for the detailed tools and 20 for the compact tools.

Both deployments serve the same compact and detailed local MCP tools. The production entry point embeds ordinary passages, while keeping exact source locations for table, section and original-block reads. It adds an endpoint scoring index when the authorized files contain a resolvable link between distinct searchable blocks. The index retains all ordinary competitor passages used in the reference ranking.

| Library and build | Installed embeddings | Index slots | Dense + search-index bytes | Embedding cache bytes | Cold seconds | Warm seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 public files · frozen | 1263 | 1545 | 2,373,120 + 1,081,344 | 2,670,592 | 206.47 | 0.98 |
| 16 public files · production | 330 | 330 | 506,880 + 339,968 | 704,512 | 62.47 | 0.84 |
| 6 mixed originals · frozen | 758 | 862 | 1,324,032 + 425,984 | 1,597,440 | 81.04 | 1.06 |
| 6 mixed originals · production | 309 | 410 | 629,760 + 237,568 | 659,456 | 54.17 | 2.41 |

The 16-file installation covered privacy policies, nondisclosure agreements, Social Security and Veterans Affairs pages. These source files had no eligible local link. The mixed original directory contained two real GNU manual pages alongside a workbook, Word table, prose and release notes. It retained all 13 eligible links. Each build received an empty embedding cache for cold installation. Warm measurements immediately followed the two cold builds, in reverse order. Index bytes include the dense arrays and serialized SQLite full-text indexes. The persistent embedding cache is reported separately. Original files, parsed objects and process overhead are outside these byte counts.

16 public files required 73.9% fewer new embeddings and 75.5% fewer indexed bytes.

6 mixed originals required 59.2% fewer new embeddings and 50.4% fewer indexed bytes.

Against an ordinary passage index, the 16-file reader uses exactly the same 330 passage embeddings and also retains a source-location map. The six-file reader uses its 122 ordinary passage slots plus 288 optional endpoint slots to rank verified links. Of those 288 slots, the local cache reuses 101 text embeddings. The other 187 are additional unique texts.

| Queries with matching evidence and locations | Queries | Exact source reads | Option pages | Median handler ms, frozen / production | Mean full reply bytes, frozen / production |
| --- | ---: | ---: | ---: | ---: | ---: |
| 16 public files | 96 | 423 | 34 | 37.0 / 32.6 | 11,701 / 11,701 |
| 6 mixed originals | 12 | 96 | 9 | 30.3 / 59.5 | 21,883 / 21,881 |

Separately, all 16 individual active-file snapshots reproduced the registered 440-token detailed and compact openings and 1,200-token ordinary nearby control. The complete detailed search payload matched after removing its live timing fields and their derived size. The compact SDK-visible message and all tested follow-up replies matched byte for byte using the same session reference prefix. Full search JSON lengths can vary by a few bytes with the printed timings.

16 public files reopened 457 physical HTML units and 0 verified source/target combinations. Both builds preserved the status of all 0 unavailable source links. Original HTML byte slices and revisions matched.

6 mixed originals reopened 636 physical HTML units and 566 verified source/target combinations. Both builds preserved the status of all 262 unavailable source links. Original HTML byte slices and revisions matched.

| Compact stdio queries | Timed pairs | Median round-trip ms, frozen / production | Mean request bytes | Mean reply bytes, frozen / production | Visible bytes, frozen / production |
| --- | ---: | ---: | ---: | ---: | ---: |
| 16 public files | 288 | 31.5 / 24.1 | 257 | 3,543 / 3,544 | 2,390 / 2,390 |
| 6 mixed originals | 36 | 20.8 / 21.3 | 217 | 4,605 / 4,605 | 3,245 / 3,245 |

Query times cover warm in-process MCP dispatch, ranking, source checks and reply creation. The same query and mode ran on both servers in alternating order. The separate compact stdio measurements include JSON serialization, transport, decoding and three measured repeats after warm-up. Timing came from a shared development Mac under load. Embedding counts, index lengths and verified source bytes are reproducible. The two installations establish savings relative to the experimental mixed reader. The tabulation measures local installation and retrieval.

[Reproduce the local MCP demo](../../demo/library_transfer/linked_tables/html_demo.md) · [Public installation](mixed-production/cost-public.json) · [Mixed installation](mixed-production/cost-linked.json) · Paired search and physical source receipts · [Repeated compact stdio measurements](mixed-production/stdio-timing.json)

## Did the compact tools improve answers?

Sixteen fresh, named-file questions covered four privacy policies, four nondisclosure agreements and eight Social Security and Veterans Affairs pages. Two models received the identical opening evidence with detailed or compact MCP tools and up to two additional actions. Each action could open at most 380 original tokens. Ordinary passage search with nearby text could spend the full 1,200-token limit in one response. Each answer had to be correct and supported by what that model actually received. Two blind reviews of all 96 answers were followed by nine third-review adjudications.

| Model and reader | Supported / 16 | Correct / 16 | Mean original tokens | Mean visible tokens, first use / amortized | Mean provider input, gross / uncached | Mean output | Median native seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Luna · nearby | 13 | 15 | 1097 | 1,232 / 1,232 | 12,485 / 3,813 | 167 | 174.5 |
| Luna · detailed | 9 | 13 | 435 | 2,327 / 2,066 | 28,065 / 6,505 | 228 | 102.0 |
| Luna · compact | 8 | 12 | 548 | 992 / 874 | 30,559 / 6,655 | 227 | 151.5 |
| Sol · nearby | 13 | 14 | 1097 | 1,232 / 1,232 | 20,181 / 3,149 | 308 | 17.3 |
| Sol · detailed | 12 | 13 | 596 | 2,816 / 2,555 | 48,360 / 8,000 | 393 | 25.5 |
| Sol · compact | 12 | 13 | 646 | 1,131 / 1,014 | 41,806 / 7,934 | 308 | 21.2 |

Visible tokens include the issued prompt, SDK replies and tool arguments. First use charges one copy of the schemas and instructions. The amortized calculation spreads setup over 16 questions. Provider input includes the Codex runtime and previously supplied context on later turns. The table reports the accepted trials and elapsed time across their transport retries. Forty-one attempts recorded provider rate limits, particularly affecting Luna. The local stdio timings above measure retrieval and transport independently of that wait.

Against detailed, compact had 4 supported-answer gains and 5 losses across 32 paired model/questions. The change was -3.12 percentage points (95% file-cluster bootstrap -21.88 to +15.62).

Against nearby, compact had 3 supported-answer gains and 9 losses across 32 paired model/questions. The change was -18.75 percentage points (95% file-cluster bootstrap -40.62 to +0.00).

On the ten questions with responsive source keys, ordinary, detailed and compact scored 10, 6 and 5 for Luna, and 8, 8 and 8 for Sol. Three keys received independent source verification and a study author reviewed the other thirteen before answers or grades were complete. The primary result includes all 16.

### Actual tool and retry costs

| Model and MCP interface | Successful original reads / option pages | Failed matched actions | Mean measured first-use wire tokens |
| --- | ---: | ---: | ---: |
| Luna · detailed | 2 / 0 | 7 | 4,801 |
| Luna · compact | 11 / 1 | 0 | 2,177 |
| Sol · detailed | 14 / 0 | 8 | 5,953 |
| Sol · compact | 19 / 2 | 0 | 2,581 |

The matched-action gate refused 15 detailed requests. Direct replay against the actual API rejected seven, all from Luna. Six supplied the wrong file identifier and one supplied a stale revision. The remaining eight were legitimate Sol requests for a different line inside the advertised region. All eight returned original evidence different from the fixed-anchor choices. Compact issued no invalid requests. The fixed-action comparison therefore understates the flexibility available to the real detailed interface.

The strict single-response protocol archived 14 completed Sol attempts that queried an empty tool inventory across four ordinary-control questions. These inventory requests returned no source content. Independently grading the first completed reply in those four cases still gave ordinary 13/16 on each model and the same 3 gains and 9 losses for compact. The other 92 grading cards were reused exactly.

| Sol ordinary-control accounting | Mean gross / uncached input | Mean output | Median seconds |
| --- | ---: | ---: | ---: |
| Strict accepted response | 20,181 / 3,149 | 308 | 17.3 |
| First completed response | 23,880 / 3,896 | 318 | 17.4 |
| Every actual attempt | 69,692 / 7,604 | 759 | 18.2 |

With all discovery exclusions charged, the Sol ordinary-control mean elapsed time was 33.8 seconds. Provider counts come from completed native usage receipts. Excluded-attempt time uses the creation and final-write times of the original event log.

### Optional line selection

The separate compact `html_flexible` surface lets a model select a displayed reading-view line using its short source reference. The reference keeps its file, revision and region. Original HTML byte ranges, worksheet addresses and Word locations identify the native source. Calling the same reference without the optional line returns its original default. Across all sixteen menus, showing the applicable range added 14.8 visible tokens on average and 51 one-time schema tokens. All eight Sol line choices reopened identical text, ranges and revisions over real stdio. Their impact on new model answers is unmeasured.

The shorter protocol reduces wire and visible context. In this paired trial the ordinary nearby response produced the most supported answers. The ingestion and storage savings above come from eliminating unused ranking indexes while preserving the source operations.

[Complete native study](mixed-mcp-native.md) · [First-completed answer sensitivity](mixed-mcp-first/outcomes.json) · Actual source-call replay · Optional line verification
