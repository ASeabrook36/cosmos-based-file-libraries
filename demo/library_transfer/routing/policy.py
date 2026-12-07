"""Decide between a conventional read and a grouped read using only the question and the two available source views."""

import re

import numpy as np

TOKEN = re.compile(r"[\w]+", re.UNICODE)
STOP = set(
    (
        "a an and are as at be by can did do does for from give had has have how i if in into is it me of on or "
        "should that the their then there these this those to was were what when where which who whom why will with would"
    ).split()
)
EXTRA = re.compile(
    r"\b(both|compare|comparison|contrast|differ(?:ent|ence|ences)?|respectively|each|"
    r"between|whereas|versus|relative|change[ds]?|before and after)\b",
    re.I,
)
EXPLAIN = re.compile(
    r"\b(reason|explain|effect|consequence|implication|motivat\w*|interpret\w*|relationship|because|why|throughout|overall)\b",
    re.I,
)
SPLIT = re.compile(r"\band\s+(?:how|why|what|which|who|where|when|whether|give|identify)\b", re.I)
SHORT = re.compile(
    r"^(?:who|when|where|what(?:\s+(?:is|was|does|date|year|number|percentage|amount))|how (?:many|much|long))\b", re.I
)
CONDITIONS = re.compile(r"\b(?:except\w*|unless|however|conditions?|eligible|qualif\w*|if|instead|other than)\b", re.I)
ANCHOR = re.compile(r"\b(?:[A-Z]{2,}(?:[A-Z0-9-]*)|\d[\d.,]*|[A-Za-z]+\d+[\w-]*)\b")
FEATURES = [
    "compound",
    "compare",
    "explanation",
    "condition",
    "short_lookup",
    "multiple_choice",
    "request_length",
    "exact_anchor_count",
    "term_coverage_delta",
    "anchor_coverage_delta",
    "titlecase_coverage_delta",
    "shared_source_fraction",
    "document_count_delta",
    "support_span_count_delta",
    "nearby_size",
    "bundle_size",
]


def stem(q):
    # The quoted/source label is UI scope. Never use its name as a predictor.
    q = q.split(" (A) ")[0].strip()
    if q.startswith("Source: "):
        marks = list(
            re.finditer(
                r"\.\s+(?=(?:how|what|which|when|where|who|why|does|did|is|are|can|do|if|would|according)\b)", q, re.I
            )
        )
        if marks:
            q = q[marks[0].end() :]
    return q


def features(q, near, group):
    choice = " (A) " in q
    text = stem(q)
    words = TOKEN.findall(text)
    terms = {w.casefold() for w in words if w.casefold() not in STOP}
    anchors = {w.casefold() for w in ANCHOR.findall(text)}
    names = {w.casefold() for w in words[1:] if w[0].isupper() and w.casefold() not in STOP}

    def packet(p):
        visible = {w.casefold() for s in p["sources"] for w in TOKEN.findall(s["text"])}
        places = {(s["document"], s["start_line"], s.get("start_char", 0)) for s in p["sources"]}
        return visible, places, {s["document"] for s in p["sources"]}

    nv, nl, nd = packet(near)
    gv, gl, gd = packet(group)

    def delta(w):
        return (len(w & gv) - len(w & nv)) / max(1, len(w))

    multi = bool(
        SPLIT.search(text)
        or text.count("?") > 1
        or len(re.findall(r"\b(?:what|which|who|when|where|how|why)\b", text, re.I)) >= 2
    )
    return np.array(
        [
            multi,
            bool(EXTRA.search(text)),
            bool(EXPLAIN.search(text)),
            bool(CONDITIONS.search(text)),
            bool(SHORT.search(text)),
            choice,
            min(len(words), 60) / 30,
            min(len(anchors), 5) / 3,
            delta(terms),
            delta(anchors),
            delta(names),
            len(nl & gl) / max(1, len(nl | gl)),
            (len(gd) - len(nd)) / 5,
            (len(gl) - len(nl)) / 15,
            near["tokens"] / 900,
            group["tokens"] / 900,
        ],
        dtype=float,
    )


def train(x, y):
    x = np.array(x)
    y = np.array(y)
    mu = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 0.15)
    z = (x - mu) / scale
    w = np.linalg.solve(z.T @ z + 8 * np.eye(x.shape[1]), z.T @ (y - y.mean()))
    return {
        "features": FEATURES,
        "mean": mu.tolist(),
        "scale": scale.tolist(),
        "coefficients": w.tolist(),
        "intercept": float(y.mean()),
        "requiredBenefit": 0.05,
    }


def choose(q, near, group, model):
    if model["features"] != FEATURES:
        raise ValueError("Unexpected routing model")
    x = features(q, near, group)
    score = float(
        (x - np.array(model["mean"])) / np.array(model["scale"]) @ np.array(model["coefficients"]) + model["intercept"]
    )
    return ("bundle900" if score > model["requiredBenefit"] else "nearby"), score
