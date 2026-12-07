"""Count published first-turn cross-document relevance sets that actually contain a resolvable original URL."""

import hashlib
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from demo.library_transfer.eval import study

BASE = Path("/private/tmp/library-public-bench")
URL = re.compile(r"""https?://[^\s<>"'\]\)]+|\[[^\]\n]+\]\(([^)\s]+)\)""", re.I)


def canonical(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))


def links(origin, text, by_url):
    ids = set()
    for m in URL.finditer(text):
        target = m[1] or m[0].rstrip(".,;")
        try:
            address = canonical(urljoin(origin, target))
        except ValueError:
            continue
        matches = by_url.get(address, ())
        if len(matches) == 1:
            ids.update(matches)
    return ids


def main():
    ref = BASE / "mtrag-reference.jsonl"
    qs = [json.loads(v) for v in ref.read_text().splitlines()]
    by_domain = {}
    for domain in ("cloud", "govt", "fiqa"):
        file = BASE / f"mtrag-{domain}.jsonl.zip"
        with zipfile.ZipFile(file) as z, z.open(domain + ".jsonl") as fh:
            orig = {}
            for line in fh:
                r = json.loads(line)
                doc = r.get("document_id", r.get("_id"))
                orig[doc] = (r.get("url", ""), r["text"])
        by_url = defaultdict(set)
        for doc, (url, _) in orig.items():
            if url:
                by_url[canonical(url)].add(doc)
        graph = {doc: links(url, body, by_url) - {doc} for doc, (url, body) in orig.items()}
        rows = []
        for q in qs:
            if q["turn"] != "1" or domain not in q["Collection"]:
                continue
            assert len(q["input"]) == 1 and q["input"][0]["speaker"] == "user"
            src = defaultdict(list)
            for c in q["contexts"]:
                doc = c["document_id"].rsplit("-", 2)[0]
                assert doc in orig
                src[doc].append(c["text"])
            within = {(a, b) for a in src for b in graph[a] if b in src}
            in_evidence = {
                (a, b) for a in src for val in src[a] for b in links(orig[a][0], val, by_url) if b != a and b in src
            }
            rows.append(
                {
                    "task": q["task_id"],
                    "distinctReferenceFiles": len(src),
                    "distinctPossibleDocumentPairs": len(within),
                    "directPairsInCitedPassage": len(in_evidence),
                }
            )
        by_domain[domain] = {
            "files": len(orig),
            "originalFilesWithURL": sum(bool(u) for u, _ in orig.values()),
            "uniqueDirectedLinks": sum(map(len, graph.values())),
            "standaloneQuestions": len(rows),
            "withReference": sum(r["distinctReferenceFiles"] > 0 for r in rows),
            "withMultipleReferenceFiles": sum(r["distinctReferenceFiles"] > 1 for r in rows),
            "URLConnectsReferenceFiles": sum(r["distinctPossibleDocumentPairs"] > 0 for r in rows),
            "URLActuallyInCitedPassage": sum(r["directPairsInCitedPassage"] > 0 for r in rows),
            "archiveSHA256": hashlib.sha256(file.read_bytes()).hexdigest(),
            "rows": rows,
        }
    out = study.RECORDS / "non-wikipedia-first-turn-link-opportunity.json"
    study.write_once(
        out,
        {
            "scope": "All original first user turns in the three published non-Wikipedia MT-RAG domains. "
            "Only unambiguous URL-to-URL edges from archived original body text. Count independent original "
            "files, not passages or repeated titles. Multiple human-marked relevant documents are not evidence "
            "that all are required for a sufficient answer.",
            "referencesSHA256": study.filehash(ref),
            "domains": by_domain,
        },
    )
    print({d: {k: v for k, v in r.items() if k not in ("rows", "archiveSHA256")} for d, r in by_domain.items()})


if __name__ == "__main__":
    main()
