# When source context changed an answer

The first automatic reader gave the smaller model fewer fully supported answers on both fresh libraries. The stronger model answered almost every question correctly from ordinary passage search once a citation could span adjoining results. A retrieved table header sometimes supplied a missing unit. In a confirmation case the smaller model stopped searching after seeing added context and missed the source that defined two adjacent fields.

## Fresh passage and context comparison

Each figure counts complete answers. The main collection had 24 questions and the confirmation collection had 12. Each model answered every question twice per method. A controlled runner presented the MCP result to the model and submitted its chosen follow-up through the server. Both methods offered identical passage search and the same three possible follow-ups. Each query returned the same first three passages under both methods. The automatic reader could then append independently citable original text.

| Library | Model | Passage, strict | Automatic, strict | Passage, continuous citation | Automatic, continuous citation | Median time, passage → automatic | Model input change |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Main | GPT-6.2-Sol | 40/48 | 38/48 | 48/48 | 47/48 | 28.71 → 28.86 s | +4.8% |
| Main | GPT-6-Luna | 28/48 | 20/48 | 30/48 | 21/48 | 17.66 → 16.35 s | −3.5% |
| Confirmation | GPT-6.2-Sol | 22/24 | 21/24 | 24/24 | 24/24 | 32.04 → 26.38 s | +3.4% |
| Confirmation | GPT-6-Luna | 15/24 | 10/24 | 15/24 | 10/24 | 17.19 → 8.99 s | −33.2% |

A strict citation had to fit inside one delivered result. We independently regraded answers whose only invalid references combined adjoining or overlapping results. The continuous check verifies the frozen file hash and requires every line to have reached the reader. All 27 disputed main-library spans and eight of nine disputed confirmation spans met those conditions. Two blinded reviews and a third adjudicator where needed evaluated the content of the newly valid citations. All original strict judgments remain available.

Under the original strict citation check, 20 main questions tied for Sol, three favored passages and one favored automatic context. For Luna, 16 tied, seven favored passages and one favored automatic context. In confirmation, 11 tied and one favored passages for Sol. Eight tied and four favored passages for Luna. Each question can contribute zero, one or two passes per method. With continuous citations, the main collection had 23 ties and one passage advantage for Sol. For Luna, 15 tied, eight favored passages and one favored automatic context. The libraries were deliberately constructed to contain difficult policy cases.

Textual accuracy also helps explain the difference. On the main set, Sol gave all requested facts correctly in 48/48 passage answers and 47/48 automatic answers. Luna did so in 36/48 and 33/48. Confirmation was 24/24 in both Sol arms and 18/24 versus 15/24 for Luna. These figures relax citation support and additional-claim checks. They come from the original blind graders.

## Three cases a reviewer can reproduce

**Same code, two meanings.** The confirmation library asks what the two adjacent MR7 fields mean on a checkpoint entry. The station field means Marrow Reed. The tester field refers to Meter Rack 7. Luna ran a second search in both passage-only attempts and answered both correctly. With automatic context it answered from the first packet twice and failed both attempts. A station name, a tester name and a session site appear in related records. Giving the agent those records together pays off only if it can identify the columns and find the governing code key. The question is H08 in the confirmation library.

**A recovered unit needs a usable citation.** The main library asks for a creased parcel’s gross mass, unit and packaging. The value 0.91 occurs on the KY-259 row. The kilogram unit appears in the table heading. An introductory paragraph says the gross mass includes the wrapping and box. Passage search returned the row and paragraph on the first call. Automatic context added the heading. Luna gave the correct value and unit on both automatic attempts, but cited only the row and paragraph. Blind reviewers disagreed over whether citing a row also established its separately delivered header and awarded one of the attempts. One passage-only answer guessed the correct unit without receiving the heading. This case supports a concrete design for a table citation that can open the original row and its authoritative columns together. It provides weak evidence for a repeatable answer-level gain. The question is C20 in the main library.

