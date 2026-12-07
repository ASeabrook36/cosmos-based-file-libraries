"""Ordinary hybrid text packets and their completely visible original cells."""
from decimal import Decimal
from time import perf_counter

import numpy as np

from fli.extraction import _rows_to_sections
from demo.library_transfer.paper_tree.nodes import Node,Source
from demo.library_transfer.paper_tree.pack import Packet
from demo.library_transfer.reader.engine import Hybrid,tokens


def labeled(t):
    lines=[];spans={};pos=0
    for r,row in enumerate(t.rows,1):
        if not any(v.strip() for v in row):continue
        start=f"Row {r+1}. "
        chunks=[]
        for c,v in enumerate(row):
            v=v.strip()
            if not v:continue
            label=t.head[c].strip() or f"column {c+1}"
            lead=("; " if chunks else "")+label+": "
            start+=lead;low=pos+len(start);start+=v
            spans[r,c]=(low,low+len(v));chunks.append(c)
        lines.append(start);pos+=len(start)+1
    result="\n".join(lines)
    native=_rows_to_sections("Table",[t.head,*t.rows])
    assert result=="\n".join(s.text for s in native)
    return result,spans


def complete_cells(offsets, ranges):
    intervals=[]
    for a,b in sorted(ranges):
        if intervals and a<=intervals[-1][1]:
            intervals[-1]=(intervals[-1][0],max(b,intervals[-1][1]))
        else:intervals.append((a,b))
    return {key for key,(x,y) in offsets.items() if key[0]>0 and any(a<=x and y<=b for a,b in intervals)}


def ordinary(t,title,q,doc,encoder):
    start=perf_counter(); vector=encoder.encode([q],cache=False)[0];query_ms=(perf_counter()-start)*1000
    result={}
    for shape,(text,loc) in (("compact",(t.literal,t.spans)),("labels",labeled(t))):
        src=Source(text)
        for width in (190,425):
            nodes=src.windows(width,width//10)
            ix=Hybrid([title+"\n"+text[n.lo:n.hi] for n in nodes],encoder)
            try:
                start=perf_counter()
                scores=ix.scores(q,vector);order=np.argsort(-scores,kind="stable").tolist()
                flat_ms=query_ms+(perf_counter()-start)*1000
                begin=perf_counter();near=[]
                for j in order:
                    near.append(j)
                    choices=[k for k in (j-1,j+1) if 0<=k<len(nodes)]
                    if choices:near.append(max(choices,key=lambda k:scores[k]))
                near=list(dict.fromkeys(near));near_ms=flat_ms+(perf_counter()-begin)*1000
                for method,ranks,ms in (("flat",order,flat_ms),("near",near,near_ms)):
                    for cap in (160,900):
                        begin=perf_counter();packet=Packet(src,doc,cap)
                        for j in ranks:
                            if packet.cap-packet.used<15:break
                            if not packet.full(nodes[j],nodes[j]):packet.crop(nodes[j],nodes[j])
                        visible=complete_cells(loc,packet.spans)
                        elapsed=ms+(perf_counter()-begin)*1000
                        result[f"{shape}/{method}{width}/{cap}"]=(visible,dict(tokens=packet.used,ms=elapsed,
                            spans=packet.spans,textSHA256=__import__("hashlib").sha256("\n\n".join(packet.parts).encode()).hexdigest()))
            finally:ix.db.close()
        for cap in (160,900):
            packet=Packet(src,doc,cap);node=Node(0,len(text));fits=packet.full(node,node)
            result[f"{shape}/whole/{cap}"]=(complete_cells(loc,packet.spans),dict(tokens=packet.used,ms=0,
                            spans=packet.spans,textSHA256=__import__("hashlib").sha256("\n\n".join(packet.parts).encode()).hexdigest(),fits=fits))
    return result
