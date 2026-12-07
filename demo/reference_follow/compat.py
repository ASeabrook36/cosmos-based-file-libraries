"""Read named service subsections and prose entries in addition to explicit directory/code headings."""

from __future__ import annotations

import re
from collections import defaultdict

from demo.reference_follow import reader as core

# A leading code is an entry only when the sentence declares the code's destination or meaning.
DECLARATION = re.compile(rf"^(?P<key>{core.CODE.pattern})\s+(?i:sends?|directs?|routes?|assigns?|designates?|maps?)\b")
LEADING_CODE = re.compile(rf"^(?:[-*+]\s+)?[*`]*(?P<key>{core.CODE.pattern})")
KINDS = ("directory", "register", "list", "index", "catalog", "catalogue", "roster")
NAME_START = re.compile(r"(?:^|[,;:(\[.!?]|\b(?:the|in|from|under|via|see|consult|open|check|use|or|and))\s*$", re.I)


def spellings(title):
    """Whole-word spellings of an authored subsection, varying only the final ordinary noun's number."""
    if not re.fullmatch(r"[\w]+(?:[ -]+[\w]+)*", title):
        return ()
    *head, word = re.split(r"[ -]+", title.casefold())
    if word.endswith("ies") and len(word) >= 5:
        forms = {word, word[:-3] + "y"}
    elif word.endswith(("ches", "shes", "xes", "sses")):
        forms = {word, word[:-2]}
    elif len(word) >= 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        forms = {word, word[:-1]}
    elif word.endswith(("ch", "sh", "x", "ss")):
        forms = {word, word + "es"}
    elif word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        forms = {word, word[:-1] + "ies"}
    else:
        forms = {word, word + "s"}
    return sorted(" ".join([*head, form]) for form in forms)


class DirectoryNames(dict):
    """Keep source spellings and all scope IDs sharing the same authored or equivalent name."""

    def __init__(self, exact, aliases):
        super().__init__(exact)
        self.aliases = aliases

    def __getitem__(self, name):
        words = re.sub(r"[ -]+", " ", name)
        return list(dict.fromkeys([*self.get(name, ()), *self.aliases.get(words, ())]))


class ScopePattern:
    def __init__(self, exact, aliases):
        self.aliases = aliases
        alternatives = [r"[ -]+".join(re.escape(w) for w in a.split()) for a in sorted(aliases, key=len, reverse=True)]
        self.pattern = re.compile(exact + r"|(?<![\w-])(?:" + "|".join(alternatives) + r")(?![\w-])", re.I)

    def finditer(self, line):
        for match in self.pattern.finditer(line):
            words = re.sub(r"[ -]+", " ", core.normalize(match.group()))
            # "Northern lamp-box register, code B6" does not name a subsection called "Lamp boxes".
            if words not in self.aliases or NAME_START.search(line[: match.start()]):
                yield match


class Library(core.Library):
    def __init__(self, corpus):
        super().__init__(corpus)
        try:
            aliases = defaultdict(list)
            for section_ids in self.directories.values():
                for sid in section_ids:
                    owner = self.nodes[sid]
                    for child_id in self.children[sid]:
                        child = self.nodes[child_id]
                        if child.kind == "passage":
                            self._prose_entries(owner, child)
                            continue
                        title = child.path[-1]
                        if core.entry_key(title) or core.DIRECTORY_WORD.search(title):
                            continue
                        count = sum(
                            self._prose_entries(child, passage)
                            for ref in self.children[child.id]
                            if (passage := self.nodes[ref]).kind == "passage"
                        )
                        if count:
                            for spelling in spellings(title):
                                for kind in KINDS:
                                    aliases[f"{spelling} {kind}"].append(child.id)
            if aliases:
                self.directories = DirectoryNames(self.directories, aliases)
                self.name_pattern = ScopePattern(self.name_pattern.pattern, aliases)
        except BaseException:
            self.close()
            raise

    def _prose_entries(self, owner, passage):
        count = 0
        for line in range(passage.start, passage.end + 1):
            match = DECLARATION.match(passage.doc.lines[line - 1].strip())
            if not match or not (key := core.entry_key(match["key"])):
                continue
            end = line
            while end < passage.end and not LEADING_CODE.match(passage.doc.lines[end].strip()):
                end += 1
            self.entries[owner.id, key.casefold()].append(core.Entry(passage.id, line, end))
            count += 1
        return count

    def session(self, arm):
        core.tools_for(arm)
        return Session(self, arm)


class Session(core.Session):
    def _follow(self, args):
        names = self.library.directories
        if not (
            isinstance(names, DirectoryNames)
            and isinstance(args, dict)
            and {"directory", "id"} <= args.keys() <= {"id", "code", "directory"}
            and all(isinstance(v, str) and 0 < len(v.strip()) <= 512 for v in args.values())
        ):
            return super()._follow(args)
        allowed = names[core.normalize(args["directory"])]
        if allowed:
            referenced = self.library.references(self._origin(args["id"]))
            code = args.get("code", "").strip().casefold()
            owners = {o for o, k in referenced if o in allowed and (not code or k.casefold() == code)}
            if len(owners) > 1:
                return core.empty("Ambiguous directory spelling across multiple referenced scopes. Use search or read.")
            if len(owners) == 1:
                owner = self.library.nodes[owners.pop()]
                args = {**args, "directory": owner.path[-1]}
        return super()._follow(args)
