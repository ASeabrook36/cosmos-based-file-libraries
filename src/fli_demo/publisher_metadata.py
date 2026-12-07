"""Locate explicitly declared edition fields in the source's own bounded metadata region."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser

import yaml

KEYS = frozenset({"version", "edition", "revision"})
OTHER_FIELDS = frozenset({"title", "author", "publisher", "date", "published", "language", "identifier", "description"})
KEY = r"[A-Za-z][A-Za-z0-9_.:-]*"
LABEL = re.compile(rf"(?P<key>{KEY}?)[ \t]*:[ \t]*(?P<value>.*)")
PAIR = re.compile(rf"<(?P<key>{KEY})>[ \t]*(?P<value>[^<>]*)[ \t]*</(?P=key)>", re.I)
OPEN = re.compile(rf"<(?P<key>{KEY})>[ \t]*(?P<label>{KEY}?)[ \t]*:[ \t]*(?P<value>[^<>]*)", re.I)
MAX_LINES = 48
MAX_CHARS = 12000
TITLE = re.compile(r"^ {0,3}#(?:[ \t]+|$)")


@dataclass(frozen=True)
class DeclaredEdition:
    line: int
    value: str
    field: str
    format: str


class MetaElement(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pairs = []

    def handle_starttag(self, tag, attrs):
        self.pairs.append((tag, attrs))


def single_value(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1].strip()
    if (
        not value
        or len(value) > 100
        or not any(c.isalnum() for c in value)
        or len(value.split()) > 12
        or not all(c.isalnum() or c in " -_./,–—()+'’" for c in value)
    ):
        return None
    if value.casefold() in {"null", "none", "unknown", "unspecified", "n/a", "tbd"}:
        return None
    return value


def explicit_line(text):
    element = PAIR.fullmatch(text)
    if element:
        key = element["key"].casefold()
        val = element["value"].strip()
        labelled = LABEL.fullmatch(val)
        if labelled:
            if labelled["key"].casefold() != key:
                return None
            val = labelled["value"]
        return key, unescape(val), "element"
    opening = OPEN.fullmatch(text)
    if opening and opening["key"].casefold() == opening["label"].casefold():
        return opening["key"].casefold(), unescape(opening["value"]), "labelled_element"
    if re.fullmatch(r"<meta\s+[^<>]*?/?>", text, re.I):
        parser = MetaElement()
        parser.feed(text)
        if len(parser.pairs) != 1 or parser.pairs[0][0] != "meta":
            return None
        pairs = parser.pairs[0][1]
        attrs = dict(pairs)
        if len(attrs) != len(pairs) or set(attrs) - {"name", "property", "content", "lang"} or not attrs.get("content"):
            return None
        names = [attrs[n] for n in ("name", "property") if attrs.get(n)]
        if len(names) == 1:
            return names[0].casefold(), attrs["content"], "html_meta"
        return None
    plain = LABEL.fullmatch(text)
    if plain:
        return plain["key"].casefold(), plain["value"].strip(), "masthead_label"
    return None


def yaml_fields(body, first, keys):
    # Compose nodes without constructing Python objects or following serialization aliases.
    events = yaml.parse(body, Loader=yaml.BaseLoader)
    if any(
        isinstance(e, yaml.events.AliasEvent) or getattr(e, "anchor", None) or getattr(e, "tag", None) for e in events
    ):
        raise ValueError("Unsupported indirect YAML metadata")
    root = yaml.compose(body, Loader=yaml.BaseLoader)
    if not isinstance(root, yaml.MappingNode):
        return []
    found = []
    for key, value in root.value:
        if not isinstance(key, yaml.ScalarNode) or key.value.casefold() not in keys:
            continue
        if (
            not isinstance(value, yaml.ScalarNode)
            or value.style in {"|", ">"}
            or key.start_mark.line != value.start_mark.line
            or value.start_mark.line != value.end_mark.line
        ):
            raise ValueError("A source edition requires a simple, single-line scalar")
        found.append((first + key.start_mark.line, key.value.casefold(), value.value, "yaml"))
    return found


def toml_fields(body, first, keys):
    parsed = tomllib.loads(body)
    if '"""' in body or "'''" in body:
        raise ValueError("Multiline TOML is outside this location adapter")
    found = []
    for index, line in enumerate(body.splitlines()):
        if line.lstrip().startswith("["):
            break
        pair = re.fullmatch(rf"[ \t]*(?:['\"]?({KEY})['\"]?)[ \t]*=[ \t]*.+", line)
        if not pair or pair[1].casefold() not in keys:
            continue
        val = parsed.get(pair[1])
        if val is None or isinstance(val, (bool, dict, list)):
            raise ValueError("Expected scalar TOML edition")
        found.append((first + index, pair[1].casefold(), str(val), "toml"))
    return found