**Two dashes carried different meanings.** In the independent reserve, the Glass Shelf ledger shows two blank date fields for Sella Mott. Readers must name both dates and decide what to do with the endorsement docket. Automatic context supplied the original header containing “Mark date,” “Docket date” and “Segment start.” Both Luna attempts identified the specimen’s mark date and the membership segment’s start date, then searched for the docket procedure and correctly placed it on hold. Passage-only and nearby-text attempts each passed zero of two. A separate pair using identical automatic packets passed one of two. This is a reproducible first-packet improvement and a promising answer example with visible repeat variability. The question is Z06 in the reserve scorecard.

## Original evidence and cost

A first query acquired every annotated source interval for 21 of 44 positive facts on main with plain passages and 22 with automatic context. Confirmation was 11 of 25 in both. An annotation can contain several ranges. Equivalent original evidence can still establish an answer. Across both repeats and all searches, two fully earned Sol facts and one fully earned Luna fact on main had at least one necessary annotated range available exclusively through an attachment. The same count on confirmation was zero for both models. Receiving an extra source range alone does not demonstrate a causal effect on the answer.

On main, Sol used 111 searches without context and 110 with it. Luna used 68 and 67. On confirmation, Sol used 58 and 56 and Luna used 34 and 29. The faster Luna condition also had lower accuracy. Model input includes repeated tool histories, wrapper overhead and provider-cached tokens. Local MCP timing, original source tokens and cached input are stored separately. The timing measurements reflect concurrent quota-backed workers and provider transport during this run. These runs used included, ChatGPT-authenticated Codex quota and local SQLite search. The recorded Azure spend was zero.

The public scorecards include every answer, review outcome, returned citation, query, packet hash, model input and timing. The acquisition files replay the queries and distinguish original passages from added source lines. The frozen synthetic inputs include author-approved answer keys and source audits.

- Main scorecard, source audit by trial, continuous-citation sensitivity.
- Confirmation scorecard, source audit by trial, continuous-citation sensitivity.
- [Frozen protocol](../demo/source_context/protocol.md), [released source libraries](../demo/source_context/libraries), [local MCP runner](../demo/section_discovery/evaluation/run_source_context.py).

## Edition joins and nearby text on the independent reserve

The revised reader looked for an original dated register linking two versions of a policy with the same title. On the consumed confirmation library it brought the correct first-impression F row and its applicability dates into the opening packet. On the eight new reserve questions, the earlier source called itself a yearbook leaf and the successor a winter edition. The reader recognized no eligible pair. Its packets were therefore identical to the first automatic reader on every possible query. We kept the two independently run conditions and the randomly interleaved nearby-text control.

| Model and scoring | Passages | Nearby text | Original automatic reader | Revised edition reader |
| --- | ---: | ---: | ---: | ---: |
| Sol, strict | 13/16 | 10/16 | 12/16 | 11/16 |
| Sol, continuous citations | 14/16 | 13/16 | 14/16 | 13/16 |
| Luna, strict | 6/16 | 4/16 | 9/16 | 7/16 |
| Luna, continuous citations | 6/16 | 4/16 | 9/16 | 8/16 |

The nearby reader filled 93.1% of the available supplemental source tokens on Sol’s actual queries and 91.2% on Luna’s. Passage-only and nearby-text retrieval both missed the Sella Mott docket in both Luna attempts. The two identical automatic policies differed by one or two strict passes across this small library. Independent model attempts, different reformulations and provider scheduling contribute variability even when the retrieval method is identical. Reserve evidence audit, continuous-citation grades.

## What counts as an edition in an unfamiliar library?

Three independent source authors produced 18 documents with conflicting instructions in identically titled manuals. One author distinguished versions by a filing color, one by an issue date and chapter, and one by the issuing branch and date. Separate question authors and an independent reviewer settled 24 questions before any retrieval. The register reader recognized zero edition pairs in these documents. Ordinary automatic context supplied every listed original span for 18 of 42 positive facts on the first search. Passages alone supplied 14 and nearby text 16. The register reader returned exactly the same originals as ordinary automatic context for every possible query in this collection. [Released source library and independent review](../demo/source_context/libraries/mixed).

