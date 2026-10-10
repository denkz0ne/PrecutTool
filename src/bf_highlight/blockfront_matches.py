from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://blockfrontapi.vuis.dev/api/v1/player_matches"
MATCH_BOUNDARY_TOLERANCE_SECONDS = 5.0
TRUSTED_TIMESTAMP_SOURCES = {"metadata", "filename"}
MATCH_FIELDS = (
    "match_id", "game", "map", "environment", "ended_at", "duration_seconds",
    "winner_team", "player_team", "result", "placement", "kills", "deaths", "assists", "score",
)


def parse_utc(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Match ended_at must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Match ended_at must be an ISO timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("Match ended_at must include a timezone")
    return parsed.astimezone(timezone.utc)


def normalize_matches(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        payload = payload.get("matches")
    if not isinstance(payload, list):
        raise ValueError("BlockFront API response must be a list of matches")
    matches: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("match_id"):
            raise ValueError("BlockFront API returned a match without match_id")
        ended_at = parse_utc(item.get("ended_at"))
        try:
            duration = float(item.get("duration_seconds"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Match duration_seconds must be numeric") from exc
        if duration < 0 or duration > 24 * 60 * 60:
            raise ValueError("Match duration_seconds is outside the supported range")
        match = {key: item.get(key) for key in MATCH_FIELDS}
        match["match_id"] = str(item["match_id"])
        match["ended_at"] = ended_at.isoformat().replace("+00:00", "Z")
        match["duration_seconds"] = duration
        matches.append(match)
    return matches


def fetch_matches(player_uuid: str, timeout: float = 8.0) -> list[dict[str, Any]]:
    if not isinstance(player_uuid, str) or not player_uuid.strip():
        raise ValueError("Set the BlockFront player UUID in Settings first.")
    url = f"{API_URL}?{urlencode({'uuid': player_uuid.strip()})}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "PrecutTool/0.5"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"BlockFront API returned HTTP {exc.code}.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach the BlockFront API: {exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("BlockFront API returned invalid JSON.") from exc
    return normalize_matches(payload)


def match_interval(match: dict[str, Any]) -> tuple[datetime, datetime]:
    ended = parse_utc(match["ended_at"])
    return ended - timedelta(seconds=float(match["duration_seconds"])), ended


def find_match_candidates(
    matches: list[dict[str, Any]], recording_end_utc: str | None, video_duration: float,
    before_seconds: float = 120.0, after_seconds: float = 120.0, timestamp_source: str = "metadata",
) -> list[dict[str, Any]]:
    """Match an API interval against a video whose timestamp identifies its end."""
    if not recording_end_utc:
        return []
    if video_duration <= 0:
        return []
    end = parse_utc(recording_end_utc)
    start = end - timedelta(seconds=video_duration)
    padding_before = timedelta(seconds=max(0.0, float(before_seconds)) + MATCH_BOUNDARY_TOLERANCE_SECONDS)
    padding_after = timedelta(seconds=max(0.0, float(after_seconds)) + MATCH_BOUNDARY_TOLERANCE_SECONDS)
    candidates = []
    for match in matches:
        match_start, match_end = match_interval(match)
        if match_end >= start - padding_before and match_start <= end + padding_after:
            overlap = max(0.0, (min(match_end, end) - max(match_start, start)).total_seconds())
            candidates.append({**match, "start_utc": match_start.isoformat().replace("+00:00", "Z"), "overlap_seconds": overlap, "timestamp_source": timestamp_source, "confidence": "high" if timestamp_source in TRUSTED_TIMESTAMP_SOURCES else "low"})
    return sorted(candidates, key=lambda row: (row["overlap_seconds"], row["ended_at"]), reverse=True)


def unique_trusted_match_candidate(candidates: list[dict[str, Any]], timestamp_source: str) -> dict[str, Any] | None:
    """Return the sole candidate safe for automatic association, if any."""
    if timestamp_source not in TRUSTED_TIMESTAMP_SOURCES or len(candidates) != 1:
        return None
    return candidates[0]
