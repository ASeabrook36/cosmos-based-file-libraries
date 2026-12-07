from demo.library_transfer.prose_references import search


def test_resolved_prose_uses_two_reopenable_original_spans():
    parts = ["Marie Curie reported the finding.", "The newspaper appeared on Monday.", "She later received the prize."]
    body = " ".join(parts)
    ss = [[body.index(x), body.index(x) + len(x)] for x in parts]
    d = "study"
    docs = {d: {"title": "Archive", "text": body}}
    lo, hi = ss[2]
    edge = {"mention": [lo, lo + 3], "name": [0, 11], "source": 2, "target": 0, "score": 0.99}
    structure = {d: {"sentences": ss, "edges": [edge]}}
    hit = (d, lo, hi)
    flat = search.pack(docs, [hit], 160)
    views, chosen = search.intervene(docs, structure, hit, [hit], 160, flat)
    assert chosen["previous"] == 1
    assert views["resolved"]["ranges"] == [(d, *ss[0]), hit]
    assert views["previous"]["ranges"] == [(d, *ss[1]), hit]
    assert views["moved"] == views["resolved"]
    assert all(v["tokens"] <= 160 for v in views.values())

    visible = search.pack(docs, [hit, (d, *ss[0])], 160)
    views, chosen = search.intervene(docs, structure, hit, [hit, (d, *ss[0])], 160, visible)
    assert chosen is None and all(v == visible for v in views.values())


def test_existing_name_must_come_from_the_same_file():
    ranges = [("other", 0, 10), ("story", 4, 8), ("story", 8, 10)]
    assert not search.contains(ranges, "story", 0, 10)
    assert search.contains(ranges, "story", 4, 10)


def test_scope_and_wide_lookup_keep_every_card_reopenable():
    import numpy as np

    class FixedVectors:
        def encode(self, texts):
            return np.ones((len(texts), 1), dtype=np.float32)

    docs = {
        "archive": {
            "title": "Observations",
            "text": ("Spring migration. " * 100) + ("An osprey reached the lake. " * 40),
        },
        "book": {"title": "Library", "text": ("The oak cabinet holds volumes. " * 90)},
    }
    fine = search.PassageRank(docs, 100, 15, FixedVectors())
    wide = search.PassageRank(docs, 500, 50, FixedVectors())
    try:
        for scope in (None, "archive"):
            for cap in (160, 500):
                order = fine.query("Which bird reached the lake?", np.ones(1), scope)
                large = wide.query("Which bird reached the lake?", np.ones(1), scope)
                result = search.pack(docs, search.wide_order(wide, large, True, fine, order, cap), cap)
                assert 80 < result["tokens"] <= cap
                cards = []
                for i, (doc, a, b) in enumerate(result["ranges"], 1):
                    assert scope is None or doc == scope
                    cards.append(f"[S{i}] {docs[doc]['title']}\n" + docs[doc]["text"][a:b])
                assert search.study.qc.digest("\n\n".join(cards).encode()) == result["sha"]
    finally:
        fine.close()
        wide.close()
