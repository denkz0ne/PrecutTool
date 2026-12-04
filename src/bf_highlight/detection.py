from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any, Callable
import re
import unicodedata

import cv2
import numpy as np
from rapidfuzz.distance import Levenshtein

from .processing_profile import calibrated_cpu_options, calibrated_gpu_options


_score_reader: Any = None
DETECTOR_VERSION = "blockfront-score-hud-4"
HEADSHOT_PATTERN = r"HE(?:AD|[A-Z]D)\s*SHOT(?:S|CSY|CS|SY|TS)?\b"


class DetectionCancelled(Exception):
    """Raised when a manually requested detection stop reaches the scanner."""


def normalize_score_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Z0-9+ ]+", " ", value.upper()).strip()


def classify_score_event(value: str) -> dict[str, Any] | None:
    text = normalize_score_text(value)
    has_kill = "KILL" in text
    has_death = "DEATH" in text
    tags: list[str] = []
    if has_kill:
        tags.append("kill")
    if has_death:
        tags.append("death")
    if has_kill and "BOT" in text:
        event_type = "bot_kill"
        tags.append("bot")
    elif has_kill:
        event_type = "kill"
    elif has_death:
        event_type = "death"
    else:
        event_type = "score_event"
    if re.search(HEADSHOT_PATTERN, text) or re.search(r"\bHS\b", text):
        tags.append("headshot")
    if "FIRST BLOOD" in text:
        tags.append("first blood")
    if "DOUBLE" in text:
        tags.append("double kill")
    if "TRIPLE" in text:
        tags.append("triple kill")
    if "SNIPER" in text:
        tags.append("sniper")
    if "LONG DISTANCE" in text or re.search(r"\bLONG\s+D[A-Z]{2,10}\s+SHOT", text):
        tags.append("long distance")
        distance = re.search(r"\b(\d{1,4})\s*[MN]\b", text)
        if distance:
            tags.append(f"{distance.group(1)}m")
    for token, tag in (
        ("ASSIST", "assist"),
        ("CAPTURE", "capture"),
        ("DEFEND", "defend"),
        ("REVENGE", "revenge"),
        ("AVENGER", "avenger"),
        ("OBJECTIVE", "objective"),
        ("STREAK", "streak"),
        ("SCORE", "score"),
    ):
        if token in text:
            tags.append(tag)
    if not tags:
        # The reward stack uses a leading plus for scores whose wording is new to us.
        if "+" not in text:
            return None
        tags.append("score")
    return {"event_type": event_type, "tags": list(dict.fromkeys(tags)), "text": text}


def classify_score_events(value: str) -> list[dict[str, Any]]:
    """Return independently addressable events from one OCR reward-stack observation."""
    text = normalize_score_text(value)
    if not text:
        return []
    fuzzy_bot_kills = len(re.findall(r"(?<![A-Z])BOT\s+(?:FILL|HILL)(?:S|CS|TS)?\b", text))
    fuzzy_kills = len(re.findall(r"(?<![A-Z])(?:FILL|HILL)(?:S|CS|TS)?\b", text))
    has_kill_context = (
        re.search(HEADSHOT_PATTERN + r"|\bHS\b", text)
        or re.search(r"\bLONG\s+DISTANCE\s+SHOT\b", text)
    )
    contextual_fuzzy_kills = max(0, fuzzy_kills - fuzzy_bot_kills) if has_kill_context else 0
    bot_kills = len(re.findall(r"(?<![A-Z])BOT\s+KILL(?:S|CS|TS)?\b", text)) + fuzzy_bot_kills
    kill_count = len(re.findall(r"(?<![A-Z])KILL(?:S|CS|TS)?\b", text)) + fuzzy_bot_kills + contextual_fuzzy_kills
    real_kill = kill_count > bot_kills
    legacy = classify_score_event(value)
    result: list[dict[str, Any]] = []
    if real_kill:
        result.append({"event_type": "kill", "tags": ["kill"], "text": text})
    if re.search(HEADSHOT_PATTERN, text) or re.search(r"\bHS\b", text):
        result.append({"event_type": "headshot", "tags": ["headshot"], "text": text})
    if re.search(r"\bNO\s* SCOPE\b|\bNOSCOPE\b", text):
        result.append({"event_type": "no_scope", "tags": ["no_scope"], "text": text})
    if re.search(r"\bDEATH\b", text):
        result.append({"event_type": "death", "tags": ["death"], "text": text})
    if re.search(r"\bFIRST\s+BLOOD\b", text):
        result.append({"event_type": "first_blood", "tags": ["first blood"], "text": text})
    if result:
        return result
    words = [word for word in re.findall(r"[A-Z]+", text) if word != "SCORE"]
    match_karma = any(
        8 <= len(candidate := words[index] + words[index + 1]) <= 12
        and Levenshtein.distance(candidate, "MATCHKARMA") <= 2
        for index in range(max(0, len(words) - 1))
    )
    if fuzzy_bot_kills or match_karma:
        return []
    # Retain legacy non-highlight score observations for compatibility, except assist-only/bot-only.
    if legacy and legacy["event_type"] != "bot_kill":
        retained_tags = [tag for tag in legacy["tags"] if tag not in {"assist", "bot"}]
        if retained_tags and retained_tags != ["score"]:
            return [{**legacy, "tags": retained_tags}]
    if legacy and (legacy["event_type"] == "bot_kill" or "assist" in legacy["tags"]):
        return []
    if not re.search(r"[A-Z0-9]", text):
        return []
    if legacy:
        return [{"event_type": "unknown", "tags": ["unknown"], "text": text}]
    return []