| Mixed library, 48 trials per cell | Passages | Nearby text | Automatic context | Revised edition reader |
| --- | ---: | ---: | ---: | ---: |
| Sol, strict | 38 | 39 | 40 | 39 |
| Sol, continuous citations | 41 | 41 | 42 | 41 |
| Luna, strict | 27 | 23 | 30 | 25 |
| Luna, continuous citations | 27 | 25 | 30 | 26 |

Nearby text used 4,832 of 5,037 supplemental source tokens available on Sol's actual searches and 3,731 of 3,862 on Luna's. Sol gave every requested fact correctly in 41 passage answers and 43 automatic answers. Luna did so in 33 and 35. The two configurations with identical retrieval behavior varied by five strict passes on Luna. The ordinary automatic reader's three-pass lead over passages on this set falls within that observed repeat variability. Four-method scorecard, continuous-citation grades, source and cost audit.

We then developed a reader that can copy short differentiating lines from two originals with the same printed title. On two separate public-source libraries, it changed no packets. In the World Cube Association documents the version appeared in structured publisher markup. On a replay of 21 openings and 279 unique subsequent searches, the existing register reader, the new title reader and a simple first-lines control all returned identical results. The five native Office sources had no duplicate title at all. The same three readers returned identical evidence on 26 openings and 341 unique subsequent searches there. These public replays required no additional model generations. World Cube Association transfer, native Office transfer.

On the mixed collection used during development, the new title reader and copying the first two lines returned different evidence on ten of the 24 opening questions and 180 of 602 distinct reformulations. Both recovered exactly the same 18 annotated facts on the opening search. With the simple first-lines reader Sol passed 43/48 strict trials and Luna 29/48. With the new reader the scores were 41/48 and 23/48. Luna gave all requested facts correctly 33 versus 32 times. Much of its six-answer support difference therefore came from how it cited or qualified its answers. Trial scorecard, source and citation audit, all observed search queries replayed.

On the earlier confirmation library used to develop the edition rules, continuous support was 24/24 Sol and 10/24 Luna with the first automatic reader, 23/24 and 14/24 with the register reader, and 24/24 and 16/24 with the differentiating title reader. The last reader and the simple first-lines control returned exactly the same evidence in every observed search on that library. The mixed-library continuous comparison was 44/48 versus 42/48 for Sol and 29/48 versus 23/48 for Luna. Confirmation register trials, confirmation title trials, confirmation policy equivalence, mixed continuous grades.

## What happens when the assistant already has the evidence?

We selected all 11 questions for which either model had failed all four attempts under the initial strict rule, plus four randomly selected questions both models had always passed. Before generating answers, we froze the original passages listed by the question author. Each model received just those original lines with their authored headings, two attempts per question. The inputs contained no answer keys or generated explanations and offered no more searches.

Luna had eight questions it had failed on all four earlier attempts even after continuous citations were accepted. Given the preselected lines, it passed **13/16** attempts and gave every requested fact correctly in **14/16**. This identifies cases where better source selection could substantially improve the smaller model. Choosing questions after observing failure makes an improvement on later attempts more likely. On H01 it still failed twice to place a session scheduled for 12 September into the printed 2–12 September interval. It got the corresponding F action and caption location right both times. Each earlier Sol case had passed at least one of the four retrieval attempts once joined citations were recognized.

Across the four successful controls, Sol passed six of eight attempts and Luna seven of eight. Both models gave every requested fact correctly in all eight. Stripping down to the annotated lines can remove context or change citation behavior. Across all 60 new attempts, every remaining invalid reference included at least one original line outside the packet. The ceiling is a diagnostic on selected questions, and an unconstrained agent would still have to find this evidence itself. Precomputed packets and model answers, decision and review audit.

## When the native assistant chose a whole section

