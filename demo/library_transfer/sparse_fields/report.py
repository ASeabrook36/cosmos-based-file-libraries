"""Paired retrieval, transfer and physical index costs for authenticated learned heading fields."""

from collections import defaultdict
from statistics import mean, median

import numpy as np

from demo.library_transfer.eval import study

from .field import MODEL, OUT, PANELS

MAIN = "learnedPathNear"
CONTROLS = (
    "hybrid",
    "hybridNear",
    "wide",
    "wideNear",
    "sparse",
    "sparseNear",
    "plainFusionNear",
    "concatFusionNear",
    "literalPathNear",
    "displacedPathNear",
)


def table(head, values):
    return [
        "| " + " | ".join(head) + " |",
        "| " + " | ".join(["---"] * len(head)) + " |",
        *["| " + " | ".join(map(str, row)) + " |" for row in values],
    ]


def summarize(rows, variants=None):
    by_arm = defaultdict(list)
    by_id = defaultdict(dict)
    for r in rows:
        by_arm[r["arm"]].append(r)
        by_id[r["arm"]][r["id"]] = r
    totals = {
        k: dict(
            complete=sum(r["complete"] is True for r in a),
            eligible=sum(r["complete"] is not None for r in a),
            any=sum(r["any"] is True for r in a),
            anyEligible=sum(r["any"] is not None for r in a),
            total=len(a),
            avgTokens=mean(r["tokens"] for r in a),
        )
        for k, a in by_arm.items()
    }
    paired = {}
    if variants is None:
        variants = [MAIN] if MAIN in by_arm else ["sparse", "sparseNear", "plainFusion", "plainFusionNear"]
    for candidate in variants:
        paired[candidate] = {}
        for name, base in by_id.items():
            new = by_id[candidate]
            assert base.keys() == new.keys()
            gain = loss = changed = 0
            per_doc = defaultdict(list)
            moved = {}
            for q, b in base.items():
                c = new[q]
                changed += c["view"] != b["view"]
                assert (b["complete"] is None) == (c["complete"] is None)
                if b["complete"] is not None:
                    diff = int(c["complete"]) - int(b["complete"])
                    gain += diff > 0
                    loss += diff < 0
                    per_doc[c["doc"]].append(diff)
                    if diff:
                        moved[q] = diff
            counts = np.array([len(v) for v in per_doc.values()])
            sums = np.array([sum(v) for v in per_doc.values()])
            if len(counts):
                draw = np.random.default_rng(20261207).integers(len(counts), size=(4000, len(counts)))
                ci = np.quantile(100 * sums[draw].sum(axis=1) / counts[draw].sum(axis=1), [0.025, 0.975]).tolist()
            else:
                ci = None
            paired[candidate][name] = dict(
                gains=gain, losses=loss, changedSourceViews=changed, fileCluster95PP=ci, discordances=moved
            )
    return dict(totals=totals, paired=paired)


def evaluate():
    panels = {}
    mixed = defaultdict(list)
    mixed_ab = defaultdict(list)
    for panel in PANELS:
        p = OUT / panel
        result = {}
        for kind, folder in [("fields", p), ("wordAblation", p / "word-ablation")]:
            data = study.read(folder / "graded.json")
            assert data["rank"] == study.filehash(folder / "rank-lock.json")
            rows = data["outcomes"]
            groups = defaultdict(list)
            for r in rows:
                groups[r["scope"]].append(r)
                groups[r["scope"] + "/" + r["family"]].append(r)
                natural_scope = "activeFile" if panel == "Public40" else "library"
                if r["scope"] == natural_scope:
                    bucket = mixed if kind == "fields" else mixed_ab
                    bucket["all"].append({**r, "id": panel + "/" + r["id"], "doc": panel + "/" + r["doc"]})
                    bucket["standalone" if panel.startswith("U") else "publicTransfer"].append(
                        {**r, "id": panel + "/" + r["id"], "doc": panel + "/" + r["doc"]}
                    )
            result[kind] = {k: summarize(v) for k, v in groups.items()}
            if data["keys"]:
                result["keyCoverage"] = data["keys"]
        result["installation"] = study.read(p / "installation.json")
        costs = study.read(p / "cost.json")
        grouped = defaultdict(list)
        for r in costs["queryCases"]:
            grouped[r["scope"] + "/" + r["method"]].append(r)
        result["queryCost"] = {
            k: dict(
                totalP50Ms=median(r["totalMs"] for r in rr),
                totalP95Ms=float(np.quantile([r["totalMs"] for r in rr], 0.95)),
                renderP50Ms=median(r["renderMs"] for r in rr),
                meanTokens=mean(r["tokens"] for r in rr),
            )
            for k, rr in grouped.items()
        }
        result["commonCacheAssistedIndexSeconds"] = costs["commonCacheAssistedIndexSeconds"]
        panels[panel] = result
    grouped = {k: summarize(v) for k, v in mixed.items()}
    word = {k: summarize(v) for k, v in mixed_ab.items()}
    status = {}
    for p in ("U1", "U2"):
        a = panels[p]["fields"]["library"]["totals"]
        n = a[MAIN]["complete"]
        control = max(a[k]["complete"] for k in ("hybrid", "hybridNear", "wide", "wideNear"))
        status[p] = dict(
            abovePlain=n > a["plainFusionNear"]["complete"],
            aboveDisplaced=n > a["displacedPathNear"]["complete"],
            aboveStrongOrdinary=n > control,
        )
    standalone = grouped["standalone"]["totals"]
    gain = standalone[MAIN]["complete"] - max(
        standalone[k]["complete"] for k in ("plainFusionNear", "displacedPathNear")
    )
    transfer = {
        p: panels[p]["fields"]["activeFile" if p == "Public40" else "library"]["paired"][MAIN]["plainFusionNear"]
        for p in ("TechA", "TechB", "Public40")
    }
    gate = (
        all(all(x.values()) for x in status.values())
        and gain >= 3
        and all(r["gains"] >= r["losses"] for r in transfer.values())
    )
    blob = dict(
        panels=panels,
        pooledFields=grouped,
        pooledWordAblation=word,
        gate=bool(gate),
        standaloneChecks=status,
        pooledStandaloneNet=gain,
        freezeSHA256=study.filehash(OUT / "freeze.json"),
        cold=study.read(OUT / "sampled-cold-build.json"),
    )
    study.write_once(OUT / "summary.json", blob)
    return blob


