"""Prespecified coarser resampling of the actual named software product or statute."""

from collections import Counter,defaultdict
from pathlib import Path

from demo.library_transfer.analysis import paired
from demo.library_transfer.eval import study
from demo.library_transfer.versioned_library import native,prepare,reader

ALIASES={
    "Legal":{
        "Income Tax (Earnings and Pensions) Act":("income tax (earnings and pensions)", "itepa","sip code"),
        "Finance Act 2003":("finance act 2003",),
        "Equality Act":("equality act",),
        "Data Protection Act":("data protection act",),
        "Localism Act":("localism act",),
    },
    "Software":{
        "Java JDK":("jdk",),"MySQL":("mysql",),"TensorRT-LLM":("tensorrt","trtllm"),
        "Kubernetes":("kubernetes",),"ROS 2":("ros 2",),"pandas":("pandas",),
        "Node.js":("node.js","asyncresource."),"PyTorch":("pytorch","batch_first"),
        "Wireshark":("wireshark",),"TensorFlow":("tensorflow",),"Docker Engine":("docker engine","docker_engine"),
        "Python":("object identity tests",),"PostgreSQL":("postgresql",),"Go":("golang",),
    },
}
DEST=prepare.OUT/"authority-sensitivity"


def freeze():
    DEST.mkdir(exist_ok=True)
    mapping={}
    for d,patterns in ALIASES.items():
        for q in study.read(prepare.OUT/d/"questions.json"):
            matches=[name for name,terms in patterns.items() if any(t in q["question"].casefold() for t in terms)]
            assert len(matches)==1, (q["id"],matches)
            mapping[q["id"]]=[d,matches[0]]
    study.write_once(DEST/"protocol.json",dict(
        method="Cluster all questions on each named Act or product, resampling within the two domains. "
               "Four questions name only the SIP code or a characteristic interface/language idiom; document all assigned aliases. "
               "This sensitivity supplements the benchmark's question-cluster intervals. Freeze before reading native grades.",
        inputs={d:study.filehash(prepare.OUT/d/"questions.json") for d in ALIASES}, aliases={d:{k:list(t) for k,t in w.items()} for d,w in ALIASES.items()},
        mapping=mapping,code=study.filehash(Path(__file__)),
    ))
    return mapping


def run():
    mapping=freeze()
    contrast=defaultdict(lambda: defaultdict(dict))
    for domain in ALIASES:
        out=native.stage(domain)
        acts=study.read(out/"answers.json")
        exclude={(a["tier"],a["id"],a["arm"]) for a in acts if a["failed"]}
        for v in study.read(out/"reviews.json")["rows"]:
            case=(v["tier"],v["id"])
            assert mapping[case[1]][0]==domain
            row=dict(genre=domain,supported=v["supported"] and (*case,v["arm"]) not in exclude)
            for subset in ["all",domain]:
                contrast[subset][case][v["arm"]]=row
    clusters={i:"/".join(pair) for i,pair in mapping.items()}
    out={}
    for g,rows in contrast.items():
        out[g]={control:paired(rows,control,"differences",clusters) for control in reader.ARMS[:-1]}
    study.write_once(DEST/"results.json",dict(arms=out,sourceCounts=dict(Counter(clusters.values()))))


if __name__=="__main__":
    import sys
    freeze() if sys.argv[1:]==["freeze"] else run()