def declared_edition(lines, fields=KEYS):
    """Return the exact original line of one global declaration; ambiguous scopes produce no binding."""
    keys = frozenset(f.casefold() for f in fields)
    if not keys or any(not re.fullmatch(KEY, f) for f in keys):
        raise ValueError("Invalid publisher edition field")
    raw = [s.rstrip("\r\n") for s in lines[:MAX_LINES]]
    if not raw:
        return None
    raw[0] = raw[0].removeprefix("\ufeff")
    # A long first paragraph must not hide an apparent header far into the document.
    total = 0
    for i, line in enumerate(raw):
        total += len(line) + 1
        if total > MAX_CHARS:
            raw = raw[:i]
            break
    i = next((n for n, line in enumerate(raw) if line.strip()), len(raw))
    found = []
    if i < len(raw) and raw[i] in {"---", "+++"}:
        marker = raw[i]
        closers = {marker, "..."} if marker == "---" else {marker}
        end = next((n for n in range(i + 1, len(raw)) if raw[n] in closers), None)
        if end is None:
            return None
        parser = yaml_fields if marker == "---" else toml_fields
        try:
            found.extend(parser("\n".join(raw[i + 1 : end]), i + 2, keys))
        except (yaml.YAMLError, ValueError, RecursionError):
            return None
        i = end + 1
    title_seen = comment = False
    while i < len(raw):
        original = raw[i]
        text = original.strip()
        n = i + 1
        i += 1
        if comment:
            if "-->" in text:
                if not text.endswith("-->"):
                    break
                comment = False
            continue
        if not text:
            continue
        if original.startswith(("\t", "    ")):
            break
        if text.startswith("<!--"):
            if "-->" not in text:
                comment = True
            elif not text.endswith("-->"):
                break
            continue
        if TITLE.match(original) and not title_seen:
            title_seen = True
            continue
        if (
            text.casefold() in {"<head>", "<html>", "<metadata>", "<!doctype html>"}
            or re.fullmatch(r"<html\s+lang=(?:\"[\w-]+\"|'[\w-]+')\s*>", text, re.I)
            or re.fullmatch(
                r"<\?xml\s+version=(?:\"1\.[01]\"|'1\.[01]')(?:\s+encoding=(?:\"[\w-]+\"|'[\w-]+'))?\s*\?>", text, re.I
            )
        ):
            continue
        result = explicit_line(text)
        if not result:
            malformed = re.match(rf"<({KEY})(?:\s|>)", text)
            if malformed and malformed[1].casefold() in keys:
                return None
            break
        key, value, kind = result
        if key in keys:
            found.append((n, key, value, kind))
        elif key not in OTHER_FIELDS:
            break
    else:
        if len(raw) < len(lines) or comment:
            return None
    if not found:
        return None
    resolved = []
    for n, key, value, kind in found:
        value = single_value(value)
        if value is None:
            return None
        resolved.append(DeclaredEdition(n, value, key, kind))
    if len({e.value.casefold() for e in resolved}) != 1:
        return None
    return resolved[0]
