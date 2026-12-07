"""Deterministic, label-blind mapping from a question and the table's lexical schema to an action."""
import re
from collections import Counter
from functools import lru_cache

from .operation import MISSING, norm, number

WORD=re.compile(r"[^\W_]+")
STOP=set("a an at and are as by did do does for from had has have in into is it of on or than that the their these this to was were what which who will with".split())
GROUPS=("season year years when", "date day when", "points pts point", "wins won victories", "losses lost defeats",
        "school university college", "club team squad", "nation country nationality", "name person player athlete",
        "rank place position ranking", "distance length", "time duration", "score points", "attendance crowd")
GROUPS=[set(group.split()) for group in GROUPS]
QUANT=re.compile(r"\b(?:how many|how much|number of|count of|total number)\b")
DIFF=re.compile(r"\b(?:difference|more [a-z ]{0,20}than|fewer [a-z ]{0,20}than)\b")
EXTREME=re.compile(r"\b(highest|greatest|largest|longest|maximum|most|lowest|smallest|shortest|minimum|least|fewest)\b")
STOP_VALUES=STOP|{"no","yes","one","two","three","four","five","all","total","none","unknown","other"}


def words(text):
    return WORD.findall(norm(text))


def stems(text):
    def stem(w):
        if len(w)>4 and w.endswith("ies"):return w[:-3]+"y"
        if len(w)>4 and w.endswith("s") and not w.endswith("ss"):return w[:-1]
        return w
    return {stem(w) for w in words(text) if w not in STOP}


class Planner:
    def __init__(self,t):
        self.t=t
        self.numeric=[]; self.lexicon={}
        for i,h in enumerate(t.head):
            vals=[row[i] for row in t.rows if norm(row[i]) not in MISSING]
            self.numeric.append(bool(vals) and sum(number(v) is not None for v in vals)/len(vals)>=.8)
            for v in dict.fromkeys(vals):
                kw=" ".join(words(v))
                if not 2<=len(kw)<=75 or len(kw.split())>9 or kw in STOP_VALUES:continue
                self.lexicon.setdefault(kw,[]).append((i,v))

    def col_scores(self,text):
        q=stems(text)
        scores=[]
        for h in self.t.head:
            hh=stems(h)
            exact=len(q&hh)/max(1,len(hh))**.5
            extra=sum(bool(g&q) and bool(g&hh) and not (q&hh&g) for g in GROUPS)
            scores.append(exact+.3*extra)
        return scores

    @staticmethod
    def best(scores,indices):
        ranked=sorted(((scores[i],i) for i in indices),reverse=True)
        if not ranked or ranked[0][0]<=0 or (len(ranked)>1 and ranked[1][0]==ranked[0][0]):return None
        return ranked[0][1]

    def filters(self,q):
        cleaned=" "+" ".join(words(q))+" "
        header=self.col_scores(q); hits=[]
        for phrase,locations in self.lexicon.items():
            place=cleaned.find(" "+phrase+" ")
            if place<0:continue
            candidates=set(c for c,v in locations)
            c=(next(iter(candidates)) if len(candidates)==1 else self.best(header,candidates))
            if c is None:continue
            v=next(v for col,v in locations if col==c)
            hits.append((place+1,place+len(phrase)+1,c,v))
        occupied=[]; flags=[]
        for a,b,c,v in sorted(hits,key=lambda h:(h[0]-h[1],h[0],h[2])):
            if any(a<y and x<b for x,y in occupied):continue
            occupied.append((a,b))
            before=cleaned[:a].strip(); op="eq"
            for marker,kind in (("more than","gt"),("greater than","gt"),("less than","lt"),("fewer than","lt"),
                                ("at least","gte"),("at most","lte"),("before","lt"),("after","gt"),
                                ("other than","neq"),("except","neq"),("not","neq")):
                if before.endswith(" "+marker) or before==marker:
                    op=kind;break
            flags.append((a,dict(column=c,operator=op,value=v)))
        flags.sort(key=lambda h:h[0])
        return [f for _,f in flags]

    def plan(self,q):
        q=norm(q)
        if re.search(r"\b(?:consecutive|median|ratio|percentage change|difference in percentage|standard deviation)\b",q):
            return None
        fs=self.filters(q); scores=self.col_scores(q)
        all_cols=list(range(len(scores))); excluded={f["column"] for f in fs}
        numeric=[i for i in all_cols if self.numeric[i] and i not in excluded]
        selected=self.best(scores,numeric)
        if DIFF.search(q) and len(fs)==2 and selected is not None:
            return dict(op="difference",column=selected,filters=fs[:1],rightFilters=fs[1:])
        if len({(f["column"],f["operator"]) for f in fs})<len(fs):return None
        def op(name,col=None,**other):
            d={"op":name,"filters":fs,**other}
            if col is not None:d["column"]=col
            return d
        extreme=EXTREME.search(q)
        if re.search(r"\b(?:average|mean)\b",q):
            return op("avg",selected) if selected is not None else None
        if re.search(r"\b(?:sum of|combined|in total|total amount|total score|total points)\b",q) and selected is not None:
            return op("sum",selected)
        if extreme:
            one="min" if extreme[1] in {"lowest","smallest","shortest","minimum","least","fewest"} else "max"
            after=self.best(self.col_scores(q[extreme.end():]),numeric)
            metric=after if after is not None else selected
            if metric is None:return None
            before=self.col_scores(q[:extreme.start()])
            projected=self.best(before,[i for i in all_cols if i!=metric and i not in excluded])
            if projected is not None:return op("arg"+one,projected,orderBy=metric)
            if re.match(r"^(?:what|how (?:many|much))\b",q) and not re.match(r"^what (?:team|person|country|club|player|name)\b",q):
                return op(one,metric)
            return None
        if QUANT.search(q):
            dimension=self.best(scores,[i for i in all_cols if i not in excluded])
            if re.search(r"\b(?:different|distinct|unique)\b",q):
                return op("countDistinct",dimension) if dimension is not None else None
            if selected is not None and fs and re.search(r"\b(?:did|does|had|has|were|was|received|earned|scored)\b",q):
                return op("lookup",selected)
            if re.match(r"^how much\b",q):
                return None
            if re.search(r"\b(?:more than|fewer than|less than|after|before|not|without|between)\b",q) and not any(f["operator"]!="eq" for f in fs):
                return None
            return op("countRows")
        if fs:
            result=self.best(scores,[i for i in all_cols if i not in excluded])
            if result is not None:return op("lookup",result)
        return None