def read_score_text(image: np.ndarray) -> str:
    global _score_reader
    try:
        if _score_reader is None:
            from rapidocr_onnxruntime import RapidOCR
            _score_reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        scale = min(2.5, max(1.0, 640.0 / image.shape[1]))
        enlarged = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        result, _ = _score_reader(enlarged)
    except Exception:
        return ""
    return " ".join(str(row[1]) for row in result or [] if len(row) >= 2)


def notification_identity(value: str) -> str:
    """Ignore observed OCR spelling noise, retaining reward counts and context."""
    text = normalize_score_text(value)
    text = re.sub(HEADSHOT_PATTERN + r"(?:\s+(?:CSY|SY|S))?\b", "HEADSHOT", text)
    text = re.sub(r"(?<![A-Z])(?:KILL|HILL|FILL)(?:S|CS|TS)?(?:\s+S)?\b", "KILL", text)
    text = re.sub(r"\+\s*([0-9IL]+)\b", lambda match: "+" + match[1].replace("I", "1").replace("L", "1"), text)
    text = re.sub(r"\b5CORE\b", "SCORE", text)
    # The incidental score lines flicker/repeat independently of event rewards.
    text = re.sub(r"(?:\+\s*[0-9IL]+\s*)?SCORE\b", "", text)
    return " ".join(text.split())


def crop_roi(frame: np.ndarray, roi: list[float]) -> np.ndarray:
    height, width = frame.shape[:2]
    x, y, w, h = roi
    x1 = max(0, min(width - 1, int(width * x)))
    y1 = max(0, min(height - 1, int(height * y)))
    x2 = max(x1 + 1, min(width, int(width * (x + w))))
    y2 = max(y1 + 1, min(height, int(height * (y + h))))
    return frame[y1:y2, x1:x2]


def score_hud_geometry(width: int, height: int, roi: list[float]) -> tuple[int, int, int, int]:
    """Return an even FFmpeg crop rectangle for the reward stack at source resolution."""
    x, y, w, h = roi
    x1 = max(0, min(width - 2, int(width * x))) // 2 * 2
    y1 = max(0, min(height - 2, int(height * y))) // 2 * 2
    x2 = max(x1 + 2, min(width, int(width * (x + w)))) // 2 * 2
    y2 = max(y1 + 2, min(height, int(height * (y + h)))) // 2 * 2
    return x1, y1, x2 - x1, y2 - y1


def gray_delta(previous: np.ndarray | None, current: np.ndarray) -> float:
    gray = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)
    if previous is None:
        return 0.0
    resized_prev = cv2.resize(previous, (gray.shape[1], gray.shape[0]))
    return float(np.mean(cv2.absdiff(resized_prev, gray)))


