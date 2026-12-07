import pytest

from .deployment_policy import CAP, decide


@pytest.mark.parametrize(
    ("first", "next_actions", "size", "opening", "menu"),
    [
        (["nearby"], ["nearby"], 200, "near425", "readingTools"),
        (["nearby"], ["calculate"], 200, "near425", "sourceTools"),
        (["nearby", "calculate"], ["nearby"], CAP, "whole425", "sourceTools"),
        (["nearby", "calculate"], ["nearby"], CAP + 1, "sourceTools", "sourceTools"),
        (["calculate", "list_editions"], ["nearby"], CAP, "sourceTools", "sourceTools"),
    ],
)
def test_initial_hit_determines_the_reading_method(first, next_actions, size, opening, menu):
    offers = [{"specialized": {"actions": a}} for a in (first, next_actions)]
    result = decide(offers, {"id": "r", "revision": "v1"}, size)
    assert (result["firstHit"], result["hideUnusedSchema"]) == (opening, menu)
