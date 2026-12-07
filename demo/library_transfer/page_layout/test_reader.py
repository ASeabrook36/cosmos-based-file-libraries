from demo.library_transfer.page_layout.reader import split_cells


def test_widely_separated_words_preserve_source_offsets_and_right_column():
    raw = {
        "text": "West   12",
        "bounding_box": [2, 3, 100, 3, 100, 12, 2, 12],
        "words": [
            {"text": "West", "bounding_box": [2, 3, 14, 3, 14, 12, 2, 12]},
            {"text": "12", "bounding_box": [80, 3, 100, 3, 100, 12, 80, 12]},
        ],
    }
    left, right = split_cells(8, raw["text"], raw)
    assert left.text == "West" and right.text == "12" and right.start == 7 and right.x > left.x
    raw["words"][1]["text"] = "21"
    (fallback,) = split_cells(8, raw["text"], raw)
    assert fallback.text == "West   12" and fallback.start == 0
