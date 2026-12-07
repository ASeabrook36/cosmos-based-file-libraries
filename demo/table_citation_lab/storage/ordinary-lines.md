# Keep the evidence behind an ordinary line citation

The answering model can cite `[subaru.md:L9-L10]` in its usual way. The application saves the original answer and its binding. The evidence archive stores the citation's original character offsets, exact reference, hashes of the answer and binding, and a permanent target for each cited row. When the user opens the citation, the archive returns the original two rows and their column headers, even if the library has since published a new revision.

## Open a real answer’s evidence

Sol answered the transfer study’s question about highway mileage for a 2008 Subaru Forester AWD, 2.5 litres, manual (M5). The same configuration appears twice. The source shows 27 highway mpg for fuel code `r` and 25 for `p`. The saved answer uses one ordinary two-row citation. From the repository root, open it in the published local archive.

```sh
data=records/table-citation-lab-20261206/storage/ordinary-line
click=lineclick-0b16f9e45d621b44391e5f6d7f310ea12fc4fcb6c5bcc820d0d67aead183b49d
.venv/bin/python -m fli_demo.ordinary_line_archive --db "$data/example.sqlite" --library-id mileage open "$click"
```

The result includes the original row range and header, the two canonical row targets, the displayed reference and offsets in Unicode code points. The recorded opening takes five local point reads to load the retained link, current source-revision access, one shared header and both individual rows. The archive groups all reads for this result in one SQLite transaction. The frozen trial’s answer, exact search and query results reproduce the public example. Original answer and binding · Verified opening

## Recreate the retained link

```sh
.venv/bin/python -m fli_demo.ordinary_line_archive --db ./retained-lines.sqlite --library-id mileage save \
  --corpus demo/table_citation_lab/autolink/fixture/mileage/originals \
  --binding "$data/binding.json" \
  --search 'Does specifying the 2008 Subaru forester awd, 2.5 litres and manual(m5), uniquely determine highway mpg? Give the listed possibilities and their fuel codes.'
.venv/bin/python -m fli_demo.ordinary_line_archive --db ./retained-lines.sqlite --library-id mileage open "$click"
.venv/bin/python demo/table_citation_lab/storage/ordinary_example.py --verify
```

In a running application the original answer client already holds the search results. Call `archive.save_lines(client, binding)` on that client. When an archivist runs in a separate process, repeat each original query with `--search` so the freshly verified eligible links can be checked against the binding. Persist the returned link IDs with the application’s answer. Every link ID pins its original offsets and source targets. A different library, altered offsets, a substituted source, an unseen row, or an unresolved mismatch during replay causes publication to fail. Multi-document saves are atomic and idempotent. Each retained link reuses the original shared archive’s row item, header, library partition and revision access decisions.

## Access scope

The archive stores and returns evidence only for source-verified Markdown links. It stores the SHA-256 of the original answer and never stores its narrative. The caller retains its own unchanged answer text, authorizes its display, and can compare its UTF-8 SHA-256 before applying the saved offsets. An unbound citation in the user’s narrative receives no retained link. A binding that contains any Office link is rejected as a whole. The native Office reader separately preserves physical cell geometry.

Opening one retained link checks access to that source revision before returning its reference, offsets, row or header. Revoking a revision blocks new opens of all old ordinary and compact citations that share its revision. Local operator controls and the optional live `allow_revision(library_id, document, revision)` policy are shared with the original archive. Opening an authorized link reveals only the selected source. Evidence previously exported into a file remains in that copy. [Archive layout and retention assumptions](README.md)
