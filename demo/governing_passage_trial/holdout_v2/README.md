# Second blind source panel

The second library contains two Common Paper standard-form agreements (Mutual NDA and Design Partner), two Kubernetes project policies (Version Skew and Deprecation), and two English Wikivoyage editorial articles (Listings and What is an article?). These documents, named organizations and questions differ from the first panel. Standard-form contracts and open-source governance materials stand in for private workplace libraries. The corpus is a deliberate small sample, with two documents per genre and two questions in each definition, exception and local-control stratum per genre. No observed performance determined question selection. The author had seen the initial panel’s retrieval failures; the new reader, its scores, and its retrieval output were not consulted.

Original publisher responses are retained byte for byte in originals/. The independently applied projection preserves author structure. For the two hybrid Markdown/HTML agreement sources it removes styling spans and turns authored section labels into Markdown headings, retaining the source’s nested clause numbering. The source line for every projected paragraph or heading is recorded. For published HTML it extracts the article body, normalizes whitespace and keeps headings and paragraphs. It resolves actual HTML anchor hrefs to this library’s indexed pages and heading IDs, emits ordinary Markdown links to those verified targets, and records every original href/local destination in provenance.json. Other URLs retain their visible text only. Both retrieval arms receive the same corpus. No relationship or missing target was invented. The archive and projection script allow each source line to be regenerated.

The exact predeclared fact witnesses are sufficient supporting source lines. Other equivalent evidence and paraphrases can support an answer. The clinical, legal-advice and production domains are outside this evaluation. Common Paper and Kubernetes documents are used under CC BY 4.0. Wikivoyage articles are attributed to their contributors under CC BY-SA 4.0, with permanent and history links through the archived publications. [Provenance](provenance.json) · [Fact keys](gold.json)

From the repository root, run the following offline.

```sh
.venv/bin/python demo/governing_passage_trial/holdout_v2/project.py --verify
.venv/bin/python demo/governing_passage_trial/holdout_v2/prepare_questions.py --verify
```
