# Public time-zone source transfer

These are excerpts from primary IANA data releases 2026e and 2026f and the publisher's 2026f compiler manual. Questions concern the named release’s encoding. In particular, a reconstructed historical value in Brazil is a fact about that version of the database.

The corpus has one document per release and contributing data file, plus the upstream manual’s original field definitions. The regional records include all zone rows, continuations and named rule rows needed by thirteen preselected locations. The place and compatibility tables retain the corresponding records. The release notes include their own heading and the published changes to past and future timestamps. An H1 identifies the actual member and release. Subheadings come from native record types/names or source headings. Pipe separators and Markdown grouping make the native tabular fields readable. The projection preserves blank continuation cells, original order and original values.

The selection intentionally includes a publicized release change. Questions were written without retrieval output or models' trial answers. Several questions share a zone or release contrast, making a question count larger than the number of independent policy changes. Some time calculations require combining a standard offset with a seasonal rule, or determining which side of a clock change contains a UTC instant. Knowledge of the file format and arithmetic can affect the result. The scoped data excerpts also differ from an application that uses a full zoneinfo compiler at query time.

The three publisher archives and exact SHA-256 hashes appear in [sources.json](sources.json). [The source-coordinate map](line-map.json) binds each data row and header to an upstream line. [The compiled results](independent-checks.json) independently validate 23 UTC conversions, two backward links and one raw location-table lookup. [The sampling plan](sampling.md) was written before retrieval. The redistribution terms are in LICENSE. The publisher maintains [the time-zone database](https://www.iana.org/time-zones).

To verify the corpus locally, place the three named archives in one directory. Python’s standard library and a local `zic` compiler are sufficient. From this directory run the following command, substituting the directory that contains the archives.

```sh
python3 verify_sources.py --archive-dir /path/to/iana-archives
```

The verifier hashes the tarballs, checks every source cell and gold quotation, compiles both full releases independently, and tests the expected offsets and ambiguous clock times against the resulting binary files. The [verification record](verification.json) is the executed result.