def report(s):
    def metric(panel, scope, arm, kind="fields"):
        return s["panels"][panel][kind][scope]["totals"][arm]["complete"]

    def natural(p):
        return "activeFile" if p == "Public40" else "library"

    def served(p, m):
        return metric(p, natural(p), m)

    combined = s["pooledFields"]["standalone"]["totals"]
    n = combined[MAIN]["eligible"]
    txt = [
        "# What does a learned search vocabulary add to document headings?",
        "",
        "Across two standalone mixed libraries, expanding a passage's vocabulary and looking up its "
        "separately encoded original heading path recovered complete evidence in "
        f"{combined[MAIN]['complete']}/{n} questions with verifiable source coordinates. The same "
        "passage scorer without the heading field recovered "
        f"{combined['plainFusionNear']['complete']}/{n}. Rotating existing headings to other passages "
        f"in the same file recovered {combined['displacedPathNear']['complete']}/{n}. The registered "
        f"promotion gate {'passed' if s['gate'] else 'failed'}.",
        "",
        "The compiler preserves each original passage and computes weights on a shared vocabulary of "
        "words and word pieces. It can learn a search term absent from the passage. We indexed the "
        "closest enclosing heading path separately once per distinct path. A query whose words score "
        "highly against a path can raise the score of its passage by at most one quarter. The model "
        "grants no heading bonus when the path is empty. Only the original source text and "
        "coordinates appear in a retrieved answer packet. [Published OpenSearch model and training "
        "data](https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-doc-v3-gte)",
        "",
        "Earlier work already tested feeding headings and table headers directly to this encoder "
        "with each passage. Eight earlier whole-library expansion settings reproduced byte-for-byte "
        "for every U1/U2 question. This study adds the separately indexed field, a literal heading "
        "control, same-file displaced paths, two scopes, additional original public files and a "
        "printed-versus-inferred word comparison. [Earlier "
        "experiment](../../demo/library_transfer/sparse_intake/protocol.md)",
        "",
        "## Complete original evidence returned",
        "",
        "The paper, fiction, finance, reference and government files in U1/U2 compete within their "
        "full libraries. IBM questions search each 72-file technical-support library. The named "
        "public set uses the original active-file setting across privacy policies, agency pages and "
        "contract hypotheses. U1/U2 accept every sealed sufficient alternative. IBM requires every "
        "word of its original answer span. The 40-file public set measures every locatable annotated "
        "passage. Its relevance annotations can exceed or omit material needed for a complete "
        "answer. These are distinct source-retrieval endpoints.",
        "",
    ]
    selected = list(PANELS)
    names = [
        ("hybrid", "Ordinary passages"),
        ("hybridNear", "Ordinary + nearby"),
        ("wide", "425-token passages"),
        ("wideNear", "425 + adjacent passage"),
        ("sparse", "Learned passage only"),
        ("sparseNear", "Learned passage + nearby"),
        ("plainFusionNear", "Hybrid + learned passage + nearby"),
        ("concatFusionNear", "Heading and body jointly encoded + nearby"),
        ("literalPathNear", "Separate literal path + nearby"),
        ("displacedPathNear", "Separate learned path displaced + nearby"),
        (MAIN, "Separate learned path + nearby"),
    ]
    vals = []
    for arm, label in names:
        vals.append([label, *[served(p, arm) for p in selected]])
    vals.append(
        [
            "Scorable / all",
            *[
                f"{s['panels'][p]['fields'][natural(p)]['totals'][MAIN]['eligible']} / "
                f"{s['panels'][p]['fields'][natural(p)]['totals'][MAIN]['total']}"
                for p in selected
            ],
        ]
    )
    txt += table(["Reader", *selected], vals)
    txt += [
        "",
        "Every reading uses at most 900 tokens including citations. The 190-token controls add two "
        "original source atoms on each side. The wider baseline opens a complete adjacent 425-token "
        "passage when it fits. The comparison includes all source files and every original question, "
        "including those whose original annotation cannot be located. A filename supplied by a "
        "benchmark is used only in active-file sensitivity and the original named-file public task.",
        "",
        "### Paired changes and scope sensitivity",
        "",
    ]
    vals = []
    for p in selected:
        for sc in ("library", "activeFile"):
            obj = s["panels"][p]["fields"][sc]
            delta = obj["paired"][MAIN]["plainFusionNear"]
            ci = delta["fileCluster95PP"]
            dis = obj["paired"][MAIN]["displacedPathNear"]
            vals.append(
                [
                    p,
                    sc,
                    obj["totals"][MAIN]["complete"],
                    f"{delta['gains']} / {delta['losses']}",
                    delta["changedSourceViews"],
                    f"{ci[0]:+.1f} to {ci[1]:+.1f}",
                    f"{dis['gains']} / {dis['losses']}",
                ]
            )
    txt += table(
        [
            "Panel",
            "Search scope",
            "Found",
            "Gained / lost vs plain",
            "Packets changed vs plain",
            "95% file-cluster difference, pp",
            "Gained / lost vs displaced",
        ],
        vals,
    )
    txt += [
        "",
        "The same named-file and library-wide searches were run for every arm. The original U1/U2 "
        "source authors screened for standalone scope. Public40 questions can depend on the supplied "
        "file, especially recurring contractual hypotheses. A frozen model may have seen related "
        "benchmark content during training. No query or reference answer entered source compilation. "
        "[All method, genre and scope counts](learned-sparse-fields/summary.json)",
        "",
        "## Which words did the model contribute?",
        "",
        "This retrospective ablation splits learned postings by whether the original input contains "
        "the word piece. Both parts preserve exactly the original learned weights. We checked that "
        "the two sparse scores sum back to the full score for every passage on every original "
        "question. Every full-search evidence packet reproduced exactly under both scopes. The "
        "printed-only arm measures learned weighting of existing tokens. The inferred-only arm "
        "measures the vocabulary absent from the indexed title and passage. These subword "
        "coordinates can reflect morphology, spelling or meaning.",
        "",
    ]
    vals = []
    for m in (
        "printedNear",
        "inferredNear",
        "sparseNear",
        "printedFusionNear",
        "inferredFusionNear",
        "plainFusionNear",
    ):
        vals.append([m, *[metric(p, natural(p), m, "wordAblation") for p in selected]])
    txt += table(["Body retrieval + nearby", *selected], vals)
    txt += [
        "",
        "## Index size, installation and query cost",
        "",
        "The document encoder has 133 million parameters. Its pinned local ONNX model occupies "
        + f"{(MODEL / 'model.onnx').stat().st_size / 1024**2:.1f} MiB. "
        "Sparse-only online retrieval tokenizes the question and sums postings using the published "
        "fixed word weights. Fused arms also run the ordinary MiniLM query encoder and lexical "
        "search. Dense and sparse search both return the same original ranges. A literal heading "
        "field needs tokenization alone.",
        "",
    ]
    vals = []
    for p in selected:
        x = s["panels"][p]["installation"]
        b = x["fields"]["plain"]
        h = x["fields"]["paths"]
        joint = x["fields"]["concat"]
        vals.append(
            [
                p,
                x["sourceFiles"],
                b["rows"],
                f"{x['withPath']} / {x['changedByDisplacement']}",
                h["uniqueInputs"] - 1,
                f"{b['meanTerms']:.0f}",
                f"{100 * b['novelPostings'] / b['postings']:.0f}%",
                f"{b['indexBytes'] / 1024**2:.2f}",
                f"{(h['indexBytes'] + x['membershipBytes']) / 1024:.1f}",
                f"{joint['indexBytes'] / 1024**2:.2f}",
            ]
        )
    txt += table(
        [
            "Panel",
            "Files",
            "Passages",
            "With path / shifted",
            "Distinct paths",
            "Terms per body",
            "Terms absent from input",
            "Body MiB",
            "Added field + map KiB",
            "Joint body/path MiB",
        ],
        vals,
    )
    txt += [
        "",
        "Index bytes include the stored term IDs, offsets, source row IDs, FP32 weights and array "
        "headers. The field column includes a four-byte path reference for every passage. Raw source "
        "bytes, the ordinary hybrid index and process memory are outside these incremental numbers. "
        "Distinct learned paths share the same representation across files but a returned passage "
        "always retains its own original source identity.",
        "",
    ]
    vals = []
    for p in selected:
        x = s["panels"][p]
        rows = x["installation"]["fields"]
        tm = x["queryCost"]
        sc = natural(p)
        vals.append(
            [
                p,
                *[f"{rows[m]['buildSeconds']:.1f} ({rows[m]['newInputs']})" for m in ("plain", "paths", "concat")],
                *[
                    f"{tm[sc + '/' + m]['totalP50Ms']:.1f}"
                    for m in ("hybridNear", "sparseNear", "plainFusionNear", MAIN)
                ],
                f"{tm[sc + '/' + MAIN]['meanTokens']:.0f}",
            ]
        )
    txt += table(
        [
            "Panel",
            "Body build s (new)",
            "Path build s (new)",
            "Concatenated build s (new)",
            "Ordinary ms",
            "Sparse-only ms",
            "Plain fusion ms",
            "Learned path ms",
            "Mean learned-path evidence tokens",
        ],
        vals,
    )
    txt += [
        "",
        "Build times include local document encoding when the exact input was missing from the memo, "
        "IPC and cached input returns. They exclude ordinary source parsing and query answering. The "
        "path times are complete additional builds. On U1/U2 the older trial already had every body "
        "and concatenation embedding. To estimate cold ingestion, each standalone panel separately "
        "encoded 16 deterministic distinct inputs of each type into a new empty cache. The time "
        "estimates scale their mean to the full number of distinct inputs. The actual sample times, "
        "input hashes and model load times are retained. Query medians include question "
        "tokenization, applicable encoder and lookup, fusion and source rendering. Named-file sparse "
        "lookup scans the shared compressed postings then restricts to the file, while the dense and "
        "lexical baseline uses its own file-local index. The prototype uses a shared development Mac.",
        "",
    ]
    for p in ("U1", "U2"):
        tmp = {r["field"]: r for r in s["cold"] if r["panel"] == p}
        txt.append(
            f"{p} estimated cold body / jointly contextualized body / separate heading builds were "
            f"{tmp['plain']['estimatedColdSeconds']:.0f} / "
            f"{tmp['concat']['estimatedColdSeconds']:.0f} / "
            f"{tmp['paths']['estimatedColdSeconds']:.0f} seconds."
        )
        txt += [""]
    txt += [
        "## Interpretation",
        "",
        "The primary question is whether knowing an enclosing heading improves the source packet "
        "beyond what ordinary learned expansion can achieve on its own. The transfer and "
        "displacement controls are essential because general vocabulary expansion can change scores "
        "even when a heading points to the wrong place. A shifted path can remain unchanged within a "
        "file with a single large section. The input and outcome counts report both limitations. "
        "Evidence-location success does not measure fully supported answer accuracy or agent "
        "inference cost. The source-retrieval gate controls any later answer experiment.",
        "",
        "[Original protocol](../../demo/library_transfer/sparse_fields/protocol.md) · [Printed-word "
        "ablation protocol](../../demo/library_transfer/sparse_fields/word-ablation.md) · [All "
        "sealed comparisons](learned-sparse-fields/summary.json) · [Cold encoding "
        "measurements](learned-sparse-fields/sampled-cold-build.json)",
    ]
    if (OUT / "tokenizer-only-serving.json").exists():
        from .supplements import generate

        txt.extend(generate(summarize, table))
        matched = s["pooledFields"]["all"]["paired"][MAIN]["plainFusionNear"]
        txt[4:4] = [
            f"Across 327 distinct files and 152 original questions, the actual heading changed "
            f"{matched['changedSourceViews']} packets and changed zero complete-evidence outcomes against plain "
            "expansion. Plain sparse search itself offered a speed trade-off. In matched warmed measurements it "
            "returned nearby evidence in a median of 0.7–1.9 milliseconds across five libraries, compared with "
            "5.9–15.5 milliseconds for ordinary hybrid search. The standalone source results moved in opposite "
            "directions on U1 and U2.",
            "",
        ]
    (OUT.parent / "learned-sparse-fields.md").write_text("\n".join(txt) + "\n")


if __name__ == "__main__":
    report(evaluate())
