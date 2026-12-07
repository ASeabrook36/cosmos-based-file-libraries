from demo.library_transfer.geometry.core import Geometry, Span


def test_actual_threshold_edges_and_long_required_span():
    g = Geometry({"s": " word" * 500})

    def run(a, b):
        return g.analyze([[[Span("d", "s", 5 * a, 5 * b)]]])

    assert run(0, 190)["geometry"] == "fits_190"
    assert run(0, 191)["geometry"] == "fits_425_only"
    assert run(0, 425)["geometry"] == "fits_425_only"
    assert run(0, 426)["geometry"] == "over_425_dense_witness"


def test_complete_alternatives_across_facts_and_known_document_segments():
    g = Geometry({"s": " word" * 540, "t": " test" * 200})
    a = Span("d", "s", 0, 5)
    b = Span("d", "s", 2500, 2510)
    c = Span("other", "t", 0, 5)
    assert g.analyze([[[a]], [[b]]])["geometry"] == "separated_within_document"
    assert g.analyze([[[a]], [[c]]])["geometry"] == "multiple_documents"
    assert g.analyze([[[a], [c]], [[c]]])["geometry"] == "fits_190"
    assert g.analyze([[[a]], [[Span("d", "t", 0, 5)]]])["geometry"] == "within_document_distance_unresolved"
    assert g.analyze([[[a]], []])["geometry"] == "unknown"
    assert g.analyze([[[]], [[a]]])["geometry"] == "fits_190"
