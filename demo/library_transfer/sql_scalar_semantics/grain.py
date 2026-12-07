"""Describe source row and entity counts separately when the question's noun binds to a native column."""

import re

ID = {"id", "code", "key", "number", "no", "identifier"}
GENERIC = {"record", "row", "entry"}
STOP = {
    "with",
    "that",
    "who",
    "whose",
    "which",
    "in",
    "on",
    "from",
    "at",
    "where",
    "are",
    "is",
    "were",
    "was",
    "have",
    "has",
    "did",
    "do",
    "does",
    "than",
    "for",
    "can",
    "of",
    "participated",
    "participate",
    "played",
    "won",
    "by",
    "belong",
    "belonged",
    "are",
    "had",
}
MODIFIERS = {"a", "an", "the", "distinct", "unique", "different", "total", "all", "there"}


def singular(w):
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("sses", "shes", "ches", "xes")):
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def words(value):
    value = re.sub(r"([a-z])([A-Z])", r"\1 \2", value)
    return [singular(w.lower()) for w in re.findall(r"[A-Za-z]+", value)]


def requested(question):
    s = question.casefold()
    m = re.search(r"\b(?:how many|(?:total )?(?:number|count) of|count (?:the )?(?:number of )?)\s+([^?.,;:]+)", s)
    if not m:
        return None, False
    pieces = words(m.group(1))
    phrase = []
    for word in pieces[:9]:
        if word in STOP:
            break
        if word not in MODIFIERS:
            phrase.append(word)
    return (phrase[-1] if phrase else None), bool(set(pieces[:5]) & {"unique", "distinct", "different"})


def roles(table, noun):
    candidates = []
    for i, col in enumerate(table.columns):
        parts = words(col)
        identity = set(parts) & ID
        foreign = table.references.get(col.casefold())
        is_fk = bool(foreign and noun in words(foreign[0]))
        if noun not in parts and not is_fk:
            continue
        if identity and noun in parts:
            score = 5
        elif is_fk:
            score = 4
        elif parts == [noun]:
            score = 3
        elif "name" in parts:
            score = 2
        else:
            continue
        candidates.append((score, i))
    if not candidates:
        return []
    best = max(v[0] for v in candidates)
    return [i for score, i in candidates if score == best]


def describe(table, question, filters):
    noun, explicit = requested(question)
    raw = table.scalar({"op": "countRows", "filters": filters})
    result = dict(noun=noun, originalRows=raw, entityColumn=None, distinctValue=None, status="unresolved", value=None)
    if noun is None:
        return result
    candidates = roles(table, noun)
    if len(candidates) != 1:
        if not candidates and not explicit and (noun in GENERIC or noun in words(table.table)):
            result.update(status="named rows", value=raw)
        return result
    column = candidates[0]
    val = table.scalar({"op": "countDistinct", "column": column, "filters": filters})
    result.update(entityColumn=table.columns[column], distinctValue=val)
    if explicit:
        result.update(status="explicit distinct", value=val)
    elif raw == val:
        result.update(status="counts coincide", value=raw)
    else:
        result["status"] = "two labelled counts"
    return result
