"""Produce one source-cited edition list for the exact connector series of a verified mixed-library hit."""

import re
from functools import lru_cache

from demo.library_transfer.eval import study
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.version_mcp.service import Inventory, stable_id

PINS = {
    "A": "f5da9341983562e104440d2847af1c8eed981d4247ee33b54aa0aae0edcdbb65",
    "B": "2ee086d0f421278b6c9c86c2d32f10bb31bff40a336803f6fc1ba1f29896e127",
}
CAP = 850


@lru_cache(maxsize=2)
def open_inventory(panel):
    if panel not in PINS:
        raise ValueError("Unknown mixed library")
    path = study.RECORDS / "mixed-operations" / panel / "version"
    inventory = Inventory(path, path / "connector.json", PINS[panel])
    by_doc = {row["revisionId"]: (key, row["address"]) for key, row, _ in inventory.addresses.values()}
    if len(by_doc) != len(inventory.addresses):
        raise ValueError("A source hit is ambiguous in this connector inventory")
    return inventory, by_doc


def label_order(record):
    return [((1, int(v)) if v.isdigit() else (0, v.casefold())) for v in re.split(r"(\d+)", record["versionLabel"])]


def execute(panel, doc_id):
    inventory, by_doc = open_inventory(panel)
    if doc_id not in by_doc:
        raise ValueError("The selected hit has no verified series in this library")
    key, hit_address = by_doc[doc_id]
    page = inventory.list_versions(series_id=key, limit=50)
    members = list(page["revisions"])
    offset = page["nextOffset"]
    while offset is not None:
        later = inventory.list_versions(
            series_id=key, limit=50, offset=offset, inventory_revision=page["inventoryRevision"]
        )
        members.extend(later["revisions"])
        offset = later["nextOffset"]
    count = page["indexedRevisions"]
    if len(members) != count:
        raise ValueError("Connector inventory did not enumerate the full series")
    members.sort(key=label_order)
    proofs = []
    for row in members:
        opened = inventory.open_version(row["address"])
        label = row["versionLabel"]
        original = opened["text"]
        direct = re.search(r"^Version:[ \t]*" + re.escape(label) + r"[ \t]*\r?$", original, re.M)
        if direct is None:
            direct = re.search(r"(?<![\w.])" + re.escape(label) + r"(?![\w.])", original.splitlines()[0])
        if direct is None:
            raise ValueError("Edition label could not be tied to literal source text")
        start = opened["startChar"] + direct.start() + direct.group().index(label)
        proofs.append(
            dict(
                id=row["revisionId"],
                label=label,
                originalSHA256=opened["revision"]["sha256"],
                address=row["address"],
                sourceURI=opened["revision"]["source"],
                labelStartChar=start,
                labelEndChar=start + len(label),
                headerStartChar=opened["startChar"],
                headerEndChar=opened["endChar"],
            )
        )
    head = f"[V] {page['title']} — {page['canonicalSource']}\nIndexed revisions in this series: {count}. "
    caveat = "The list covers this indexed series. Other series or editions can exist."
    shown = []
    for r in proofs:
        proposal = [*shown, r["label"]]
        line = f"Original edition labels ({len(proposal)}/{count} shown): " + ", ".join(proposal) + "."
        if tokens(head + line + "\n" + caveat) > CAP:
            break
        shown = proposal
    line = f"Original edition labels ({len(shown)}/{count} shown): " + (", ".join(shown) if shown else "none fit") + "."
    shown_text = head + line + "\n" + caveat
    if tokens(shown_text) > CAP:
        raise ValueError("The authenticated series identity exceeds the model reading allowance")
    receipt = dict(
        citation="[V]",
        panel=panel,
        connectorId=page["connectorId"],
        libraryId=page["libraryId"],
        manifestSHA256=page["inventoryRevision"],
        seriesId=key,
        selectedDocument=doc_id,
        selectedAddress=hit_address,
        canonicalSource=page["canonicalSource"],
        indexedRevisions=count,
        shownCount=len(shown),
        modelTokens=tokens(shown_text),
        allMembers=proofs,
        displayedTextSHA256=study.qc.digest(shown_text.encode()),
    )
    receipt["receiptSHA256"] = stable_id(receipt)
    return shown_text, receipt


def replay(panel, receipt):
    text, fresh = execute(panel, receipt["selectedDocument"])
    if fresh != receipt:
        raise ValueError("Receipt differs from current verified connector inventory or original bytes")
    return text
