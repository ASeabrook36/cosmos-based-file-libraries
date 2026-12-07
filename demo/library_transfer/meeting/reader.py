"""Search a transcript with its original speaker turns and question-independent topic parents."""
from dataclasses import dataclass
import re
from time import perf_counter

import numpy as np

from demo.library_transfer.reader.engine import Hybrid, slices, tokens, windows

WHOLE = re.compile(r"(?:summari[sz]e|summary|overview).{0,28}(?:whole |entire |this |the )meeting\b(?:[.?!]|$)|(?:whole|entire) meeting", re.I)
ARMS = ("flat", "nearby", "wideNearby", "diverse", "regularParents", "topicParents")


@dataclass(frozen=True)
class Fragment:
    turn: int
    a: int
    b: int
    text: str
    label: str


def unit(vector):
    return vector / max(1e-8, np.linalg.norm(vector))


def relative(scores):
    return scores / max(1e-8, float(np.max(scores)))


class Transcript:
    def __init__(self, turns, encoder):
        self.parts = []
        for n, turn in enumerate(turns):
            content = turn["content"]
            for a,b in slices(content):
                self.parts.append(Fragment(n, a, b, content[a:b], turn["speaker"]))
        self.indices = {}
        self.groups = {}
        all_ids = list(range(len(self.parts)))
        for size, overlap in ((110,0),(190,40),(425,50)):
            groups = list(windows(all_ids, self.parts, size, overlap))
            self.groups[size] = groups
            self.indices[size] = Hybrid([self.render(ids) for ids in groups], encoder)
        self.vectors = self.indices[110].vectors
        self.parents = {"topicParents":self.section_groups(True),"regularParents":self.section_groups(False)}
        self.centroids = {k:np.stack([unit(self.vectors[ids].mean(0)) for ids in v]) for k,v in self.parents.items()}

    def close(self):
        for index in self.indices.values():
            index.db.close()

    def render(self, ids):
        chunks = []
        last = None
        for i in ids:
            part = self.parts[i]
            metadata = (part.turn,part.label)
            if last == metadata:
                chunks.append(part.text)
            else:
                chunks.append(f"\n[T{part.turn} {part.label}] {part.text}")
            last = metadata
        return " ".join(chunks).strip()

    def section_groups(self, inferred):
        count = len(self.vectors)
        sections = max(1, round(count / 9))
        breaks = [0]
        for slot in range(1, sections):
            target = round(slot*count/sections)
            if inferred:
                choices = range(max(breaks[-1]+3,target-3), min(count-2,target+4))
                def continuity(b):
                    left = unit(self.vectors[max(0,b-3):b].mean(0))
                    right = unit(self.vectors[b:b+3].mean(0))
                    return (float(left @ right), abs(b-target), b)
                if choices:
                    target = min(choices, key=continuity)
            breaks.append(target)
        breaks.append(count)
        return [list(range(a,b)) for a,b in zip(breaks,breaks[1:]) if a<b]

    def priorities(self, q, vec, scores, arm):
        if arm in ("flat", "nearby", "wideNearby"):
            size = 425 if arm == "wideNearby" else 190
            s = scores[size]
            for i in np.argsort(-s,kind="stable"):
                yield self.groups[size][i]
                if arm != "flat":
                    choices=[j for j in (i-1,i+1) if 0 <= j < len(s)]
                    if choices:
                        yield self.groups[size][max(choices,key=lambda j:s[j])]
            return
        base = relative(scores[110])
        used = set()
        similarity = np.zeros(len(base))
        whole = WHOLE.search(q) is not None
        if arm != "diverse":
            blocks = self.parents[arm]
            membership = np.empty(len(base),dtype=int)
            medoid = np.empty(len(base))
            for p,ids in enumerate(blocks):
                membership[ids] = p
                medoid[ids] = self.vectors[ids] @ self.centroids[arm][p]
            block_rel = .5 * (1 + self.centroids[arm] @ vec)
            parent_score = np.array([.55*block_rel[j] + .45*float(np.mean(np.sort(base[g])[-2:])) for j,g in enumerate(blocks)])
            used_per = np.zeros(len(blocks))
        for _ in range(min(len(base),38)):
            if arm == "diverse":
                rank = base - .28*similarity
            elif whole:
                rank = .65*medoid + .2*base + .15*parent_score[membership] - .22*similarity - .5*used_per[membership]
            else:
                rank = .56*base + .32*parent_score[membership] + .12*medoid - .2*similarity - .11*used_per[membership]
            if used:
                rank[list(used)] = -np.inf
            best = int(np.argmax(rank))
            used.add(best)
            if arm != "diverse":
                used_per[membership[best]] += 1
            similarity=np.maximum(similarity,self.vectors @ self.vectors[best])
            yield self.groups[110][best]

    def packet(self,q,vec,scores,arm):
        start = perf_counter()
        taken = set()
        ordered = []
        for group in self.priorities(q,vec,scores,arm):
            for i in group:
                if i in taken:
                    continue
                taken.add(i)
                if tokens(self.render(ordered+[i])) <= 900:
                    ordered.append(i)
            if tokens(self.render(ordered)) >= 880:
                break
        text = self.render(ordered)
        return {"tokens":tokens(text),"source":[[self.parts[i].turn,self.parts[i].a,self.parts[i].b] for i in ordered],
                "assemblyMs":1000*(perf_counter()-start)}
