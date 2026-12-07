"""Gold authored against the original documents before any question was run."""

import sys

from project import DIR, DOCS, dump, sha

CLOUD, SERVICES, GOVERNANCE, COMPAT, REDIRECTS, SUBPAGES = (
    name + ".md"
    for name in ("bonterms-cloud", "bonterms-services", "pep-0013", "pep-0387", "help-redirects", "help-subpages")
)
rows = []


def q(identifier, genre, kind, document, question, *pairs):
    lines = (DOCS / document).read_text().splitlines()
    facts = []
    for text, ns in pairs:
        citations = []
        for n in ns:
            quote = lines[n - 1]
            assert quote.strip() and not quote.startswith("# "), (identifier, n)
            citations.append(dict(document=document, start_line=n, end_line=n, quote=quote))
        facts.append(dict(text=text, evidence=citations))
    rows.append(
        dict(
            id=identifier,
            genre=genre,
            kind=kind,
            question=question,
            answer=" ".join(f["text"] for f in facts),
            facts=facts,
        )
    )


q(
    "C01",
    "contract",
    "definition",
    CLOUD,
    "Under the Bonterms Cloud Terms, could the provider include the customer's uploaded content in a usage-data benchmark? What must be true before it can send a usage-data benchmark outside the company?",
    (
        "Usage Data excludes Customer Data, and materials uploaded to the customer's account are Customer Data; the usage-data permission does not cover the uploaded content.",
        [261, 219],
    ),
    (
        "An external usage-data benchmark must both be de-identified so it identifies no customer, user or other person and aggregated across customers.",
        [19],
    ),
)
q(
    "C02",
    "contract",
    "definition",
    CLOUD,
    "In the Bonterms Cloud Terms, a corporation owns exactly half of a subsidiary. Can the subsidiary place its own order with the provider, and would terminating that order terminate the parent's agreement?",
    ("Exactly 50% ownership meets the control threshold for an Affiliate.", [203]),
    (
        "The subsidiary may enter its own Order by mutual agreement with the provider. It forms a separate agreement and termination affects only that agreement.",
        [9],
    ),
)
q(
    "C03",
    "contract",
    "definition",
    SERVICES,
    "Under Bonterms Professional Services, the cover page designates the work as assigned. Who owns the assigned work itself, what rights does the customer get to incorporated reserved components, and what must the SOW say about those components?",
    ("The customer owns Assigned Deliverables, whose definition excludes Reserved Materials.", [151, 15]),
    (
        "Included Reserved Materials are licensed to the customer under the Licensed Deliverables license rather than assigned and must be specifically identified in reasonable detail in the applicable SOW.",
        [157],
    ),
)
q(
    "C04",
    "contract",
    "exception",
    SERVICES,
    "Under Bonterms Professional Services, a component's license requires linked code to be made available in source form under that same license. Can the provider include the component in a deliverable if the cover page is silent? Identify the agreement document that can change the default.",
    ("The requirement in the question fits the agreement's definition of a Copyleft License.", [29]),
    (
        "The default forbids including it. A provision for that particular deliverable in a SOW may override the default.",
        [137],
    ),
)
q(
    "C05",
    "contract",
    "exception",
    CLOUD,
    "Under Bonterms Cloud Terms the provider has received the customer's deletion request after termination. What is the deadline and may the provider keep old backup copies despite it?",
    ("The deletion deadline is within 60 days of the request.", [87]),
    (
        "It may retain copies under its standard backup or record retention policies (or as required by law), subject to the security and confidentiality provisions and any DPA.",
        [89],
    ),
)
q(
    "C06",
    "contract",
    "exception",
    SERVICES,
    "Under Bonterms Professional Services, a late project is blamed on an unforeseen utility failure outside the provider's reasonable control. Is that alone enough for force majeure? If it materially disrupts delivery for 16 consecutive days, what can a party terminate and are fees already owed forgiven?",
    (
        "The affected party must also take reasonable and customary steps to avoid or mitigate the event’s effects.",
        [49],
    ),
    (
        "With the qualifying material impact for at least 15 consecutive days either party may terminate the affected SOW(s) on notice; fees owed by the customer remain payable.",
        [325],
    ),
)
q(
    "C07",
    "contract",
    "control",
    CLOUD,
    "In Bonterms Cloud Terms, a customer disputes only part of an invoice in good faith. During the discussion period, which amounts must it pay and how long is that period?",
    (
        "The discussion period is 15 days. During it the customer need not pay the disputed amount and must timely pay the undisputed amount.",
        [71],
    ),
)
q(
    "C08",
    "contract",
    "control",
    SERVICES,
    "Under the Bonterms Professional Services Agreement who gives whom regular project updates, and are SOW delivery dates part of the update?",
    (
        "The provider's project lead updates the customer's project lead regularly on Services and Deliverables, including delivery dates or other timeframes specified in the SOW.",
        [123],
    ),
)

