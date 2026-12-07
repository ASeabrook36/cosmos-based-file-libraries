# Unfamiliar mixed-library panel

This panel contains 36 new English questions across 12 reading copies from six publishers. Each family contributes two documents and six questions. The corpus contains approximately 39,500 whitespace-delimited words. Index the files in `corpus/` together. The key, originals, maps and this documentation stay outside the index and outside the answering model's context.

The source selection began with document families and pairs of publications on overlapping subjects. The fixture author chose the questions by reading the published documents before seeing retrieval results. One question per family asks for information about both publications. The others mix everyday lookups, event sequences, motivations, table comparisons, deadlines and rule application. Some answers are stated in one sentence. The federal application and publishing questions paraphrase questions or tasks the publishers actually address. None came from a log of real users. No gold answers, question strings or fixture-specific tags were added to the reading copies.

| Family | Included reading copies | Interference a reader might encounter |
|---|---|---|
| Fiction | The first two chapters of Jane Austen's *Emma* and *Persuasion*, Standard Ebooks editions | Similar social settings and family names, motives distributed across dialogue and narration |
| Incident reports | NWS Burlington's December 2022 storm retrospective and NWS Des Moines's May 2024 Iowa report | Multiple events, weather hazards, times, observation stations and tornado tracks |
| Policy | OPM federal fact sheets on annual leave and compensatory time for travel | Similar language for accrual, use, time limits and separation |
| Economics | ONS UK consumer price inflation bulletins for January and February 2025 | Neighboring vintages, annual versus monthly rates, CPI versus CPIH and repeated table rows |
| How-to | Python Packaging Authority's packaging tutorial and dedicated TestPyPI guide | Separate test and live indexes, differing commands and overlapping advice |
| Application instructions | U.S. Copyright Office registration and preregistration FAQs | Distinct eligibility requirements, filing steps, deposits and notifications |

## Source fidelity

`originals/` preserves the HTML or XHTML bytes fetched for this panel on December 6, 2026. The URLs, SHA-256 digests, attributions and document boundaries are in [provenance.json](provenance.json). [source-map.json](source-map.json) maps each nonblank reading-copy line to the original filename, HTML source line and DOM XPath. The Austen excerpts are complete chapters. Other documents are article-body projections of complete archived pages, excluding site navigation and standalone images. Original paragraphs, lists, code and table cells are used without generated summaries. Rendering strips links and emphasis, flattens tables to text rows and does not expand merged cells. Some source prose embedded directly in complex HTML elements can be absent, and source encoding artifacts remain visible. The representation does not evaluate image reading, PDF layout recovery, scanned text, native spreadsheets, or production ingestion from arbitrary files.

Public-domain fiction is from Standard Ebooks, whose editions carry its CC0 dedication. The ONS copies contain public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). The two PyPA documentation projections are adapted from the Python Packaging User Guide, with their original source URLs in the inventory, and are distributed under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). The U.S. agency pages identify the NWS, OPM and Copyright Office as publishers. Original pages retain their attribution and notices.

## Reproduction and grading

From the repo root, the commands below require Python and lxml. These checks are fully local.

```sh
.venv/bin/python demo/library_transfer/fixture/project.py --verify
.venv/bin/python demo/library_transfer/fixture/questions.py --verify
.venv/bin/python demo/library_transfer/fixture/seal.py --verify
```

Every question carries a family, a descriptive task type and individually checkable factual claims. Each claim includes one or more exact line witnesses. All coordinates in a witness list are required together. An optional `alternatives` field supplies equivalent complete lists. A coordinate-only score measures retrieval of the keyed evidence. A human or blinded semantic grader should also credit any visible source that fully establishes the same facts, even when its wording or coordinates differ from the enumerated witnesses. The lock covers the source archive, projections, map, inventory, question key and reproduction scripts.

This is a small balanced transfer test, not an estimate of a typical customer workload. The books and other public texts may be familiar to a pretrained model, so evaluate support from the material actually shown. Nearly adjacent inflation bulletins deliberately share much of their content. Each family has only two documents from one publisher. There are no unanswerable or purely open-ended questions. Results cannot independently establish transfer to other publishers, whole novels, every language or enterprise-scale file collections.
