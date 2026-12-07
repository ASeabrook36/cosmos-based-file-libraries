"""Run the frozen authored-title link reader and name-only control through matched native MCP tools."""

import json
import sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import interactive
import interactive_tools
import study

from demo.library_transfer import reader
from demo.library_transfer.scoped.reader import ScopedLibrary
from demo.library_transfer.title_links.reader import Links

HERE = Path(__file__).resolve().parent
ARMS = {"flat", "nearby", "named", "linked"}
BASE_BROKER = interactive_tools.broker


class LinkScope:
    def __init__(self, corpus, encoder, extra_records=()):
        if extra_records:
            raise ValueError("The title reader requires only the authored source")
        metadata = json.loads((Path(corpus).parent / "provenance.json").read_bytes())["files"]
        self.library = ScopedLibrary(corpus, encoder, metadata)
        e = self.library.global_index
        self.by_doc, self.lines, self.atoms = e.by_doc, e.lines, e.atoms
        self._pack = e._pack
        self.routes = {None: Links(e)}

    def packet(self, question, arm, budget=900, document=None):
        if arm not in ARMS or not isinstance(question, str) or not question.strip():
            raise ValueError("Invalid arm or search")
        start = perf_counter()
        resolved = self.library.resolver.resolve(question)
        if document is None:
            scope, query, reason = resolved.document, resolved.query, resolved.reason
        else:
            if document not in self.by_doc:
                raise ValueError("Unknown source document")
            scope = document
            query = resolved.query if resolved.document == scope else question
            reason = "explicit filename"
        e = self.library.get_engine(scope)
        if arm in {"named", "linked"} and scope not in self.routes:
            self.routes[scope] = Links(e)
        setup_ms = (perf_counter() - start) * 1000
        if arm in {"named", "linked"}:
            result = self.routes[scope].packet(query, arm, budget)
        else:
            result = e.packet(query, arm, budget)
        return {
            **result,
            "resolvedDocument": scope,
            "searchQuery": query,
            "resolution": reason,
            "scopeSetupMs": setup_ms,
            "retrievalMs": 1000 * (perf_counter() - start),
        }

    def close(self):
        for route in self.routes.values():
            route.close()
        self.library.close()


def broker(args):
    with patch.object(reader, "Engine", LinkScope):
        BASE_BROKER(args)


def freeze(args, out):
    assert set(args.arms) == ARMS and not args.first_per_family and args.extra is None
    prior = study.root_for(args.openings)
    design, packets = study.verify_seal(prior)
    assert ARMS <= set(design["arms"]) and design["cap"] == 900
    corpus = study.ROOT / design["fixture"] / "corpus"
    selected = sorted(packets.values(), key=lambda x: (x["genre"], x["id"]))
    extras = [
        Path(__file__),
        Path(interactive.__file__),
        Path(interactive_tools.__file__),
        HERE / "link-protocol.md",
        HERE / "interactive-protocol.md",
        study.TRIAL / "scoped/reader.py",
        study.TRIAL / "title_links/reader.py",
        study.ROOT / "src/fli_demo/section_mcp.py",
        corpus.parent / "provenance.json",
        prior / "freeze.json",
        prior / "packets.json",
    ]
    files = {**design["files"], **{str(p.relative_to(study.ROOT)): study.filehash(p) for p in extras}}
    with reader.DenseEncoder() as encoder:
        lib = LinkScope(corpus, encoder)
        try:
            for q in selected:
                for arm in args.arms:
                    view = lib.packet(q["question"], arm, 900)
                    assert view["text"] == q[arm]["text"] and view["sources"] == q[arm]["sources"], (q["id"], arm)
        finally:
            lib.close()
    study.write_once(
        out / "design.json",
        {
            **design,
            "stage": args.stage,
            "arms": args.arms,
            "schedule": study.balanced(selected, args.arms),
            "files": files,
            "reusedStage": None,
            "openingStage": args.openings,
            "maxOptionalCalls": 2,
            "instructions": interactive.INSTRUCTIONS,
            "extraRecords": None,
            "sample": "all",
            "sourceWindowCap": 900,
            "queryRouting": "global authored title links; explicit file scope restricts all arms",
            "localScopeSetup": "file-local indexes built on first use, cached and charged in retrievalMs",
            "initialPacketReproduction": "all arm/question exact text and source slices matched",
        },
    )
    study.write_once(out / "packets.json", selected)
    study.write_once(
        out / "freeze.json",
        dict(designSHA256=study.filehash(out / "design.json"), packetsSHA256=study.filehash(out / "packets.json")),
    )
    print("Frozen interactive title links", len(selected), args.arms, study.filehash(out / "freeze.json"), flush=True)


def main():
    if sys.argv[1:2] in (["broker"], ["proxy"]):
        with patch.object(interactive_tools, "broker", broker):
            interactive_tools.main()
    else:
        with patch.object(interactive, "TOOLS", Path(__file__).resolve()), patch.object(interactive, "freeze", freeze):
            interactive.main()


if __name__ == "__main__":
    main()
