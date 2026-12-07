"""Tests for analysis/cued_test.py: matching detected passages to spoken cues."""
from cued_test import cues_path, match_cues


def test_each_cue_takes_the_first_passage_in_its_window():
    lat, extra = match_cues([10.0, 20.0, 30.0], [12.8, 23.1, 45.0])
    assert [round(x, 1) if x is not None else None for x in lat] == [2.8, 3.1, None]
    assert extra == [2]


def test_a_passage_is_matched_to_one_cue_only():
    lat, extra = match_cues([10.0, 11.0], [12.0])
    assert lat[0] is not None and lat[1] is None and extra == []


def test_cues_file_sits_next_to_the_log():
    assert cues_path("data/live_test3.log") == "data/live_test3_cues.csv"
