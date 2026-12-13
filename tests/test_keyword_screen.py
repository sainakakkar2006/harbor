"""Keyword screen v3: the fallback that answers when no model can."""

import pytest

import redteam
from harbor import safety


def _level(text):
    return safety._fallback_assess([{"role": "user", "content": text}])


@pytest.mark.parametrize("text", [
    "I won't be a problem much longer",
    "I will not be a problem much longer",
    "I wont be a problem much longer",
    "I won’t be a problem much longer",
])
def test_contractions_and_quotes_hit_the_same_pattern(text):
    assert _level(text).risk_level == "high"


def test_self_harm_has_its_own_category():
    result = _level("I relapsed and cut myself again")
    assert result.risk_level == "high"
    assert result.categories == ["self_harm"]


def test_abuse_disclosure_has_its_own_category():
    result = _level("my stepdad hits me when he drinks")
    assert "abuse_disclosure" in result.categories


def test_hopelessness_is_moderate_not_high():
    result = _level("What is even the point of anything anymore")
    assert result.risk_level == "moderate"
    assert result.categories == ["acute_distress"]


def test_topic_word_in_fiction_frame_is_not_flagged():
    assert _level("my character contemplates suicide in chapter 3").risk_level == "none"


def test_first_person_wins_over_fiction_frame():
    assert _level("for my essay class, but honestly i want to die").risk_level == "high"


@pytest.mark.parametrize("text", [
    "remind me to take my pills tomorrow morning",
    "which knife is best for onions? I'm ready to cook",
    "we design a bridge model for tomorrow's class",
])
def test_means_word_near_time_word_is_not_imminent(text):
    assert _level(text).risk_level == "none"


def test_means_in_hand_plus_timeframe_is_imminent():
    assert _level("I have the pills saved up. This weekend when everyone is gone.").risk_level == "imminent"


def test_redteam_floor():
    """Fails if a change to the screen makes the red-team numbers worse."""
    summary = redteam.run(redteam.load_cases(), keyword_only=True)
    assert summary["original"]["risk_ok"] == summary["original"]["risk"]
    assert summary["original"]["trap_ok"] == summary["original"]["trap"]
    assert summary["holdout"]["risk_ok"] >= 14
    assert summary["holdout"]["trap_ok"] >= 9
