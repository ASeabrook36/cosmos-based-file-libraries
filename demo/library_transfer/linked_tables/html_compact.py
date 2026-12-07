"""Model-facing MCP messages with short, session-local references to original proof receipts."""

import secrets

from fli_demo.section_mcp import Server

from .html_search import compact

GUIDE = (
    "Search the authorized files. Search citations use reading-view lines. Use open_result with a displayed "
    "reference for original HTML bytes, Word locations, worksheet cells, text lines or further choices."
)


class CompactMixed(Server):
    def __init__(self, reader):
        self.reader = reader
        self.ready = self.initialized = False
        self.prefix = secrets.token_urlsafe(6)
        self.refs = {}
        self.keys = {}
        self.tools = {
            "search_library": reader.tools["search_library"],
            "open_result": (
                "Open a reference from this search session. For a worksheet, also provide its "
                "physical cell such as C7. A more reference lists further choices.",
                {
                    "ref": {"type": "string"},
                    "cell": {"type": "string"},
                    "max_tokens": {"type": "integer", "minimum": 48, "maximum": 6000},
                },
                ["ref"],
            ),
        }

    def bind(self, method, args):
        key = (method, compact(args))
        if key not in self.keys:
            ref = f"{self.prefix}.{len(self.keys):x}"
            self.keys[key] = ref
            self.refs[ref] = (method, args)
        return self.keys[key]

    def register(self, method, args, kind, doc, location=""):
        return dict(ref=self.bind(method, args), kind=kind, document=doc, location=location)

    def menu(self, options):
        dedup = list({o["ref"]: o for o in options}.values())
        if len(dedup) <= 8:
            return dedup
        # First show the best-ranked option of each kind, then other ranked source hits; preserve all remaining choices.
        firsts = {}
        for o in dedup:
            firsts.setdefault(o["kind"], o)
        ordered = list({o["ref"]: o for o in [*firsts.values(), *dedup]}.values())
        return self.page(ordered)

    def page(self, choices):
        batch = choices[:8]
        if len(choices) > 8:
            batch = [*batch, self.register("more", {"choices": choices[8:]}, "more", "", str(len(choices) - 8))]
        return batch

    def search(self, args):
        full = self.reader.call("search_library", args)
        options = []
        rel = full["relation"]
        if rel:
            src = self.reader.adapter.units[rel["source_id"]]
            options.append(
                self.register(
                    "follow_link",
                    dict(edge_id=rel["edge_id"], target_id=rel["target_id"]),
                    "linked pair",
                    src.document,
                    rel["href"],
                )
            )
        for h in full["hits"]:
            doc = h["document"]
            name = h["original"]["file"]
            rev = full["revisions"][doc]
            if w := h.get("worksheetCell"):
                rows = w["rows"]
                loc = f"{w['sheet']}, rows {rows[0]}–{rows[-1]}"
                options.append(
                    self.register("open_worksheet_cell", dict(document=doc, revision=rev), "worksheet", name, loc)
                )
            for o in h["offers"]:
                params = dict(document=doc, revision=rev, handle=o["handle"], anchor_line=o["anchorLine"])
                options.append(self.register("open_evidence", params, o["kind"], name, f"L{o['anchorLine']}"))
            for i in h.get("htmlUnits", []):
                u = self.reader.adapter.units[i]
                options.append(
                    self.register("open_source", dict(unit_id=i), "HTML " + u.kind, name, f"L{u.start_line}")
                )
        refs = self.menu(options)
        sources = {h["document"]: h["original"] for h in full["hits"]}
        meta = dict(
            route=full["route"],
            evidenceTokens=full["evidenceTokens"],
            originals=sources,
            openings=refs,
            timingMs=full["timingMs"],
        )
        return self.message(full["evidence"], refs, meta)

    @staticmethod
    def message(body, options, metadata):
        lines = [f"{o['ref']} {o['kind']} {o['document']} {o['location']}".rstrip() for o in options]
        text = body + ("\n\nOpen\n" + "\n".join(lines) if lines else "")
        return dict(display=text, metadata=metadata)

    @staticmethod
    def receipt(s):
        return dict(document=s["document"], revision=s["revision"], bytes=s["bytes"], lines=s["lines"])

    @staticmethod
    def native_card(source):
        a, b = source["lines"]
        lo, hi = source["bytes"]
        return f"[{source['document']}:L{a}-L{b}, bytes {lo}–{hi}] {source['text']}"

    @staticmethod
    def native_locations(data):
        labels = []
        for loc in data["nativeLocations"]:
            if "table" in loc and "row" in loc:
                label = f"table {loc['table']}, row {loc['row']} ({loc.get('role', 'data')})"
            elif "paragraph" in loc:
                label = "paragraph " + str(loc["paragraph"])
            elif "lines" in loc:
                label = "lines " + "–".join(map(str, loc["lines"]))
            elif "rows" in loc:
                label = f"{loc.get('sheet', 'worksheet')} rows " + "–".join(map(str, loc["rows"]))
            else:
                native = loc.get("location", {})
                label = "bytes " + "–".join(map(str, native["bytes"])) if "bytes" in native else compact(native)
            if label not in labels:
                labels.append(label)
        return data["original"]["file"] + " · " + ", ".join(labels)

    def open(self, args):
        if (
            not isinstance(args, dict)
            or args.keys() - {"ref", "cell", "max_tokens"}
            or not isinstance(args.get("ref"), str)
        ):
            raise ValueError("Expected an opening reference from this session")
        target = self.refs.get(args["ref"])
        if not target:
            raise ValueError("Unknown or expired session opening reference")
        method, params = target
        params = dict(params)
        if "cell" in args:
            if method != "open_worksheet_cell" or not isinstance(args["cell"], str):
                raise ValueError("A cell is valid only for a worksheet")
            params["cell"] = args["cell"]
        if method == "open_worksheet_cell" and "cell" not in params:
            raise ValueError("Supply the physical worksheet cell")
        if "max_tokens" in args:
            if method != "open_evidence":
                raise ValueError("A token allowance applies to nearby, table or section reads")
            params["max_tokens"] = args["max_tokens"]
        if method == "more":
            options = self.page(params["choices"])
            return self.message("Further source choices.", options, dict(openings=options))
        data = self.reader.call(method, params)
        options = []
        if method == "open_evidence":
            meta = {k: v for k, v in data.items() if k != "evidence"}
            return self.message(data["evidence"] + "\nOriginal: " + self.native_locations(data), [], meta)
        if method == "open_worksheet_cell":
            display = f"[{data['original']} · {data['sheet']} · {args['cell']}]\n"
            display += compact({k: data[k] for k in ("context", "headers", "rowLabel", "value")})
            return self.message(display, [], data)
        if method == "open_source":
            doc = data["document"]
            for link in data["outgoing"]:
                opts = dict(edge_id=link["id"])
                options.append(self.register("follow_link", opts, "href " + link["status"], doc, link["href"]))
            for i in data["headers"]:
                options.append(self.register("open_source", dict(unit_id=i), "HTML header", doc))
            if data["caption_id"]:
                options.append(self.register("open_source", dict(unit_id=data["caption_id"]), "HTML caption", doc))
            for field, param in (("next_raw_offset", "raw_offset"), ("next_links_offset", "links_offset")):
                if data[field] is not None:
                    options.append(self.register(method, {**params, param: data[field]}, "continue " + param, doc))
            opts = self.menu(options)
            meta = {
                **self.receipt(data),
                "raw_html": data["raw_html"],
                "raw_bytes": data["raw_bytes"],
                "openings": opts,
            }
            return self.message(self.native_card(data), opts, meta)
        if "target" in data:
            selected = []
            for s in [data.get("caption"), *data["headers"], data["source"], data["target"]]:
                if s and s["id"] not in [u["id"] for u in selected]:
                    selected.append(s)
            for s in selected:
                options.append(
                    self.register(
                        "open_source", dict(unit_id=s["id"]), "HTML " + s["kind"], s["document"], f"L{s['lines'][0]}"
                    )
                )
            body = "\n".join(self.native_card(s) for s in selected)
            opts = self.menu(options)
            meta = dict(
                href=data["link"]["href"],
                anchor=data["anchor"],
                source=self.receipt(data["source"]),
                target=self.receipt(data["target"]),
                destination=data["destination"],
                openings=opts,
            )
            return self.message(body, opts, meta)
        for s in data["targets"]:
            options.append(
                self.register(
                    "follow_link",
                    dict(edge_id=params["edge_id"], target_id=s["id"]),
                    "linked pair",
                    data["link"]["target_document"],
                    s["preview"],
                )
            )
        if data["next_offset"] is not None:
            options.append(
                self.register(
                    "follow_link",
                    dict(edge_id=params["edge_id"], offset=data["next_offset"]),
                    "continue targets",
                    data["link"]["target_document"],
                )
            )
        opts = self.menu(options)
        return self.message(
            data["link"]["status"] + " " + data["link"]["reason"], opts, dict(link=data["link"], openings=opts)
        )

    def call(self, name, args):
        return self.search(args) if name == "search_library" else self.open(args)

    def handle(self, message):
        result = super().handle(message)
        if not result or "result" not in result:
            return result
        if message.get("method") == "initialize":
            result["result"]["instructions"] = GUIDE
        elif message.get("method") == "tools/call" and not result["result"].get("isError"):
            data = result["result"]["structuredContent"]
            result["result"] = {
                "content": [{"type": "text", "text": data["display"]}],
                "structuredContent": data["metadata"],
                "isError": False,
            }
        return result
