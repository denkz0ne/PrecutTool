import pytest
import io
import json
from unittest.mock import patch

from bf_highlight.blockfront_matches import _NoRedirectHandler, fetch_matches, find_match_candidates, normalize_matches, unique_trusted_match_candidate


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


def test_normalizes_blocklytics_camel_case_envelope_to_stored_match_shape():
    payload = {"data": [{
        "matchId": "36a057d4-f91e-4714-a8e6-2a32ea15912b", "mode": "dom", "map": "vicoli",
        "environment": "winter", "endedAt": "2026-10-08T18:46:20Z", "durationSeconds": 719,
        "winnerTeam": "axis", "team": "allies", "result": "loss", "placement": 6,
        "kills": 7, "deaths": 10, "assists": 2, "score": 14,
    }], "meta": {"pagination": {"limit": 100, "offset": 0, "total": 1, "nextOffset": None}}}

    match = normalize_matches(payload)[0]

    assert match == {
        "match_id": "36a057d4-f91e-4714-a8e6-2a32ea15912b", "game": "dom", "mode": "dom",
        "map": "vicoli", "environment": "winter", "ended_at": "2026-10-08T18:46:20Z",
        "duration_seconds": 719.0, "winner_team": "axis", "player_team": "allies",
        "result": "loss", "placement": 6, "kills": 7, "deaths": 10, "assists": 2, "score": 14,
    }


def test_nullable_api_timing_stays_unknown_and_is_not_candidate():
    match = normalize_matches({"data": [{
        "matchId": "m1", "mode": "dom", "map": "vicoli", "environment": None,
        "endedAt": None, "durationSeconds": None, "winnerTeam": None, "team": None,
        "result": "draw", "placement": 0, "kills": 0, "deaths": 0, "assists": 0, "score": 0,
    }], "meta": {"pagination": {"limit": 100, "offset": 0, "total": 1, "nextOffset": None}}})

    assert match[0]["ended_at"] is None
    assert match[0]["duration_seconds"] is None
    assert find_match_candidates(match, "2026-10-10T12:10:00Z", 90) == []


def test_fetch_matches_follows_blocklytics_pagination():
    def response(data, offset, next_offset):
        return io.BytesIO(json.dumps({"data": data, "meta": {"pagination": {
            "limit": 100, "offset": offset, "total": 2, "nextOffset": next_offset,
        }}}).encode())

    pages = [response([{
        "matchId": "m1", "mode": "dom", "map": "vicoli", "environment": None,
        "endedAt": "2026-10-08T18:46:20Z", "durationSeconds": 719, "winnerTeam": "axis",
        "team": "allies", "result": "loss", "placement": 6, "kills": 7, "deaths": 10,
        "assists": 2, "score": 14,
    }], 0, 100), response([{
        "matchId": "m2", "mode": "frontlines", "map": "carentan", "environment": None,
        "endedAt": "2026-10-08T18:30:00Z", "durationSeconds": 500, "winnerTeam": "allies",
        "team": "allies", "result": "win", "placement": 1, "kills": 10, "deaths": 3,
        "assists": 0, "score": 23,
    }], 100, None)]
    requested = []

    def open_page(request, timeout):
        requested.append(request.full_url)
        return pages.pop(0)

    with patch("bf_highlight.blockfront_matches._open_request", side_effect=open_page), patch("bf_highlight.blockfront_matches.time.sleep"):
        matches = fetch_matches("069a79f4-44e9-4726-a5be-fca90e38aaf5", api_key="test-key")

    assert [match["match_id"] for match in matches] == ["m1", "m2"]
    assert "https://api.blocklytics.naknu.li/v1/players/069a79f4-44e9-4726-a5be-fca90e38aaf5/matches?limit=100&offset=0" == requested[0]
    assert requested[1].endswith("?limit=100&offset=100")


def test_fetch_matches_uses_configured_base_url_and_bearer_api_key():
    payload = {"data": [], "meta": {"pagination": {"limit": 100, "offset": 0, "total": 0, "nextOffset": None}}}
    request_seen = []

    def open_page(request, timeout):
        request_seen.append(request)
        return io.BytesIO(json.dumps(payload).encode())

    with patch("bf_highlight.blockfront_matches._open_request", side_effect=open_page):
        assert fetch_matches(
            "player-uuid", api_base_url="https://stats.example.test/v1", api_key="private-key"
        ) == []

    assert request_seen[0].full_url == "https://stats.example.test/v1/players/player-uuid/matches?limit=100&offset=0"
    assert request_seen[0].get_header("Authorization") == "Bearer private-key"


def test_fetch_matches_requires_api_key():
    with pytest.raises(ValueError, match="API key"):
        fetch_matches("player-uuid")


def test_api_client_refuses_redirects_for_credentialed_requests():
    from urllib.request import Request

    handler = _NoRedirectHandler()
    request = Request("https://stats.example.test/v1/matches", headers={"Authorization": "Bearer private-key"})

    assert handler.redirect_request(request, None, 302, "Found", {}, "https://other.example.test/redirect") is None


def test_vuis_reads_exact_utc_detail_and_stops_when_disabled(monkeypatch):
    from bf_highlight import blockfront_matches as source

    match_id = "12345678-1234-1234-1234-123456789abc"
    url = "https://vuis.dev/bfstats/players/Fixture/matches"
    detail = f"https://vuis.dev/bfstats/match/{match_id}"
    table = f'<table><tr><td><a href="/bfstats/match/{match_id}">Full</a></td>'
    table += "".join(f"<td>{cell}</td>" for cell in ("DOM", "Map &amp; Co", "WIN", "Axis", "2h ago", "#1", 4, 2, 1, 10))
    pages = {url: table + "</tr></table>", detail: "<div>Date: 9 Nov 2026 20:19:52 UTC</div>"}
    calls = []

    def read(address, timeout):
        calls.append(address)
        return pages[address]

    monkeypatch.setattr(source, "_vuis_html", read)
    matches = source.fetch_vuis_matches(url, {}, lambda: True)
    assert calls == [url, detail]
    assert matches[0]["map"] == "Map & Co"
    assert matches[0]["ended_at"] == "2026-11-09T20:19:52+00:00"
    assert matches[0]["duration_seconds"] is None
    calls.clear()
    assert source.fetch_vuis_matches(url, {}, lambda: len(calls) < 1) == []
    assert calls == [url]