We selected 16 previously used questions by their original IDs and categories. The question and the first search result were identical within all 32 pairs. Every answer came from one fresh native Codex session with the local MCP server and at most four successful calls. Both configurations automatically returned the local original title, header and date lines. One also offered a section opener and a governing-context lookup.

| Model | Search pass | Optional depth pass | Correct requested facts, search / depth | Stayed with search / inspected governing rows only / used both tools | Median seconds, search / depth |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sol | 15/16 | 12/16 | 15 / 15 | 3 / 8 / 5 | 37.26 / 39.69 |
| Luna | 9/16 | 8/16 | 10 / 11 | 14 / 2 / 0 | 29.87 / 30.61 |

Sol’s five section reads each returned the entire authored section. All five accompanied a governing lookup. On C05 it opened the register, found the **correct** provisional seat hold to release, then made its answer conditional on an unrelated road-intake trial. The posted road calls listed a different venue that day. On two other questions Sol supplied the right requested fact but added a disputed date description or an unsupported condition. Luna tried to start a section on line 17 of a section that ended on line 16. It stopped after its initial search on 11/16 questions in each configuration. Its one paired win and two losses all came in sessions where it used search alone.

A depth lookup did find genuinely different evidence on H02. Luna cited the original handover table showing the dates of the revised public ledger. Its independent search-only answer also passed. Across all 16 question pairs per model, only one answer from each model cited lines delivered by a depth tool that the paired search-only session never saw. A local replay found five questions where an available first section page would complete an additional fact in the original annotation, and two where an initial governing lookup would do so, with one overlap. The two choices rarely converted those opportunities into additional supported answers in this panel. The comparison had one independent attempt per condition and question. Native scorecard and receipts, exact added lines and paired opportunity audit.

## What changed when the assistant could copy the next call?

On 16 different questions we compared the same three tools with and without suggested calls. The suggestions identified an exact original citation the assistant could inspect. All 173 successful requests replayed with identical original evidence under both configurations on the same sequence of calls. The suggested operation and a count of unseen lines were the only additions to a packet.

| Model | Ordinary / guided passes | Correct requested facts | Sessions using either depth tool | Median seconds | Total provider input |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sol | 12/16 / 14/16 | 14 / 15 | 16 / 16 | 45.41 / 45.27 | 1.43M / 1.30M |
| Luna | 7/16 / 6/16 | 8 / 9 | 1 / 4 | 34.24 / 31.63 | 619k / 798k |

Sol followed two suggestions exactly. On both questions those calls completed a previously missing fact in the author's annotation. Its two additional passes came on different questions. Luna followed one suggestion exactly and twice changed the optional argument while keeping the suggested tool and citation. It followed neither of the two suggestions that could complete a missing annotated fact. One ordinary Luna session timed out before returning any source or answer. Repeating only that failed session produced four calls, including a section read, and another failed answer. The ordinary Luna pass count stayed at seven. Its completed-session depth count became two in that sensitivity. Guided scorecard, every offered call independently executed, transport-timeout sensitivity.

