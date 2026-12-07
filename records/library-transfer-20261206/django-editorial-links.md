# Which sources did Django’s editors direct readers to?

The entire manual contained 683 original documents, 778,401 words and 2,577 resolvable cross-file references. We used all 46 standalone question headings in the FAQ. Every reader searched the complete manual under a ceiling of 900 tokens. The experimental reader began with 350 tokens of ordinary ranked passages and used up to two explicit references in that material to retrieve excerpts from the target sources. It returned one packet.

The original FAQ answer referred to another manual document on 13/46 questions. 4 were short answers directing the reader to one other source. A strict hit includes the original reference and at least one complete substantive introductory line from its own target. The factual necessity of each reference was outside the editorial study.

| Reader | Any strict target | All strict targets | Any strict target on short redirects | Found FAQ source on all questions | Mean source tokens | Median retrieval ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 190-token passages | 1/13 | 1/13 | 1/4 | 41/46 | 889.4 | 36.92 |
| 190-token passages plus nearby lines | 1/13 | 1/13 | 1/4 | 39/46 | 890.7 | 49.69 |
| 425-token passages | 0/13 | 0/13 | 0/4 | 36/46 | 892.0 | 23.73 |
| 425-token passages plus neighboring passage | 0/13 | 0/13 | 0/4 | 32/46 | 891.5 | 29.1 |
| Short and long passages | 1/13 | 1/13 | 1/4 | 42/46 | 891.1 | 72.29 |
| Same seed followed by remaining ordinary hits | 1/13 | 1/13 | 1/4 | 42/46 | 889.8 | 73.4 |
| Same seed followed by nearby lines | 1/13 | 1/13 | 1/4 | 41/46 | 890.3 | 74.19 |
| Same seed followed by explicit manual references | 6/13 | 6/13 | 3/4 | 40/46 | 890.2 | 79.57 |

The lookup followed a source reference on 20/46 questions, including 11/33 whose official FAQ answer contained no eligible cross-file pointer. Those expansions may refer to neighboring or unrelated material. All eight arms ran against the same locally pinned dense encoder and lexical search index.

| Paired comparison on linked questions | Wins | Losses |
| --- | ---: | ---: |
| 190-token passages | 5 | 0 |
| 190-token passages plus nearby lines | 5 | 0 |
| 425-token passages | 6 | 0 |
| 425-token passages plus neighboring passage | 6 | 0 |
| Short and long passages | 5 | 0 |
| Same seed followed by remaining ordinary hits | 5 | 0 |
| Same seed followed by nearby lines | 5 | 0 |

## How much of the direct FAQ answer remained?

The link reader deliberately opens introductory lines from the referenced destination, so its strict destination score measures whether the navigation mechanism worked. A separately frozen check measured what that choice displaced. It tested every substantive line of the original FAQ answer apart from headings and lines containing a resolved cross-file pointer, giving each question equal weight.

| Reader | Direct lines returned on linked FAQs | Whole direct body on linked FAQs | Direct lines returned on unlinked FAQs | Whole direct body on unlinked FAQs |
| --- | ---: | ---: | ---: | ---: |
| 190-token passages | 54.9% | 3/11 | 76.6% | 20/33 |
| 190-token passages plus nearby lines | 58.0% | 4/11 | 76.8% | 21/33 |
| 425-token passages | 61.9% | 5/11 | 73.0% | 21/33 |
| 425-token passages plus neighboring passage | 52.1% | 5/11 | 68.2% | 20/33 |
| Short and long passages | 75.5% | 6/11 | 77.7% | 20/33 |
| Same seed followed by remaining ordinary hits | 75.5% | 6/11 | 77.5% | 20/33 |
| Same seed followed by nearby lines | 75.5% | 6/11 | 79.2% | 22/33 |
| Same seed followed by explicit manual references | 66.4% | 5/11 | 76.7% | 20/33 |

**First gain against adjacent text, by frozen question ID.** Can I use Django with a preexisting database? [Original FAQ](https://github.com/django/django/blob/5b0c26e7f6165433e212b27939e6e7940e0eb471/docs/faq/models.txt#L45)

## Independent question audit

Across all 81 original standalone first turns in the available cloud, government and financial MT-RAG collections, 52 had multiple distinct files marked relevant. On 1 of those questions, an original reference passage actually contained an unambiguously resolvable URL to a second referenced file. Relevant files can contain equivalent answers. This benchmark cannot establish a broad factual-answer gain from following document links.

[Per-question comparison](django-editorial-links/comparison.json) · Direct FAQ answer retention · Frozen editorial protocol · Original-question URL audit