q(
    "P01",
    "policy",
    "definition",
    COMPAT,
    "For Python contributors, what counts as backwards incompatibility in PEP 387's working sense, and whom should contributors consult if a proposed change cannot raise a deprecation warning?",
    ("The PEP describes existing code ceasing to function comparably after a change.", [11]),
    ("For changes unable to raise a deprecation warning the steering council should be consulted.", [55]),
)
q(
    "P02",
    "policy",
    "definition",
    COMPAT,
    "PEP 387 marks an API as softly deprecated. What does that mean for existing callers and does time spent in that state let the developers skip the regular deprecation process if they later choose removal?",
    ("Existing code may safely keep using it; use for new code is discouraged.", [61]),
    (
        "If regular deprecation is later chosen the normal backwards compatibility rules apply, with no exemption for the prior soft deprecation.",
        [67],
    ),
)
q(
    "P03",
    "policy",
    "definition",
    GOVERNANCE,
    "Under Python's governance rules a core developer is still on the list but has moved to inactive status. May they nominate a steering council candidate on that basis, and how could they regain the privilege?",
    (
        "No. An inactive core member remains listed but loses active privileges such as nominating council candidates.",
        [181],
    ),
    ("After resuming contributions they can switch back to active status at will.", [181]),
)
q(
    "P04",
    "policy",
    "exception",
    GOVERNANCE,
    "Under Python governance, three of five non-abstaining steering council members support a motion. Would that carry an ordinary motion and would the identical tally suffice to eject someone from the core team?",
    ("Three of five is a strict majority of non-abstaining members and passes an ordinary council motion.", [65]),
    ("Ejection needs at least two thirds: four out of five, so three is insufficient.", [105]),
)
q(
    "P05",
    "policy",
    "exception",
    GOVERNANCE,
    "Under Python governance can the 'Current steering council' list be refreshed without a vote, and how would changing the actual governance rules be approved instead?",
    ("Refreshing the current-members section with current information requires no vote.", [189]),
    (
        "Substantive changes require at least two-thirds of votes cast in a core team vote that should remain open for two weeks.",
        [187],
    ),
)
q(
    "P06",
    "policy",
    "exception",
    COMPAT,
    "Under PEP 387, what is the minimum normal deprecation period and can maintainers shorten it on their own just because few users seem affected?",
    ("The normal minimum is two years.", [51]),
    (
        "The steering council may grant a shorter period only in extreme circumstances; a maintainer's impression that few users are affected is not permission.",
        [57],
    ),
)
q(
    "P07",
    "policy",
    "control",
    GOVERNANCE,
    "Under Python governance, if the election software has not resolved a tie between steering council candidates, how can the winner be settled?",
    ("Tied candidates can settle it by mutual agreement; otherwise the winner is chosen at random.", [75]),
)
q(
    "P08",
    "policy",
    "control",
    COMPAT,
    "Under PEP 387, is absence of documentation by itself enough to call a Python API private? What if the API is publicly documented as private?",
    (
        "Lack of documentation alone does not automatically make it private. An API publicly documented as private is outside the public API.",
        [37],
    ),
)