The clearest missed opportunity was Willow Desk's 25 g packet on Z07. Luna found the winter release limit of 24 g and stopped. Its tool result offered the original section and said it contained one more nonblank line. That line instructed the desk to send the packet for repacking and then reweigh it. Luna's answer to hold the packet until it met the limit omitted both actions. Sol opened the section and gave both actions. [Original instruction at line 24](../demo/source_context/libraries/reserve/corpus/slips-02.md#host-session-allowance).

To test whether the server should automatically finish such sections, we froze a rule that can append at most two missing original lines and 600 bytes from the end of a short section. It recovered the Willow Desk instruction. On 36 other questions it added a suffix eight times. Seven suffixes were wholly outside the original evidence annotations, and none completed a missing annotated fact. The independent 16-question model panel had been selected before this screen. Six opening packets changed, and all six suffixes were outside the annotations. The same rule changed one of 21 World Cube Association openings, none of 26 GSA Office openings and none of 12 IANA openings. It completed zero additional facts on these public sets. Warm median local search time on the synthetic questions rose from 0.73 to 1.01 ms. The prespecified gate stopped this branch before any new model calls. [Frozen criteria and selection](../demo/source_context/short-tail-protocol.md), 95-question source screen.

## How much the result depends on the questions

Each triplet below counts questions won by the second method, won by the first method, or tied in fully supported answers with continuous citations. The range is the 2.5th to 97.5th percentile change in percentage points when resampling whole questions with replacement. Both repeats travel together. We computed the discrete distribution exactly. A zero-width range means every observed question had the same paired difference. It leaves uncertainty about other documents and model attempts.

| Comparison | Questions | Sol wins / losses / ties | Sol range, points | Luna wins / losses / ties | Luna range, points |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main, passages → automatic | 24 | 0 / 1 / 23 | −6.3 to 0 | 1 / 8 / 15 | −33.3 to −6.3 |
| Confirmation, passages → automatic | 12 | 0 / 0 / 12 | 0 to 0 | 0 / 4 / 8 | −41.7 to −4.2 |
| Reserve, passages → automatic | 8 | 0 / 0 / 8 | 0 to 0 | 3 / 1 / 4 | −12.5 to +50.0 |
| Mixed, passages → automatic | 24 | 3 / 3 / 18 | −10.4 to +14.6 | 5 / 3 / 16 | −6.3 to +20.8 |
| Mixed development, first lines → differentiating title | 24 | 0 / 2 / 22 | −10.4 to 0 | 1 / 7 / 16 | −22.9 to −2.1 |
| Native, search → optional depth | 16 | 0 / 3 / 13 | −37.5 to 0 | 1 / 2 / 13 | −25.0 to +12.5 |
| Native, ordinary depth → suggested calls | 16 | 2 / 0 / 14 | 0 to +31.3 | 1 / 2 / 13 | −25.0 to +12.5 |

The source library includes 45 synthetic documents, 68 distinct questions and 367 verified original ranges in their fact annotations. An independent audit rebuilt the outcomes for 1,216 controlled and native attempts from their selected blind claim verdicts, checked the 60 original-evidence attempts, and matched the offline viewer's answers and returned citations to the scorecards. The one additional native timeout retry remains a separate sensitivity. Among 5,061 accepted recorded decision and review receipts examined, two rejected Codex attempts occurred in the mixed title study. One returned an empty resource inventory and reported 53,393 input tokens and 263 output tokens. The other supplied no usage receipt. Neither contributed evidence or a verdict. Case IDs and intervals for all 13 comparisons per model, excluded provider attempts, [independent audit program](../demo/section_discovery/evaluation/audit_prose_results.py).

To replay the main scorecard against the source library from the repository root, run the following command. It reconstructs every passage packet through local MCP and verifies all 528 cited spans. It makes no model calls.

```sh
.venv/bin/python demo/section_discovery/evaluation/run_source_context.py replay \
  --study demo/source_context/libraries/main --work /tmp/fli-public-replay \
  --output records/local-context-main-20261203.json --name main \
  --protocol demo/source_context/protocol.md
```

The following command rebuilds the paired intervals and checks the original quotes, all 3,508 displayed answers, all 24,858 returned source ranges, report links and the offline archive. It also checks 1,714,722 physical cell positions against the four original historical GSA workbooks in the archive. Use the repository environment with its Excel dependencies for this physical check. To verify the earlier ZIP and South Dakota examples as well, extract the offline archive and pass its `originals/gsa` folder to `--original-workbooks` and its `originals/census/census25-chg.xlsx` file to `--census-workbook`. Public archive, [Office and native-client audit](../demo/section_discovery/evaluation/audit_final_source_studies.py)

```sh
.venv/bin/python demo/section_discovery/evaluation/audit_prose_results.py \
  --historical-cells --output /tmp/file-library-prose-audit.json
```
