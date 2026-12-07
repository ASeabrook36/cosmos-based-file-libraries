"""Document discovery and complete reads, scoped to a platform-bound library.

Reading is deliberately not a vector query. It returns all extracted sections of the
active generation or no content at all, with an explicit reason and cost estimate.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time

from fli.blobs import BlobStore
from fli.checkpoints import digest, load
from fli.chunking import default_tokenizer
from fli.errors import ApiError
from fli.evidence import reference, resolve_reference
from fli.ids import chunk_id
from fli.image_assets import load_assets
from fli.metrics import record as record_metric
from fli.permissions import check_search_allowed
from fli.presentation import compact_response
from fli.query import RenderedQuery, SearchFilters, metadata_clauses
from fli.reference_format import expanded
from fli.search import QueryCost, Searcher
from fli.selector_hints import add_hints
from fli.store import Record

log = logging.getLogger("fli.reading")
MAX_READ_TOKENS = 200_000
DEFAULT_READ_TOKENS = 32_000
CATALOG_FIELDS = (
    "id",
    "fileName",
    "fileType",
    "sizeBytes",
    "status",
    "statusDetail",
    "activeGeneration",
    "author",
    "authoredAt",
    "uploadedAt",
    "periodStart",
    "periodEnd",
    "tags",
    "description",
    "fullText",
    "chunkCount",
    "imageCount",
    "imagesSkipped",
    "sourceImageCount",
    "sourceImagesSkipped",
    "extraction",
    "metadataVersion",
    "imageStatus",
    "imagePendingCount",
    "contentRevision",
    "processingCoverage",
)


def render_catalog(
    library_id: str, filters: SearchFilters, names: list[str], contains: str | None, after: str | None, limit: int
) -> RenderedQuery:
    if not 1 <= limit <= 100:
        raise ValueError("catalogue limit must be 1–100")
    params = [{"name": "@libraryId", "value": library_id}]
    where = ["c.libraryId = @libraryId", "c.status != 'deleting'"]
    where.extend(metadata_clauses(filters, params))
    if names:
        clauses = []
        for i, name in enumerate(names):
            clauses.append(f"STRINGEQUALS(c.fileName, @name{i}, true)")
            params.append({"name": f"@name{i}", "value": name})
        where.append(f"({' OR '.join(clauses)})")
    if contains:
        where.append("CONTAINS(c.fileName, @contains, true)")
        params.append({"name": "@contains", "value": contains})
    if after:
        where.append("c.id > @after")
        params.append({"name": "@after", "value": after})
    fields = ", ".join(f"c.{f}" for f in CATALOG_FIELDS)
    return RenderedQuery(f"SELECT TOP {limit + 1} {fields} FROM c WHERE {' AND '.join(where)} ORDER BY c.id", params)


def manifest(doc: Record) -> Record:
    full = doc.get("fullText") or {}
    active = doc.get("activeGeneration")
    return {
        **({"sourceSha256": doc.get("sha256")} if (doc.get("processingCoverage") or {}).get("sourceStructure") else {}),
        "documentId": doc["id"],
        "fileName": doc.get("fileName"),
        "generation": active,
        "fileType": doc.get("fileType"),
        "status": doc.get("status"),
        "statusDetail": doc.get("statusDetail"),
        "readable": active is not None and doc.get("status") != "deleting",
        "author": doc.get("author"),
        "authoredAt": doc.get("authoredAt"),
        "uploadedAt": doc.get("uploadedAt"),
        "periodStart": doc.get("periodStart"),
        "periodEnd": doc.get("periodEnd"),
        "tags": doc.get("tags") or [],
        "description": doc.get("description"),
        "descriptionSource": "generated-from-opening" if doc.get("description") else None,
        "estimatedTokens": full.get("tokenCount"),
        **(
            {
                "compactDocumentTokens": full.get("compactSectionsTokenCount"),
                "compactDocumentTokenEstimateScope": full.get("compactSectionsEstimateScope"),
                "compactDocumentTokenTokenizer": full.get("compactSectionsTokenizer"),
            }
            if (doc.get("processingCoverage") or {}).get("sourceStructure")
            else {}
        ),
        "tokenizer": full.get("tokenizer"),
        "representation": "extracted_sections" if full.get("generation") == active and active else "indexed_chunks",
        "chunkCount": doc.get("chunkCount"),
        "imageCount": doc.get("imageCount", 0),
        "imagesSkipped": doc.get("imagesSkipped", 0),
        "sourceImageCount": doc.get("sourceImageCount", 0),
        "sourceImagesSkipped": doc.get("sourceImagesSkipped", 0),
        "imageStatus": doc.get("imageStatus", "ready" if doc.get("imageCount") else "none"),
        "imagePendingCount": doc.get("imagePendingCount", 0),
        "processingCoverage": doc.get("processingCoverage"),
        "visualsComplete": (
            (doc.get("processingCoverage") or {}).get("visuals") != "unavailable"
            and doc.get("imageStatus") not in ("queued", "processing", "failed")
            and doc.get("sourceImageCount", 0) <= doc.get("imageCount", 0)
            and not doc.get("sourceImagesSkipped", 0)
            and not doc.get("imagesSkipped", 0)
        ),
        "contentRevision": doc.get("contentRevision", 0),
    }


def region_matches(section, location, sections):
    """DOCX extraction stores section starts, not exact paragraph spans."""
    here = section.get("location") or {}
    if "charStart" in location and "charEnd" in location and "charStart" in here and "charEnd" in here:
        return here["charStart"] < location["charEnd"] and location["charStart"] < here["charEnd"]
    for key in ("page", "slide", "paragraph"):
        if key not in location or key not in here:
            continue
        if key == "paragraph" and "paragraphOrdinals" in here:
            return location[key] in here["paragraphOrdinals"]
        if key == "paragraph" and here.get("paragraphEnd") is not None:
            return here[key] <= location[key] <= here["paragraphEnd"]
        if key == "paragraph" and section.get("contentKind", "text") == "text":
            end = min(
                (
                    s.get("location", {}).get(key)
                    for s in sections
                    if s.get("contentKind", "text") == "text" and s.get("location", {}).get(key, 0) > here[key]
                ),
                default=float("inf"),
            )
            return here[key] <= location[key] < end
        return here[key] == location[key]
    return False


async def select_sections(searcher, library_id, doc, sections, scope, cost, assets=None, structure=None):
    selected = set()
    from fli.granular_source import navigation, node_indexes

    granular_tree = navigation(sections) if sections and "sourceNavigation" in sections[0] else None
    if scope.get("nodeIds"):
        if granular_tree:
            try:
                selected.update(
                    node_indexes(granular_tree, scope["nodeIds"], subtree=scope.get("nodeScope") != "section")
                )
            except (KeyError, ValueError) as exc:
                raise ApiError(409, "source_scope_unavailable", "source node unavailable") from exc
        elif not structure:
            raise ApiError(409, "source_scope_unavailable", "authored hierarchy unavailable for this generation")
        else:
            if scope.get("nodeScope") == "section":
                raise ApiError(409, "source_scope_unavailable", "section-only hierarchy selection unavailable")
            nodes = {node["id"]: node for node in structure["nodes"]}
            chosen = set(scope["nodeIds"])
            if not chosen <= nodes.keys():
                raise ApiError(409, "source_scope_unavailable", "source node unavailable")
            for node in structure["nodes"]:
                if node["parentId"] in chosen:
                    chosen.add(node["id"])
            selected.update(
                i for i, section in enumerate(sections) if (section.get("location") or {}).get("nodeId") in chosen
            )
    for value in scope.get("sectionIds", []):
        i = resolve_reference(doc, value, "section")
        if i >= len(sections):
            raise ApiError(409, "evidence_changed", "section no longer exists")
        selected.add(i)
    locations = [
        {key: n}
        for key, field in (("page", "pages"), ("slide", "slides"), ("paragraph", "paragraphs"))
        for n in scope.get(field, [])
    ]
    if scope.get("evidenceIds"):
        indexes = [resolve_reference(doc, value, "chunk") for value in scope["evidenceIds"]]
        if (doc.get("fullText") or {}).get("generation") != doc["activeGeneration"]:
            if any(i >= len(sections) for i in indexes):
                raise ApiError(409, "evidence_changed", "source passage no longer exists")
            selected.update(indexes)
        else:
            chunks = await searcher.chunks.locations(
                library_id, doc["id"], doc["activeGeneration"], sorted(set(indexes)), cost
            )
            by_index = {c["chunkIndex"]: c for c in chunks}
            for index in indexes:
                if index not in by_index:
                    raise ApiError(409, "evidence_changed", "source passage no longer exists")
                location = by_index[index].get("location") or {}
                if granular_tree and not location.get("sourceAtomId"):
                    raise ApiError(409, "source_scope_unavailable", "verified passage-to-source mapping unavailable")
                locations.append(location)
    known_paragraphs = [
        s.get("location", {}).get("paragraphEnd", s.get("location", {}).get("paragraph", 0))
        for s in sections + ((assets or {}).get("assets") or [])
    ]
    for location in locations:
        if granular_tree and location.get("sourceAtomId"):
            matches = {
                i
                for i, s in enumerate(sections)
                if s.get("location", {}).get("sourceAtomId") == location["sourceAtomId"]
            }
            if not matches or any(sections[i].get("location") != location for i in matches):
                raise ApiError(409, "source_scope_unavailable", "verified source atom unavailable")
            selected.update(matches)
            continue
        if location.get("paragraph", 0) > max(known_paragraphs, default=0):
            raise ApiError(409, "source_scope_unavailable", "paragraph extent is unknown; use outline sectionIds")
        matches = {i for i, s in enumerate(sections) if region_matches(s, location, sections)}
        if not matches:
            raise ApiError(409, "source_scope_unavailable", "source location unavailable; use outline sectionIds")
        selected.update(matches)
    if not selected:
        raise ApiError(400, "invalid_request", "selected mode needs sectionIds, evidenceIds or source locations")
    return [s for i, s in enumerate(sections) if i in selected]


async def load_sections(searcher, blobs, library_id, doc, cost):
    document_id, generation = doc["id"], doc["activeGeneration"]
    full = doc.get("fullText") or {}
    work = doc.get("ingestionJob", {})
    if work is None:
        work = {}  # Legacy documents may have no job binding.
    if not isinstance(work, dict) or not isinstance(work.get("profile", {}), dict):
        raise ApiError(409, "document_text_incomplete", "source job binding is malformed; reprocess")
    fidelity = work.get("profile", {}).get("id") == "microsoft-indexer-source-fidelity-v1"
    granular = work.get("profile", {}).get("id") == "custom-granular-v1"
    if (fidelity or granular) and (
        full.get("generation") != generation
        or (doc.get("processingCoverage") or {}).get("sourceStructure")
        != ("fli.granular-source.v1" if granular else "fli.docx-source-blocks.v1")
    ):
        raise ApiError(409, "document_text_incomplete", "source structure descriptor is unavailable; reprocess")
    if full.get("generation") == generation:
        try:
            data = await blobs.download(full["blobPath"])
            sections = await asyncio.to_thread(json.loads, data)
        except Exception as exc:
            # Never fall back to a different representation after an artifact read fails.
            raise ApiError(
                409, "document_text_unavailable", "complete text is unavailable; retry or reprocess"
            ) from exc
        if (
            hashlib.sha256(data).hexdigest() != full.get("sha256")
            or not isinstance(sections, list)
            or len(sections) != full.get("sectionCount")
            or not all(isinstance(s, dict) and isinstance(s.get("text"), str) for s in sections)
        ):
            raise ApiError(409, "document_text_incomplete", "the extracted text artifact is incomplete; reprocess")
        if (
            fidelity
            or granular
            or (doc.get("processingCoverage") or {}).get("sourceStructure")
            or any("sourceStructure" in section or "sourceNavigation" in section for section in sections)
        ):
            if granular or any(
                "sourceNavigation" in s
                or (
                    isinstance(s.get("sourceStructure"), dict)
                    and s["sourceStructure"].get("schema") == "fli.granular-source.v1"
                )
                for s in sections
            ):
                from fli.granular_source import validate_sections
            else:
                from fli.source_fidelity import validate_sections

            try:
                validate_sections(sections, doc)
            except (KeyError, TypeError, ValueError) as exc:
                raise ApiError(
                    409, "document_text_incomplete", "source structure binding is incomplete; reprocess"
                ) from exc
        representation = "extracted_sections"
    else:
        # Pre-enhancement documents remain usable. Preserve every indexed passage in
        # order; never claim that stripping overlaps reconstructed the original file.
        count = doc.get("chunkCount") or 0
        if not 1 <= count <= 100_000:
            raise ApiError(409, "document_text_unavailable", "reprocess this document for a complete text artifact")
        chunks = await searcher.chunks.document(library_id, document_id, generation, count + 1, cost)
        chunks.sort(key=lambda c: c["chunkIndex"])
        if len(chunks) != count or [c["chunkIndex"] for c in chunks] != list(range(count)):
            raise ApiError(409, "document_text_incomplete", "not all active passages are available; retry or reprocess")
        sections = [
            {
                "text": c["text"],
                "heading": c.get("heading"),
                "location": c.get("location") or {},
                "contentKind": c.get("contentKind", "text"),
                "imageId": chunk_id(document_id, generation, c["chunkIndex"])
                if c.get("contentKind") == "image"
                else None,
                "imageRef": c.get("imageRef"),
                "imageMeta": c.get("imageMeta"),
            }
            for c in chunks
        ]
        representation = "indexed_chunks"

    return sections, representation


async def read_documents(
    searcher: Searcher,
    blobs: BlobStore,
    library_id: str,
    agent_id: str | None,
    selections: list[tuple[str, int | None]],
    max_tokens: int,
    include_text: bool,
    mode: str = "full",
    scopes: dict | None = None,
    after_section: int = 0,
    section_limit: int = 100,
    view: str = "raw",
    selectors: str = "legacy",
) -> Record:
    started = time.perf_counter()
    cost = QueryCost()
    library = await searcher.libraries.get(library_id, raw_response_hook=cost)
    check_search_allowed(library_id, library, agent_id)
    tokenizer = await asyncio.to_thread(default_tokenizer)
    records: list[Record] = []
    items: list[Record] = []
    notes = [
        "Selected source regions use stored extraction precision. DOCX paragraph selectors expand the containing "
        "extraction section; legacy sections retain indexed overlap. Same-region figures "
        "are candidates, not claim matches.",
        "Complete extracted text and kept visual descriptions; visual inputs require consuming-platform support. "
        "Extraction can omit figures, attachments and other unsupported content; OCR may contain errors.",
        "Token counts use the named tokenizer, not necessarily the answering model's. "
        "More context increases input cost, latency and attention demands; "
        "no fixed dollar or time estimate is implied.",
    ]
    if (library.get("ingestionProfile") or {}).get("id") == "custom-granular-v1":
        notes = [
            "Supported original source atoms and authored hierarchy; processingCoverage states source limitations.",
            "navigationPreview is an exact bounded source prefix for navigation only, even when truncated=false. "
            "Copy readSelector to obtain source evidence and its citation before answering.",
            "selectionComplete=true means all requested source atoms were delivered, not the whole document. "
            "For tables/cells, nodeScope=subtree is already the default: repeating the same nodes with explicit "
            "subtree or a larger budget does not expand a complete selection. Use another returned selector "
            "to change scope.",
        ]
    for document_id, expected in selections:
        doc = await searcher.documents.get(library_id, document_id, raw_response_hook=cost)
        if doc is None or doc.get("status") == "deleting":
            raise ApiError(404, "document_not_found", "a requested document does not exist in this library")
        generation = doc.get("activeGeneration")
        if generation is None:
            raise ApiError(409, "document_not_ready", "a requested document has no active text; inspect its status")
        if expected is not None and expected != generation:
            raise ApiError(409, "document_changed", "a requested generation is no longer active; discover again")
        revision = ((scopes or {}).get(document_id) or {}).get("contentRevision")
        if revision is not None and revision != doc.get("contentRevision", 0):
            raise ApiError(409, "document_changed", "selected content revision changed; retrieve again")
        records.append(doc)

    known_tokens = sum(
        max(0, (d.get("fullText") or {}).get("tokenCount", 0) - 64)
        for d in records
        if (d.get("fullText") or {}).get("generation") == d["activeGeneration"]
        and (d.get("fullText") or {}).get("tokenizer") == tokenizer.name
    )
    if view == "raw" and mode == "full" and include_text and known_tokens > max_tokens:
        # The stored sections alone already exceed the budget. Avoid downloading and
        # tokenizing a large artifact just to refuse it. Unknown legacy sizes contribute
        # zero here, as do counts made with another tokenizer. The per-document margin
        # allows for token boundaries where section JSON joins the response envelope.
        latest = await searcher.libraries.get(library_id, raw_response_hook=cost)
        check_search_allowed(library_id, latest, agent_id)
        response = {
            "library": {"libraryId": library_id, "name": library.get("name")},
            "documents": [{**manifest(d), "complete": False} for d in records],
            "complete": False,
            "mode": "full",
            "resultUnit": "sections",
            "selectionComplete": False,
            "documentComplete": False,
            "disposition": "budget_exceeded",
            "estimatedTokens": known_tokens,
            "estimateScope": "stored_sections_lower_bound",
            "tokenizer": tokenizer.name,
            "maxTokens": max_tokens,
            "notes": notes
            + [
                "Stored section counts already exceed this budget; no text was downloaded. "
                "Per-document tokenizer names identify the stored estimates."
            ],
            "usage": {
                "requestCharge": round(cost.request_charge, 2),
                "totalMs": round((time.perf_counter() - started) * 1000, 1),
            },
            "availableActions": ["outline", "selected", "search_library"],
            "nextAction": "Use mode=outline or mode=selected (pages/slides/sectionIds/evidenceIds), or "
            "search within the document. "
            "No file content was returned.",
        }
        log.info(
            "library_read",
            extra={
                "libraryId": library_id,
                "agentId": agent_id,
                "documentCount": len(records),
                "estimatedTokens": known_tokens,
                "contentReturned": False,
                **response["usage"],
            },
        )
        record_metric(
            "read",
            library_id,
            agentId=agent_id,
            disposition="budget_exceeded",
            resultCount=len(records),
            estimatedTokens=known_tokens,
            contentReturned=False,
            **response["usage"],
        )
        return add_hints(response) if selectors == "handles" else response

    for doc in records:
        document_id, generation = doc["id"], doc["activeGeneration"]
        sections, representation = await load_sections(searcher, blobs, library_id, doc, cost)
        all_sections = sections
        selected_scope = (scopes or {}).get(document_id, {})
        summary_scope = selected_scope
        from fli.granular_source import navigation

        tree = navigation(sections) if sections and "sourceNavigation" in sections[0] else None
        if selected_scope.get("outlineNodeId") and not tree:
            raise ApiError(409, "source_scope_unavailable", "granular outline unavailable for this generation")
        granular_outline, outline_count = None, len(sections)
        assets = None
        if mode == "selected" and doc.get("imageAssets"):
            try:
                assets = await load_assets(blobs, library_id, doc)
            except Exception as exc:
                raise ApiError(
                    409, "document_images_unavailable", "stored image assets unavailable; reprocess"
                ) from exc
        if mode == "selected":
            structure = None
            read_authored_section = selected_scope.get("evidenceScope") == "containing_section"
            if read_authored_section and not tree:
                raise ApiError(409, "source_scope_unavailable", "authored passage sections unavailable")
            if selected_scope.get("nodeIds") and doc.get("structure"):
                descriptor = doc["structure"]
                try:
                    structure = await load(blobs, descriptor["blobPath"])
                except Exception as exc:
                    raise ApiError(409, "document_text_unavailable", "source hierarchy artifact unavailable") from exc
                if descriptor.get("generation") != generation or digest(structure) != descriptor.get("sha256"):
                    raise ApiError(409, "document_text_incomplete", "source hierarchy artifact incomplete")
            sections = await select_sections(
                searcher, library_id, doc, sections, selected_scope, cost, assets, structure
            )
            if read_authored_section:
                # The evidence read above verified each chunk's complete location against the
                # immutable source atom. Resolve its owner here, never from a search title.
                from fli.granular_source import node_indexes

                owners = list(dict.fromkeys(section["location"]["nodeId"] for section in sections))
                if "n0" in owners:
                    raise ApiError(409, "source_scope_unavailable", "a selected passage has no authored section")
                summary_scope = {"nodeIds": owners, "nodeScope": "section"}
                sections = [all_sections[i] for i in node_indexes(tree, owners, subtree=False)]
        elif mode == "outline":
            if tree:
                from fli.granular_navigation import outline_entries

                granular_outline, outline_count = await asyncio.to_thread(
                    outline_entries,
                    sections,
                    tree,
                    selected_scope.get("outlineNodeId", "n0"),
                    after_section,
                    section_limit,
                    tokenizer,
                )
                sections = []
            else:
                sections = sections[after_section : after_section + section_limit]
        if representation == "indexed_chunks":
            notes.append("Legacy sections retain overlapping indexed passages and available source precision only.")
        selected_objects = {id(s) for s in sections}
        public_sections = []
        for index, section in enumerate(all_sections):
            if id(section) not in selected_objects:
                continue
            if mode == "outline":
                public_sections.append(
                    {
                        "sectionId": reference(doc, "section", index),
                        "heading": section.get("heading"),
                        "location": section.get("location") or {},
                        "contentKind": section.get("contentKind", "text"),
                        "imageId": section.get("imageId"),
                        "estimatedTokens": await asyncio.to_thread(lambda s=section: len(tokenizer.encode(s["text"]))),
                    }
                )
                continue
            public = {k: v for k, v in section.items() if k not in ("imageRef", "imageMeta", "sourceNavigation")}
            if tree:
                from fli.granular_navigation import section_fields

                public.update(section_fields(section, tree))
            public["sectionId"] = reference(doc, "section", index)
            public["image"] = await searcher.image(library_id, document_id, generation, section)
            public_sections.append(public)
        item = {**manifest(doc), "representation": representation, "sections": public_sections}
        if tree and mode == "selected":
            from fli.granular_navigation import selection_summary

            item["selectionSummary"] = selection_summary(tree, summary_scope, len(sections))
        if view != "raw":
            descriptor = doc.get("fullText") or {}
            item["documentTokens"] = descriptor.get("compactSectionsTokenCount", descriptor.get("tokenCount"))
            item["documentTokenTokenizer"] = descriptor.get("compactSectionsTokenizer", descriptor.get("tokenizer"))
            if "compactSectionsTokenCount" in descriptor:
                item["documentTokenEstimateScope"] = "projected_sections_only"
        if assets is not None:
            candidates = [
                a
                for a in assets["assets"]
                if any(region_matches(s, a.get("location") or {}, all_sections) for s in sections)
            ]
            item["candidateImages"] = [
                {
                    "imageId": a["imageId"],
                    "documentId": document_id,
                    "generation": generation,
                    "contentRevision": doc.get("contentRevision", 0),
                    "location": a.get("location") or {},
                    "association": "source_region_proximity",
                    "image": await searcher.image(library_id, document_id, generation, a),
                }
                for a in candidates[:10]
            ]
            item["candidateImagesOmitted"] = max(0, len(candidates) - 10)
        if mode != "full":
            item.update(
                documentComplete=False,
                selectionComplete=True,
                scope=selected_scope,
                omittedSections=len(all_sections) - len(sections),
                availableActions=["selected", "full"],
            )
            if mode == "outline":
                item["outline"] = item.pop("sections")
                if granular_outline is not None:
                    from fli.granular_navigation import node_context

                    item["outline"] = granular_outline
                    item["outlineRootNodeId"] = selected_scope.get("outlineNodeId", "n0")
                    item["outlineContext"] = node_context(tree, item["outlineRootNodeId"])
                    item["outlineScope"] = "immediate_children; use each outlineSelector to drill down"
                    item["outlineChildCount"] = outline_count
                item["hasMore"] = after_section + section_limit < outline_count
                item["nextAfterSection"] = after_section + section_limit if item["hasMore"] else None
        if doc.get("imageStatus") in ("queued", "processing", "failed"):
            notes.append(
                f"{document_id}: complete extracted text is available, but image enrichment is "
                f"{item['imageStatus']}; this read does not include all retained images."
            )
        if doc.get("sourceImageCount", 0) > doc.get("imageCount", 0):
            notes.append(
                f"{document_id}: this read includes indexed image sections; additional stored source "
                + (
                    "images and captions are available through selected-page image reads."
                    if doc.get("fileType") == "pdf"
                    else "images can be inspected by returned image IDs from selected source regions."
                )
            )
        # Count the serialized document, including identifiers, locations and headings.
        if view == "raw":
            item["estimatedTokens"] = await asyncio.to_thread(
                lambda item=item: len(tokenizer.encode(json.dumps(item, ensure_ascii=False)))
            )
        item["tokenizer"] = tokenizer.name
        if doc.get("imageCount"):
            notes.append(
                f"{document_id}: kept images include searchable descriptions and expiring image links. "
                "The consuming platform chooses whether to supply visual inputs to its model."
            )
        if doc.get("imagesSkipped"):
            notes.append(f"{document_id}: {doc['imagesSkipped']} visuals were skipped by size, format or cap rules.")
        items.append(item)

    # All-or-nothing, including across documents. Do not return an apparently complete
    # batch after a replacement, deletion, or metadata edit during the read.
    for original in records:
        current = await searcher.documents.get(library_id, original["id"], raw_response_hook=cost)
        if (
            current is None
            or current.get("status") == "deleting"
            or current.get("activeGeneration") != original["activeGeneration"]
            or current.get("metadataVersion", 0) != original.get("metadataVersion", 0)
            or current.get("contentRevision", 0) != original.get("contentRevision", 0)
        ):
            raise ApiError(409, "document_changed", "a document changed during the read; discover and retry")
    latest = await searcher.libraries.get(library_id, raw_response_hook=cost)
    check_search_allowed(library_id, latest, agent_id)
    for item in items:
        item["complete"] = mode == "full"
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    response = {
        "library": {"libraryId": library_id, "name": library.get("name")},
        "documents": items,
        "complete": mode == "full",
        "mode": mode,
        "resultUnit": "sections" if mode != "outline" else "outline_entries",
        "documentComplete": mode == "full",
        "selectionComplete": True,
        "disposition": "complete" if mode == "full" else "selected" if mode == "selected" else "outline",
        "estimateScope": "full_response",
        "estimatedTokens": 0,
        "tokenizer": tokenizer.name,
        "maxTokens": max_tokens,
        "notes": notes,
        "usage": {"requestCharge": round(cost.request_charge, 2), "totalMs": elapsed},
        "nextAction": None,
    }
    inspection_selector = None
    if not include_text and (library.get("ingestionProfile") or {}).get("id") == "custom-granular-v1":
        inspection_selector = {
            "mode": mode,
            "documents": [
                {
                    **(scopes or {}).get(doc["id"], {}),
                    "documentId": doc["id"],
                    "generation": doc["activeGeneration"],
                    "contentRevision": doc.get("contentRevision", 0),
                }
                for doc in records
            ],
            "includeText": True,
            "maxTokens": max_tokens,
        }
        if mode == "outline":
            inspection_selector.update(afterSection=after_section, sectionLimit=section_limit)
    if view != "raw":
        result = await asyncio.to_thread(
            compact_response,
            response,
            max_tokens,
            include_text,
            view=view,
            selectors=selectors,
            inspection_selector=inspection_selector,
        )
        tokens = result["metadata"]["budget"]["requiredTokens"]
        fits = result["metadata"]["budget"]["fits"]
        response = {**expanded(result["evidence"]), "usage": result["metadata"]["usage"]}
    else:
        if selectors == "handles":
            response = add_hints(response)
            items = response["documents"]
        # Count the complete envelope once off the event loop. A small allowance covers the
        # estimate's own digits and final latency value without repeatedly tokenizing files.
        response["estimatedTokens"] = await asyncio.to_thread(
            lambda: len(tokenizer.encode(json.dumps(response, ensure_ascii=False))) + 64
        )
        tokens = response["estimatedTokens"]
        fits = tokens <= max_tokens
        if not include_text or not fits:
            response.update(
                complete=False,
                selectionComplete=False,
                documentComplete=False,
                disposition="inspected" if not include_text else "budget_exceeded",
                nextAction="Use an outline or select fewer source sections/pages/slides within the remaining capacity. "
                "If a document cannot fit, explain the limitation; do not claim a full read.",
            )
            for item in items:
                item["complete"] = False
                item.pop("sections", None)
                item.pop("outline", None)
                item.pop("candidateImages", None)
                item.update(selectionComplete=False, documentComplete=False)
            if inspection_selector is not None:
                from fli.selector_hints import inspection_hints

                response = inspection_hints(response, inspection_selector)
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    response["usage"]["totalMs"] = elapsed
    log.info(
        "library_read",
        extra={
            "libraryId": library_id,
            "agentId": agent_id,
            "documentCount": len(items),
            "estimatedTokens": tokens,
            "contentReturned": include_text and fits,
            "requestCharge": round(cost.request_charge, 2),
            "totalMs": elapsed,
        },
    )
    record_metric(
        "read",
        library_id,
        mode=mode,
        resultUnit=response["resultUnit"],
        selectionComplete=response["selectionComplete"],
        agentId=agent_id,
        disposition=response["disposition"],
        resultCount=len(items),
        estimatedTokens=tokens,
        contentReturned=include_text and fits,
        **response["usage"],
    )
    return result if view != "raw" else response