q(
    "W01",
    "wiki",
    "definition",
    REDIRECTS,
    "In MediaWiki Help, what normally happens to a reader following a hard redirect, and how can that reader inspect the original redirect page after arriving?",
    (
        "A hard redirect takes the reader directly to its target and the target page shows a small notice below the title.",
        [21],
    ),
    ("The notice provides a link back to view the redirect page.", [29]),
)
q(
    "W02",
    "wiki",
    "definition",
    REDIRECTS,
    "In MediaWiki, a template alias points to a page which is itself a redirect. What is that arrangement called, and how does including it differ from including a single redirect to a template?",
    ("A page redirecting to another redirect is a double redirect.", [107]),
    (
        "A double redirect does not work for inclusion. For a single redirect the target is included with the same parameters and without a redirect message.",
        [135],
    ),
)
q(
    "W03",
    "wiki",
    "definition",
    SUBPAGES,
    "In MediaWiki Help, when do the slashes in a title represent a parent/child hierarchy rather than literal punctuation, and which parent pages get automatic breadcrumbs?",
    (
        "With subpages enabled in the namespace a slash divides the title into levels; with subpages disabled it is just part of the name.",
        [7, 9],
    ),
    (
        "A subpage has breadcrumbs only for parent pages that actually exist; there are no such breadcrumbs if subpages are turned off.",
        [99],
    ),
)
q(
    "W04",
    "wiki",
    "exception",
    REDIRECTS,
    "On a MediaWiki site with $wgDisableHardRedirects enabled, what happens to an attempted hard redirect to a different wiki, and what must the reader do to reach the destination?",
    ("The attempted cross-wiki hard redirect is automatically softened.", [15]),
    ("On a soft redirect the reader stays on the redirect page and must click the link to reach its target.", [13]),
)
q(
    "W05",
    "wiki",
    "exception",
    SUBPAGES,
    "MediaWiki Help describes using a look-alike slash in a page title. Is this workaround necessary merely to avoid creating a subpage in the default main namespace? If it is used in a namespace with subpages enabled, what extra redirect is needed for finding that page?",
    ("No. Subpages are disabled by default in the main namespace, where an ordinary slash is literal.", [7]),
    (
        "For the look-alike slash workaround a redirect from the title with the ordinary slash must be created for linking and search.",
        [327, 331],
    ),
)
q(
    "W06",
    "wiki",
    "exception",
    REDIRECTS,
    "A MediaWiki editor moves a page and wants to move it back over the automatic redirect. When will that redirect simply be overwritten, and who can do the delete-and-move if those conditions fail?",
    (
        "To overwrite it without deleting it, the redirect must have only one edit and target the old page name of the page now being moved.",
        [99],
    ),
    ("If it has more history or points somewhere else, only an administrator can delete-and-move.", [99]),
)
q(
    "W07",
    "wiki",
    "control",
    SUBPAGES,
    "According to MediaWiki Help, when renaming a parent page which permission lets a user automatically move its subpages, and how many can it move that way?",
    ("The move-subpages right provides the option to move up to 100 subpages automatically.", [103]),
)
q(
    "W08",
    "wiki",
    "control",
    REDIRECTS,
    "According to MediaWiki Help, what happens if a redirect's target does not exist and which special page lists all such redirects?",
    ("The redirect is broken and does not redirect. Special:BrokenRedirects lists all broken redirects.", [123]),
)

if __name__ == "__main__":
    assert len(rows) == len({r["id"] for r in rows}) == 24
    paths = (
        list((DIR / "originals").iterdir())
        + list(DOCS.iterdir())
        + [DIR / p for p in ["gold.json", "project.py", "prepare_questions.py", "provenance.json", "README.md"]]
    )
    if "--verify" in sys.argv:
        assert dump(rows) == (DIR / "gold.json").read_bytes()
        assert (
            dump({str(p.relative_to(DIR)): sha(p.read_bytes()) for p in sorted(paths)})
            == (DIR / "lock.json").read_bytes()
        )
    else:
        (DIR / "gold.json").write_bytes(dump(rows))
        (DIR / "lock.json").write_bytes(dump({str(p.relative_to(DIR)): sha(p.read_bytes()) for p in sorted(paths)}))
