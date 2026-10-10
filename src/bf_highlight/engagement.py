from __future__ import annotations

from typing import Any


def classify_engagement(backtrack_seconds: float) -> str:
    if backtrack_seconds <= 5:
        return "encounter"
    if backtrack_seconds >= 10:
        return "hunt"
    return "engagement"


def estimate_start(kill_time: float, signals: dict[str, Any], config: dict[str, Any]) -> float:
    max_backtrack = float(config["scan"]["max_backtrack_seconds"])
    motion = float(signals.get("motion_delta", 0.0))
    killfeed = float(signals.get("killfeed_delta", 0.0))
    if motion > 14 or killfeed > 35:
        backtrack = min(max_backtrack, 12.0)
    elif motion > 9:
        backtrack = min(max_backtrack, 8.0)
    else:
        backtrack = 4.0
    return max(0.0, kill_time - backtrack)


def make_highlights(video_id: int, duration: float, events: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    """Compose overlapping event windows into clips while retaining each source marker."""
    rows: list[dict[str, Any]] = []
    for event in sorted(events, key=lambda item: item["timestamp"]):
        timestamp = float(event["timestamp"])
        event_type = str(event["event_type"])
        if event_type in {"bot_kill", "assist", "unknown"}:
            continue
        default_tag = event_type if event_type in {"kill", "headshot", "no_scope", "death", "first_blood"} else "kill" if "kill" in event_type else "score"
        tags = list(event.get("signals", {}).get("tags") or [default_tag])
        if event_type != "score_event" and default_tag not in tags:
            tags.insert(0, default_tag)
        start = max(0.0, timestamp - float(config.get("scan", {}).get("clip_pre_seconds", 10.0)))
        end = min(duration, timestamp + float(config.get("scan", {}).get("clip_post_seconds", 3.0)))
        if end <= start:
            start = max(0.0, min(start, duration - 0.01))
            end = min(duration, start + 0.01)
        row = {
            "video_id": video_id,
            "start": round(start, 3),
            "end": round(end, 3),
            "category": "DEATH" if event_type == "death" else "KILL" if "kill" in event_type else "EVENT",
            "status": "draft",
            "tags": ", ".join(dict.fromkeys(tags)),
            "notes": f"AUTO_SCORE: {event.get('signals', {}).get('score_text', default_tag)}",
            "confidence": round(float(event["confidence"]), 3),
            "kills": [{"time": timestamp, "type": event["event_type"], "confidence": event["confidence"]}],
        }
        if rows and row["start"] <= rows[-1]["end"] + float(config.get("scan", {}).get("clip_merge_epsilon_seconds", 0.0)):
            current = rows[-1]
            current["end"] = max(current["end"], row["end"])
            current["kills"].extend(row["kills"])
            current["tags"] = ", ".join(dict.fromkeys((current["tags"] + ", " + row["tags"]).split(", ")))
            current["confidence"] = max(current["confidence"], row["confidence"])
            if current["category"] != row["category"]:
                current["category"] = "KILL" if "KILL" in {current["category"], row["category"]} else "EVENT"
            continue
        rows.append(row)
    return rows