def reward_text_mask(image: np.ndarray) -> np.ndarray:
    """Keep only the saturated HUD reward colors, not the changing game scene behind them."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, (0, 70, 80), (179, 255, 255))


def reward_text_delta(previous: np.ndarray | None, current: np.ndarray) -> float:
    current_mask = reward_text_mask(current)
    if previous is None:
        return 0.0
    previous_mask = reward_text_mask(previous)
    resized_previous = cv2.resize(previous_mask, (current_mask.shape[1], current_mask.shape[0]))
    return float(np.mean(cv2.absdiff(resized_previous, current_mask)) / 255.0)


def iter_sampled_frames(
    video_path: Path,
    config: dict[str, Any],
    width: int,
    height: int,
    codec: str,
    sample_fps: float | None = None,
):
    sample_fps = sample_fps or float(config["scan"]["sample_fps"])
    analysis_width = int(config["scan"].get("analysis_width", width))
    if analysis_width <= 0 or analysis_width > width:
        analysis_width = width
    analysis_height = max(2, int(round((height * analysis_width / width) / 2) * 2))
    ffmpeg = Path(config["paths"]["ffmpeg"])
    command = [str(ffmpeg), "-hide_banner", "-loglevel", "error"]
    command.extend([
        "-i",
        str(video_path),
        "-vf",
        f"scale={analysis_width}:{analysis_height},fps={sample_fps}",
        "-an",
        "-sn",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ])
    frame_size = analysis_width * analysis_height * 3
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert process.stdout is not None
    try:
        index = 0
        while True:
            raw = process.stdout.read(frame_size)
            if len(raw) < frame_size:
                break
            frame = np.frombuffer(raw, dtype=np.uint8).reshape((analysis_height, analysis_width, 3))
            yield index / sample_fps, frame
            index += 1
    finally:
        code = process.wait()
        if code != 0:
            raise RuntimeError(f"FFmpeg frame decode failed for {video_path}")


def iter_score_hud_frames(
    video_path: Path,
    config: dict[str, Any],
    width: int,
    height: int,
    codec: str,
    sample_fps: float,
    cancelled: Callable[[], bool] | None = None,
    process_started: Callable[[subprocess.Popen], None] | None = None,
):
    x, y, crop_width, crop_height = score_hud_geometry(width, height, config["roi"]["score_hud"])
    ffmpeg = Path(config["paths"]["ffmpeg"])
    command = [str(ffmpeg), "-hide_banner", "-loglevel", "error"]
    options = config.get("_decode_options")
    if options is None:
        options = calibrated_cpu_options(config, codec, width, height)
    command.extend([
        *options.input_flags(),
        "-i",
        str(video_path),
        "-vf",
        f"crop={crop_width}:{crop_height}:{x}:{y},fps={sample_fps}",
        "-an",
        "-sn",
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ])
    frame_size = crop_width * crop_height * 3
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    completed = False
    try:
        if process_started:
            process_started(process)
        assert process.stdout is not None
        index = 0
        while True:
            if cancelled and cancelled():
                raise DetectionCancelled()
            raw = process.stdout.read(frame_size)
            if not raw:
                break
            if len(raw) != frame_size:
                if cancelled and cancelled():
                    raise DetectionCancelled()
                raise RuntimeError(f"FFmpeg returned an incomplete score-HUD frame for {video_path}")
            frame = np.frombuffer(raw, dtype=np.uint8).reshape((crop_height, crop_width, 3))
            yield index / sample_fps, frame
            index += 1
        if cancelled and cancelled():
            raise DetectionCancelled()
        code = process.wait(timeout=10)
        completed = True
        if code != 0:
            raise RuntimeError(f"FFmpeg score-HUD decode failed for {video_path} (exit {code})")
    finally:
        if not completed:
            if process.poll() is None:
                process.kill()
            process.wait()
        if process.stdout is not None:
            process.stdout.close()


def scan_video(video_path: Path, video_id: int, config: dict[str, Any], duration: float, width: int, height: int, codec: str, cancelled: Callable[[], bool] | None = None, process_started: Callable[[subprocess.Popen], None] | None = None, diagnostic: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    if config.get("_gpu_requested") and "_decode_options" not in config:
        gpu = calibrated_gpu_options(config, codec, width, height)
        if gpu is not None:
            try:
                if diagnostic:
                    diagnostic(f"Decoder: calibrated D3D11VA adapter {gpu.adapter}")
                return scan_video(video_path, video_id, {**config, "_decode_options": gpu},
                                  duration, width, height, codec, cancelled, process_started, diagnostic)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                if cancelled and cancelled():
                    raise DetectionCancelled()
                if diagnostic:
                    diagnostic("D3D11VA failed; retrying the complete scan with software decoding")
    sample_fps = float(config["scan"].get("score_sample_fps", config["scan"]["sample_fps"]))
    thresholds = config["detection"]
    previous_score: np.ndarray | None = None
    visible_rewards: dict[str, tuple[tuple[int, ...], float]] = {}
    previous_reward_keys: set[str] = set()
    reward_patterns = {
        "kill": r"KILL", "headshot": r"HEADSHOT|HS", "death": r"DEATH",
        "no_scope": r"NO\s*SCOPE", "first_blood": r"FIRST\s+BLOOD",
    }
    dropout_seconds = max(0.75, 2.0 / sample_fps)
    last_ocr_timestamp = -float("inf")
    raw_events: list[dict[str, Any]] = []
    frame_count = 0
    ocr_attempts = 0
    retry_unreadable = False

    for timestamp, score_hud in iter_score_hud_frames(video_path, config, width, height, codec, sample_fps, cancelled, process_started):
        if cancelled and cancelled():
            raise DetectionCancelled()
        if timestamp > duration:
            break
        frame_count += 1
        score_delta = reward_text_delta(previous_score, score_hud)
        is_reward_change = (
            float(thresholds["score_text_delta_min"]) <= score_delta <= float(thresholds["score_text_delta_max"])
        )
        # A new observation must never wait behind a previous notification's OCR
        # cooldown. The configured gap only controls retries of unreadable text.
        should_read = is_reward_change or (
            retry_unreadable
            and timestamp - last_ocr_timestamp >= float(thresholds["score_ocr_min_gap_seconds"])
        )
        text = read_score_text(score_hud) if should_read else ""
        if should_read:
            last_ocr_timestamp = timestamp
            ocr_attempts += 1
            retry_unreadable = not bool(text) and bool(np.any(reward_text_mask(score_hud)))
        if should_read:
            classified = classify_score_events(text)
            identity = notification_identity(text)
            player_rewards = re.sub(r"\bBOT KILL\b", "", identity)
            if not classified and ((text and identity) or not retry_unreadable):
                visible_rewards.clear()
            if classified:
                visible_rewards = {
                    key: reward for key, reward in visible_rewards.items()
                    if key in previous_reward_keys or timestamp - reward[1] <= dropout_seconds
                }
                previous_reward_keys = set()
            for event in classified:
                event_type = event["event_type"]
                pattern = reward_patterns.get(event_type)
                if pattern:
                    amounts = tuple(sorted(
                        int(amount or 1) for amount in re.findall(
                            rf"(?:\+(\d+)\s*)?\b(?:{pattern})\b", player_rewards
                        )
                    )) or (1,)
                    reward_key = event_type
                else:
                    amounts = (1,)
                    reward_key = f"{event_type}:{identity}"
                previous_reward_keys.add(reward_key)
                previous_amounts, _ = visible_rewards.get(reward_key, ((), timestamp))
                visible_rewards[reward_key] = (amounts, timestamp)
                # Other lines in the stack can change or briefly drop out of OCR.
                # Emit an existing reward again only if its count grows.
                if previous_amounts and (amounts == previous_amounts or sum(amounts) < sum(previous_amounts)):
                    if sum(amounts) < sum(previous_amounts):
                        visible_rewards[reward_key] = (previous_amounts, timestamp)
                    continue
                confidence = min(0.98, 0.65 + min(score_delta, 35.0) / 100.0)
                raw_events.append({
                    "video_id": video_id,
                    "timestamp": timestamp,
                    "event_type": event_type,
                    "confidence": confidence,
                    "signals": {"detector_version": DETECTOR_VERSION, "score_hud_delta": round(score_delta, 3), "score_text": event["text"], "tags": event["tags"]},
                })
                if diagnostic:
                    diagnostic(f"event t={timestamp:.3f} type={event_type} tags={','.join(event['tags'])} delta={score_delta:.6f} text={event['text']}")
        # reward_text_delta expects the original BGR HUD crop on the next frame.
        previous_score = score_hud
    if cancelled and cancelled():
        raise DetectionCancelled()
    events = dedupe_events(raw_events, min_gap=float(thresholds.get("score_event_min_gap_seconds", 0.75)))
    if diagnostic:
        diagnostic(f"summary frames={frame_count} ocr_attempts={ocr_attempts} raw_events={len(raw_events)} events={len(events)}")
    return events


def dedupe_events(events: list[dict[str, Any]], min_gap: float = 1.5) -> list[dict[str, Any]]:
    # Time proximity alone cannot distinguish repeated OCR observations from two kills.
    unique: dict[tuple[float, str, str], dict[str, Any]] = {}
    for event in sorted(events, key=lambda item: item["timestamp"]):
        key = (round(float(event["timestamp"]), 3), str(event["event_type"]), str(event.get("signals", {}).get("score_text", "")))
        if key not in unique or float(event["confidence"]) > float(unique[key]["confidence"]):
            unique[key] = event
    return sorted(unique.values(), key=lambda item: item["timestamp"])
