"""Seal original, source-checked questions selected without accessing either reader's v2 results or code."""

import sys

from project import DIR, DOCS, dump, sha

A, N, K, S, W, L = (
    n + ".md" for n in ("design-partner", "mutual-nda", "k8s-deprecation", "k8s-skew", "wv-article", "wv-listings")
)
rows = []


def q(i, genre, kind, source, question, *pairs):
    facts = []
    for fact, witness in pairs:
        evidence = []
        for coord in witness:
            d, n = coord if isinstance(coord, tuple) else (source, coord)
            line = (DOCS / d).read_text().splitlines()[n - 1]
            assert line.strip() and not line.startswith("#"), (i, d, n)
            evidence.append(dict(document=d, start_line=n, end_line=n, quote=line))
        facts.append(dict(text=fact, evidence=evidence))
    rows.append(
        dict(id=i, genre=genre, kind=kind, question=question, answer=" ".join(f["text"] for f in facts), facts=facts)
    )


q(
    "C11",
    "contract",
    "definition",
    A,
    "In the Common Paper Design Partner Agreement, do a partner's comments about a related offering count as feedback? Can the provider still use that feedback freely after the program ends?",
    ("Comments about the product or related offerings count as Feedback.", [139]),
    (
        "The provider may use Feedback without restriction or obligation, and the Product Improvement clause survives termination or expiration.",
        [15, 41],
    ),
)
q(
    "C12",
    "contract",
    "definition",
    A,
    "Under the Common Paper Design Partner Agreement, are non-public details about the product that were shown before the effective date necessarily outside confidentiality protection? What is the minimum care the recipient owes for protected information?",
    (
        "No. The definition includes disclosures before the effective date, and non-public information about the Product is Provider Confidential Information.",
        [133],
    ),
    (
        "Use at least the same protections as for the recipient's own similar information, with a floor of reasonable care.",
        [53],
    ),
)
q(
    "C13",
    "contract",
    "exception",
    A,
    "Under the Design Partner Agreement, where should an ordinary lawsuit be brought, and is the provider confined to that forum or required to post a bond when seeking an injunction for a threatened confidentiality breach?",
    ("Ordinary proceedings belong in the Chosen Courts, which have exclusive jurisdiction.", [89]),
    (
        "For an actual or threatened confidentiality breach the nonbreaching party can seek equitable relief in any court of competent jurisdiction without a bond.",
        [93],
    ),
)
q(
    "C14",
    "contract",
    "exception",
    N,
    "Under the Common Paper Mutual NDA a discloser asks in writing for destruction of its information. Must the recipient erase copies held under its standard backup policy, and what obligation applies to those remaining copies?",
    (
        "The written request triggers prompt return or destruction, but copies can be retained under standard backup policies.",
        [25],
    ),
    ("The NDA continues to apply to the retained information.", [25]),
)
q(
    "C15",
    "contract",
    "control",
    N,
    "Under Common Paper's Mutual NDA, does disclosure license the recipient to use the discloser's intellectual property under those IP rights, and who retains the rights?",
    (
        "It grants no license under those rights; the disclosing party retains its intellectual property and other rights in the information.",
        [29],
    ),
)
q(
    "C16",
    "contract",
    "control",
    A,
    "For the Common Paper Design Partner Agreement, must an extension be agreed by both sides, and is agreement by email accepted?",
    ("Provider and Partner may mutually agree to extend the term, including by email.", [25]),
)
q(
    "P11",
    "policy",
    "definition",
    S,
    "In the Kubernetes Version Skew Policy, which part of x.y.z does the supported kubectl-to-API-server gap measure, and how far in either direction may the client be from a single API server?",
    ("The middle component y is the minor version.", [9]),
    ("kubectl may be one minor version older or newer than the API server.", [101]),
)
q(
    "P12",
    "policy",
    "definition",
    K,
    "Under the Kubernetes Deprecation Policy, what does a feature gate becoming non-operational at GA mean for a caller trying to disable it, and what happens to calls after the deprecation window is complete?",
    ("At GA the gate is deprecated and non-operational; trying to disable a non-operational gate fails.", [301, 309]),
    ("After the deprecation window it is removed and calls to it are no longer accepted.", [303]),
)
q(
    "P13",
    "policy",
    "exception",
    K,
    "In the Kubernetes Deprecation Policy, which API changes across versions in a given release are excepted from the lossless round-trip rule? Is an ordinary newly introduced field in v2 exempt just because v1 originally had no such field?",
    ("The exception is for entire REST resources that do not exist in some versions.", [51]),
    (
        "A new v2 field must still survive a v2-to-v1-and-back conversion; an equivalent field or annotation in v1 may be needed.",
        [53],
    ),
)
q(
    "P14",
    "policy",
    "exception",
    S,
    "On an HA deployment whose API servers are at Kubernetes 1.36 and 1.37, could kubectl 1.38 be supported just because it is within one minor of the newer server? Which client minor versions does the policy allow for that mix?",
    (
        "No. Skew among the API servers narrows the client versions because the one-minor limit must hold for each server.",
        [101, 111],
    ),
    ("The policy's 1.36/1.37 example allows kubectl 1.36 and 1.37.", [115, 117]),
)
q(
    "P15",
    "policy",
    "control",
    S,
    "According to Kubernetes version skew policy, how many recent minor releases have maintained release branches and who owns the decision about backporting applicable fixes?",
    ("Release branches are maintained for the latest three minor releases.", [11]),
    ("The Release Managers group owns the backport decision.", [13, 15]),
)
q(
    "P16",
    "policy",
    "control",
    K,
    "Under the Kubernetes API deprecation policy may an alpha API version replace a beta one? What earlier API track can an alpha version replace?",
    ("No. An alpha API version can replace earlier alpha API versions only, not beta or GA versions.", [61]),
)
q(
    "W11",
    "wiki",
    "definition",
    W,
    "Wikivoyage's article guidance says to start a theme park as a subsection rather than a standalone guide. In that guidance and the linked listings instructions, what makes an attraction complex enough for that longer treatment, and where in the destination guide should it first go?",
    (
        "The amount of text needed for adequate coverage (for example historical background or distinct parts), not fame or importance by itself, determines whether longer treatment is warranted.",
        [(L, 313)],
    ),
    ("Start it as a subsection under See or Do in the region or city guide.", [79]),
)
q(
    "W12",
    "wiki",
    "definition",
    W,
    "What does Wikivoyage's 'Can You Sleep There?' test mean for destinations? Under that test, could a national park without buildings qualify if it has rules permitting wilderness camping?",
    ("The test asks whether accommodation of any type is open to the public.", [19]),
    (
        "Yes, a national park without facilities can qualify if it permits pitching a tent under its wilderness rules.",
        [19],
    ),
)
q(
    "W13",
    "wiki",
    "exception",
    L,
    "Wikivoyage's listings guidance generally leaves ubiquitous restaurant chains out in favour of local places. Would it allow an ordinary chain if it is the only place to get food, and could an otherwise ordinary chain location qualify because it offers a genuinely unique experience?",
    ("Yes, a chain restaurant can be listed when it is the only place to get food.", [451]),
    ("Yes, the exception covers a particular location with something genuinely unique worth mentioning.", [451]),
)
q(
    "W14",
    "wiki",
    "exception",
    L,
    "For a Wikivoyage destination where rental properties are a common travel accommodation, is that alone enough to add rental agencies? What decision is needed, where do approved agency listings belong, and must a cabin be rentable for a week or less?",
    ("No. The destination article's talk page must reach consensus to allow rental listings.", [421]),
    ("Use a separate subsection of Sleep. Cabins must be available for one week or less.", [423, 427]),
)
q(
    "W15",
    "wiki",
    "control",
    L,
    "Wikivoyage Listings covers a town served by another city's airport. Should the town guide repeat the detailed airport listing? What two things should it provide instead?",
    (
        "Do not repeat the detailed airport listing; link to the relevant section of the other city's guide and give transport information from the airport to this destination.",
        [551],
    ),
)
q(
    "W16",
    "wiki",
    "control",
    W,
    "Under Wikivoyage's 'What is an article?' guidance, an attraction is famous but travellers may not know its city. What should the page bearing its name do, and where should its actual description go?",
    (
        "Use the attraction-name page as a redirect to the appropriate destination article and put the actual description in that destination article.",
        [75],
    ),
)

if __name__ == "__main__":
    assert len(rows) == len({r["id"] for r in rows}) == 18
    assert all(
        sum(r["kind"] == k and r["genre"] == g for r in rows) == 2
        for g in ("contract", "policy", "wiki")
        for k in ("definition", "exception", "control")
    )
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
