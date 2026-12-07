# What a larger rulebook excerpt could recover

Two extra lines on each side of the initial passages recovered the same annotated rule text as opening every corresponding authored section. Both recovered two more of the 33 positive claims. Five other claims needed another section of a document already ranked. Ten required a document absent from all three opening hits. This measure requires the complete annotated rule text in its named edition. An equivalent citation can support some answers.

| Opening evidence, 21 questions | Claims with all annotated rule lines, out of 33 | Claims with those lines and all annotated edition labels | Median original source bytes per question |
| --- | ---: | ---: | ---: |
| Three original passages | 16 | 11 | 3,143 |
| Passages with publisher edition fields | 16 | 16 | 3,503 |
| Two nearby lines on each side | 18 | 12 | 5,043 |
| Six nearby lines on each side | 18 | 12 | 7,283 |
| All lines in the three passages’ sections | 18 | 12 | 15,517 |
| All lines in every ranked document | 23 | 23 | 200,678 |

The nearby-line check stays inside the section of each ranked passage. Full-section and full-document rows enumerate the original lines reachable under those assumptions. The last two rows have no transport budget. Model accuracy and generation time require separate trials. Source byte counts include line endings and deduplicate overlap within a call. Reproducible coordinate measurements

Two examples locate the opening gains. The 2025 rules place the patterned-sticker exception beside the ordinary puzzle-color rule. Nearby lines supplied the condition the short opening excerpt missed. The second gain concerned a competitor’s unsigned Fewest Moves solution. A short expansion recovered the January 2024 guideline about an omission already discovered during grading. The January 2025 permission to supply the missing name appears in a different book, and its line was already present. [Puzzle color and approval](https://github.com/thewca/wca-regulations/blob/7d7a27dd1b878853bed4f9b89aa34bd8a443dfde/wca-regulations.md#L131-L134) · [2024 grading guideline](https://github.com/thewca/wca-regulations/blob/e3964c4ac009abff19ca055ea0c113049747f52b/wca-guidelines.md#L230) · [2025 identification rule](https://github.com/thewca/wca-regulations/blob/7d7a27dd1b878853bed4f9b89aa34bd8a443dfde/wca-regulations.md#L554)

The same comparison was repeated on every query the models actually issued. The four reader setups generated 336 answer trajectories and 383 distinct query strings. Each recorded reformulation was replayed under all four readers with the original three passages held fixed. The previous automatic reader and the governing-register reader produced identical packets on all 383 queries. Across 528 positive claim instances, opening all the matching sections found a complete named-edition rule beyond a six-line neighborhood only once. The two models chose different reformulations, so this replay holds their choices fixed and describes the evidence that those particular queries could reach.

Run the local analysis against private answer receipts after rebuilding the source files. The output contains question IDs, query digests and scope counts. It publishes no rulebook text.

```sh
.venv/bin/python demo/source_context/public_rulebooks/section_opportunity.py \
  --study "$wca_study" --primary-work "$wca_primary" --development-work "$wca_publisher" \
  --output /tmp/wca-section-opportunity.json
```
