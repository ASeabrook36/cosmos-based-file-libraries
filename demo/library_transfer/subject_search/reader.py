"""Use the location of a literal subject name to retrieve the requested detail from original text."""
import math
import re
from collections import defaultdict

import numpy as np

from demo.library_transfer.reader.engine import STOP, WORD, Hybrid, windows

IGNORE = STOP | set("tell give list explain describe according source document report article would could should any "
                    "about which example examples mentioned stated following correct author information provide "
                    "provided passage what many much main first most name named identify".split())


def parts(text):
    return tuple(x.casefold() for x in WORD.findall(text))


class SubjectSearch:
    def __init__(self, engine):
        self.engine = engine
        self.words = {}
        self.postings = defaultdict(set)
        self.chunks = []
        self.owners = defaultdict(list)
        self.chunk_doc = []
        self.by_doc = defaultdict(list)
        self.by_section = defaultdict(set)
        for i, atom in enumerate(engine.atoms):
            ws = parts(atom.text)
            self.words[i] = ws
            for w in set(ws) - IGNORE:
                self.postings[w].add(i)
        for doc, atom_ids in engine.by_doc.items():
            for group in windows(atom_ids, engine.atoms, 115, 0):
                j = len(self.chunks)
                self.chunks.append(tuple(group))
                self.chunk_doc.append(doc)
                self.by_doc[doc].append(j)
                for i in group:
                    self.owners[i].append(j)
                    self.by_section[doc,engine.atoms[i].section].add(j)
        self.index = Hybrid(["\n".join(engine.atoms[i].text for i in ids) for ids in self.chunks], engine.encoder)

    def close(self):
        self.index.db.close()

    def anchor(self, query):
        words = list(WORD.finditer(query))
        candidates = []
        total = len(self.words)
        for pos, first in enumerate(words):
            for width in range(1,min(4,len(words)-pos)+1):
                last = words[pos+width-1]
                phrase = query[first.start():last.end()]
                ws = parts(phrase)
                content = [w for w in ws if w not in IGNORE and len(w)>1]
                if not content or ws[0] not in content or ws[-1] not in content:
                    continue
                proper = any(w.group()[0].isupper() or any(ch.isdigit() for ch in w.group()) for w in words[pos:pos+width])
                if len(content)<2 and not (proper or len(content[0])>=6):
                    continue
                if not all(w in self.postings for w in content):
                    continue
                ids=set.intersection(*(self.postings[w] for w in content))
                hits=[i for i in sorted(ids) if any(self.words[i][j:j+width]==ws for j in range(len(self.words[i])-width+1))]
                if not 1 <= len(hits) <= max(4,.05*total):
                    continue
                residual=(query[:first.start()]+" "+query[last.end():]).strip()
                if len(set(parts(residual))-IGNORE)<2:
                    continue
                strength=math.log((1+total)/(1+len(hits)))*(1+.27*(len(content)-1))+.75*proper
                candidates.append((strength,len(content),width,-pos,phrase,hits,residual))
        return max(candidates,key=lambda z:z[:4]) if candidates else None

    def packets(self, query):
        e=self.engine
        full=e.encoder.encode([query],cache=False)[0]
        _,order=e._direct(query,full)
        ordinary=[e.flat[i].keys for i in order]
        baseline=e._pack(ordinary,900)
        selected=self.anchor(query)
        arms=("residual","occurrence","sectionOccurrence")
        if not selected:
            return {name:baseline for name in arms}, None
        _,_,_,_,phrase,hits,residual=selected
        vec=e.encoder.encode([residual],cache=False)[0]
        scores=self.index.scores(residual,vec)
        scopes={(e.atoms[i].doc,e.atoms[i].section) for i in hits}
        physical,structural=set(),set()
        for i in hits:
            atom=e.atoms[i]
            members=self.by_section[atom.doc,atom.section]
            for anchor in self.owners[i]:
                def distance(j):
                    return (abs(j-anchor),j)
                limit=min(32,len(members)) if atom.head else 5
                nearby=sorted(self.by_doc[atom.doc],key=distance)[:limit]
                physical.update(nearby)
                if atom.head:
                    structural.update(sorted(members,key=distance)[:limit])
                else:
                    structural.update(members.intersection(nearby))
        def pack(pool,heading):
            relevant=sorted(pool,key=lambda j:(-scores[j],j))
            supplement=[]
            original=set(ordinary[0])
            for j in relevant:
                ids=list(self.chunks[j])
                if heading:
                    # Select only source atoms actually in a section containing the literal subject.
                    ids=[i for i in ids if (e.atoms[i].doc,e.atoms[i].section) in scopes]
                if not ids or not set(ids)-original:
                    continue
                if heading:
                    a=e.atoms[ids[0]]
                    start=e.sections[(a.doc,a.section)][0]
                    if e.atoms[start].head and start not in ids:
                        ids=[start,*ids]
                supplement.append(ids)
                original.update(ids)
                if len(supplement)==2:
                    break
            return e._pack([ordinary[0],*supplement,*ordinary[1:]],900)
        variants={"residual":pack(range(len(self.chunks)),False),"occurrence":pack(physical,False),
                  "sectionOccurrence":pack(structural,True)}
        info=dict(phrase=phrase,residual=residual,matchingSourceAtoms=len(hits),distinctFiles=len({e.atoms[i].doc for i in hits}),
                  sampleOriginal=e._source(hits[0]),matchingPhysicalWindows=len(physical),matchingSectionWindows=len(structural))
        return variants,info
