"""Replay the sealed standalone comparison, including questions without published source coordinates."""

import argparse
from unittest.mock import patch

from . import raw_unscoped_extensions


def run(panel):
    analysis = raw_unscoped_extensions.analysis
    original = analysis.packet_result

    def with_missing_coordinates(question, packet, lines):
        exposure = original(question, packet, lines)
        if "wholeWitnessesExposed" in exposure:
            return exposure
        assert any(
            not any([fact["evidence"], *fact.get("alternatives", [])]) for fact in question["facts"]
        ), "Only absent source keys can produce an unknown exposure"
        return {**exposure, "wholeWitnessesExposed": None}

    with patch.object(analysis, "packet_result", with_missing_coordinates):
        raw_unscoped_extensions.results(panel)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("u1", "u2"))
    run(parser.parse_args().panel)
