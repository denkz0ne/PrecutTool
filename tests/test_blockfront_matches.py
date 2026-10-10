import pytest

from bf_highlight.blockfront_matches import find_match_candidates, normalize_matches, unique_trusted_match_candidate


def make_match(match_id="m1", ended_at="2026-10-10T12:10:00Z", duration=600, map_name="Ardennes"):
    return {"match_id": match_id, "game": "Frontlines", "map": map_name, "ended_at": ended_at,
            "duration_seconds": duration, "result": "win", "kills": 3}


def test_normalizes_match_history_and_preserves_utc():
    match = normalize_matches([make_match(ended_at="2026-10-10T14:10:00+02:00")])[0]
    assert match["ended_at"] == "2026-10-10T12:10:00Z"
    assert match["map"] == "Ardennes"


def test_match_candidate_uses_recording_end_timestamp_and_overlaps_video():
    matches = normalize_matches([make_match()])
    candidates = find_match_candidates(matches, "2026-10-10T12:10:00Z", 90, 0, 0, "metadata")
    assert len(candidates) == 1
    assert candidates[0]["overlap_seconds"] == 90
    uncertain = find_match_candidates(matches, "2026-10-10T12:10:00Z", 90, 0, 0, "filesystem")
    assert uncertain[0]["confidence"] == "low"


def test_only_one_candidate_with_embedded_metadata_can_be_auto_confirmed():
    matches = normalize_matches([make_match(ended_at="2026-10-10T12:10:00Z")])
    candidates = find_match_candidates(matches, "2026-10-10T12:10:00Z", 90, 0, 0, "metadata")
    assert unique_trusted_match_candidate(candidates, "metadata")["match_id"] == "m1"
    uncertain = find_match_candidates(matches, "2026-10-10T12:10:00Z", 90, 0, 0, "filesystem")
    assert unique_trusted_match_candidate(uncertain, "filesystem") is None
    ambiguous = find_match_candidates(matches + [normalize_matches([make_match("m2")])[0]], "2026-10-10T12:00:00Z", 90, 0, 0, "metadata")
    assert unique_trusted_match_candidate(ambiguous, "metadata") is None


def test_unique_nvidia_filename_timestamp_match_can_be_auto_confirmed():
    matches = normalize_matches([make_match(ended_at="2026-10-08T18:30:49Z", duration=700)])
    candidates = find_match_candidates(matches, "2026-10-08T18:30:49.460000Z", 95, 0, 0, "filename")

    assert candidates[0]["confidence"] == "high"
    assert unique_trusted_match_candidate(candidates, "filename")["match_id"] == "m1"


def test_nvidia_recording_end_three_seconds_after_match_end_is_matched():
    match = normalize_matches([make_match(
        match_id="36a057d4-f91e-4714-a8e6-2a32ea15912b",
        ended_at="2026-10-08T18:46:20Z",
        duration=719,
        map_name="Ursprung",
    )])
    candidates = find_match_candidates(match, "2026-10-08T18:46:23Z", 95.173278, 0, 0, "metadata")
    assert len(candidates) == 1
    assert candidates[0]["map"] == "Ursprung"
    assert candidates[0]["overlap_seconds"] == pytest.approx(92.173278)


def test_match_start_within_five_seconds_after_recording_end_is_a_candidate():
    match = normalize_matches([make_match(ended_at="2026-10-10T12:11:00Z", duration=57)])
    candidates = find_match_candidates(match, "2026-10-10T12:10:00Z", 5, 0, 0, "metadata")
    assert len(candidates) == 1
    assert candidates[0]["overlap_seconds"] == 0


def test_empty_match_response_is_valid_and_malformed_does_not_look_empty():
    assert normalize_matches([]) == []
    assert normalize_matches({"matches": []}) == []
    with pytest.raises(ValueError, match="list"):
        normalize_matches({"unexpected": []})
    with pytest.raises(ValueError, match="match_id"):
        normalize_matches([{"map": "Ardennes"}])
