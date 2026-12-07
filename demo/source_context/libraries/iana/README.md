# IANA time-zone release transfer

This public-source evaluation contains 12 questions and 24 facts from adjacent IANA time-zone database releases 2026e and 2026f. It tests release-specific clock changes, field interpretation, geographic aliases and publication notes against the original data and an independently compiled binary time-zone database. The 13 source views and exact gold answers were fixed before retrieval. IANA’s public-domain notice covers the selected source material. [IANA time-zone database](https://www.iana.org/time-zones) · Original license

The [sampling plan](provenance/sampling.md), [exact archive URLs and hashes](provenance/sources.json), and [replay procedure](provenance/README.md) identify the original records and their line-by-line projections. Given those three archives, run the following command from the repository root with Python 3.10 or later and a local zic executable.

~~~sh
python3 demo/source_context/libraries/iana/provenance/verify_sources.py --archive-dir /path/to/iana-archives
~~~

The [optional computation MCP](../../iana-computation.md) compiles these exact source cells into release-pinned TZif files and returns conversions with their contributing source ranges. The later experiment evaluates a domain-specific design developed after the original retrieval comparison.
