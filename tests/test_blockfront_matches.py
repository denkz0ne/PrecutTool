import pytest

from bf_highlight.blockfront_matches import find_match_candidates, normalize_matches, unique_trusted_match_candidate


def make_match(match_id="m1", ended_at="2026-10-10T12:10:00Z", duration=600):
    return {"match_id": match_id, "game": "Frontlines", "map": "Ardennes", "ended_at": ended_at,
            "duration_seconds": duration, "result": "win", "kills": 3}


def test_normalizes_match_history_and_preserves_utc():
    match = normalize_matches([make_match(ended_at="2026-10-10T14:10:00+02:00")])[0]
    assert match["ended_at"] == "2026-10-10T12:10:00Z"
    assert match["map"] == "Ardennes"


def test_match_candidate_requires_trusted_creation_timestamp_and_overlaps_padded_video():
    matches = normalize_matches([make_match()])
    candidates = find_match_candidates(matches, "2026-10-10T12:00:00Z", 90, 0, 0, "metadata")
    assert len(candidates) == 1
    assert candidates[0]["overlap_seconds"] == 90
    uncertain = find_match_candidates(matches, "2026-10-10T12:00:00Z", 90, 0, 0, "filesystem")
    assert uncertain[0]["confidence"] == "low"


def test_only_one_candidate_with_embedded_metadata_can_be_auto_confirmed():
    matches = normalize_matches([make_match()])
    candidates = find_match_candidates(matches, "2026-10-10T12:00:00Z", 90, 0, 0, "metadata")
    assert unique_trusted_match_candidate(candidates, "metadata")["match_id"] == "m1"
    uncertain = find_match_candidates(matches, "2026-10-10T12:00:00Z", 90, 0, 0, "filesystem")
    assert unique_trusted_match_candidate(uncertain, "filesystem") is None
    ambiguous = find_match_candidates(matches + [normalize_matches([make_match("m2")])[0]], "2026-10-10T12:00:00Z", 90, 0, 0, "metadata")
    assert unique_trusted_match_candidate(ambiguous, "metadata") is None


def test_empty_match_response_is_valid_and_malformed_does_not_look_empty():
    assert normalize_matches([]) == []
    assert normalize_matches({"matches": []}) == []
    with pytest.raises(ValueError, match="list"):
        normalize_matches({"unexpected": []})
    with pytest.raises(ValueError, match="match_id"):
        normalize_matches([{"map": "Ardennes"}])
