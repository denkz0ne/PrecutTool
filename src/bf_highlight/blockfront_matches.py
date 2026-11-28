from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


DEFAULT_API_BASE_URL = "https://api.blocklytics.naknu.li/v1/"
MATCHES_PAGE_SIZE = 100
MAX_MATCHES_OFFSET = 10_000
PAGE_REQUEST_INTERVAL_SECONDS = 1.0
MATCH_BOUNDARY_TOLERANCE_SECONDS = 5.0
TRUSTED_TIMESTAMP_SOURCES = {"metadata", "filename"}
MATCH_FIELDS = (
    "match_id", "game", "map", "environment", "ended_at", "duration_seconds",
    "winner_team", "player_team", "result", "placement", "kills", "deaths", "assists", "score",
)


def normalize_api_base_url(value: str) -> str:
    """Validate the configured API root and normalize its trailing slash."""
    if not isinstance(value, str):
        raise ValueError("Enter a valid Blocklytics API base URL")
    candidate = value.strip()
    parsed = urlsplit(candidate)
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid Blocklytics API base URL") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or any(character.isspace() for character in candidate)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Enter a valid Blocklytics API base URL")
    return f"{candidate.rstrip('/')}/"


class _NoRedirectHandler(HTTPRedirectHandler):
    """Do not forward a configured API credential to a redirect destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_request(request: Request, timeout: float):
    return build_opener(_NoRedirectHandler()).open(request, timeout=timeout)


def _api_match(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict) or not item.get("matchId"):
        raise ValueError("BlockFront API returned a match without matchId")
    ended_at = item.get("endedAt")
    normalized_end = parse_utc(ended_at).isoformat().replace("+00:00", "Z") if ended_at is not None else None
    raw_duration = item.get("durationSeconds")
    if raw_duration is None:
        duration = None
    else:
        try:
            duration = float(raw_duration)
        except (TypeError, ValueError) as exc:
            raise ValueError("Match durationSeconds must be numeric or null") from exc
        if duration < 0 or duration > 24 * 60 * 60:
            raise ValueError("Match durationSeconds is outside the supported range")
    mode = item.get("mode")
    if not isinstance(mode, str) or not mode.strip():
        raise ValueError("BlockFront API returned a match without mode")
    if not isinstance(item.get("map"), str) or not item["map"].strip():
        raise ValueError("BlockFront API returned a match without map")
    match = {
        "match_id": str(item["matchId"]),
        "game": mode,
        "mode": mode,
        "map": item["map"],
        "environment": item.get("environment"),
        "ended_at": normalized_end,
        "duration_seconds": duration,
        "winner_team": item.get("winnerTeam"),
        "player_team": item.get("team"),
    }
    for key in ("result", "placement", "kills", "deaths", "assists", "score"):
        match[key] = item.get(key)
    return match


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
        if isinstance(payload.get("data"), list):
            return [_api_match(item) for item in payload["data"]]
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


def fetch_matches(
    player_uuid: str,
    timeout: float = 8.0,
    *,
    api_base_url: str = DEFAULT_API_BASE_URL,
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(player_uuid, str) or not player_uuid.strip():
        raise ValueError("Set the BlockFront player UUID in Settings first.")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Set the Blocklytics API key in Settings first.")
    base_url = normalize_api_base_url(api_base_url)
    offset = 0
    matches: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    while True:
        if offset:
            time.sleep(PAGE_REQUEST_INTERVAL_SECONDS)
        url = f"{base_url}players/{quote(player_uuid.strip(), safe='')}/matches"
        url = f"{url}?{urlencode({'limit': MATCHES_PAGE_SIZE, 'offset': offset})}"
        request = Request(url, headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key.strip()}",
            "User-Agent": "PrecutTool/0.12",
        })
        try:
            with _open_request(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = ""
            try:
                error = json.loads(exc.read().decode("utf-8")).get("error", {})
                if isinstance(error, dict):
                    detail = str(error.get("message") or error.get("code") or "")
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
                pass
            suffix = f" {detail}" if detail else ""
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After", "")
                suffix += f" Retry after {retry_after} seconds." if retry_after else " Wait before syncing again."
            raise RuntimeError(f"BlockFront API returned HTTP {exc.code}.{suffix}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Could not reach the BlockFront API: {exc}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("BlockFront API returned invalid JSON.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("BlockFront API response must contain a data array")
        pagination = payload.get("meta", {}).get("pagination") if isinstance(payload.get("meta"), dict) else None
        if not isinstance(pagination, dict) or pagination.get("offset") != offset:
            raise ValueError("BlockFront API response is missing matching pagination metadata")
        page_matches = normalize_matches(payload)
        for match in page_matches:
            if match["match_id"] not in seen_ids:
                seen_ids.add(match["match_id"])
                matches.append(match)
        next_offset = pagination.get("nextOffset")
        if next_offset is None:
            return matches
        if isinstance(next_offset, bool) or not isinstance(next_offset, int) or not offset < next_offset <= MAX_MATCHES_OFFSET:
            raise ValueError("BlockFront API returned an invalid nextOffset")
        offset = next_offset


DEFAULT_MATCH_SOURCE_URL = "https://vuis.dev/bfstats/players/denkz0ne/matches"
_VUIS_PLAYER_PATH = re.compile(r"/bfstats/players/[A-Za-z0-9_]{1,32}/matches/?")
_VUIS_MATCH_PATH = re.compile(r"/bfstats/match/([a-fA-F0-9-]{36})")
_VUIS_DATE = re.compile(r"Date:\s*(\d{1,2}) ([A-Za-z]{3}) (\d{4}) (\d{2}:\d{2}:\d{2}) UTC")


def normalize_match_source_url(value: str) -> str:
    if isinstance(value, str):
        url = urlsplit(value.strip())
        if url.scheme == "https" and url.netloc == "vuis.dev" and _VUIS_PLAYER_PATH.fullmatch(url.path) and not (url.query or url.fragment):
            return f"https://vuis.dev{url.path.rstrip('/')}"
    raise ValueError("Enter a vuis.dev BlockFront player matches URL.")


class _VuisMatchRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cells = None
        self.text = None
        self.match_id = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.cells, self.match_id = [], None
        elif tag == "td" and self.cells is not None:
            self.text = []
        elif tag == "a" and self.text is not None and not self.cells:
            match = _VUIS_MATCH_PATH.fullmatch(dict(attrs).get("href") or "")
            if match:
                self.match_id = match[1]

    def handle_data(self, data):
        if self.text is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "td" and self.text is not None:
            self.cells.append("".join(self.text).strip())
            self.text = None
        elif tag == "tr" and self.cells is not None:
            if self.match_id and len(self.cells) == 11:
                self.rows.append((self.match_id, self.cells))
            self.cells, self.text = None, None


def _vuis_html(url: str, timeout: float) -> str:
    request = Request(url, headers={"Accept": "text/html", "User-Agent": "PrecutTool/0.12"})
    with _open_request(request, timeout=timeout) as response:
        html = response.read(1024 * 1024 + 1)
    if len(html) > 1024 * 1024:
        raise ValueError("BlockFront Stats page exceeded the response limit.")
    return html.decode("utf-8")


def fetch_vuis_matches(source_url, cached, is_enabled, timeout: float = 8.0):
    source_url = normalize_match_source_url(source_url)
    if not is_enabled():
        return []
    page = _VuisMatchRows()
    page.feed(_vuis_html(source_url, timeout))
    if not page.rows:
        raise ValueError("BlockFront Stats did not return a match table with results.")
    matches = []
    for match_id, cells in dict(page.rows[:20]).items():
        if not is_enabled():
            return []
        known = cached.get(match_id, {})
        ended_at = known.get("ended_at")
        if not ended_at:
            date = _VUIS_DATE.search(_vuis_html(f"https://vuis.dev/bfstats/match/{match_id}", timeout))
            if date:
                day, month, year, clock = date.groups()
                months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
                ended_at = datetime.fromisoformat(f"{year}-{months.index(month)+1:02d}-{int(day):02d}T{clock}+00:00").isoformat()
        matches.append({
            **known, "match_id": match_id, "game": cells[1], "map": cells[2],
            "result": cells[3].lower(), "player_team": cells[4], "ended_at": ended_at,
            "duration_seconds": known.get("duration_seconds"),
        })
    return matches


def match_interval(match: dict[str, Any]) -> tuple[datetime, datetime]:
    if match.get("ended_at") is None or match.get("duration_seconds") is None:
        raise ValueError("Match interval is unavailable")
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
        if match.get("ended_at") is None or match.get("duration_seconds") is None:
            continue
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
