import pytest

from bf_highlight.clip_naming import DEFAULT_CLIP_NAME_PATTERN, format_clip_name, validate_clip_name_pattern


def test_pattern_renders_match_event_and_local_recording_fields():
    pattern = "{map} - {event_type} [{event_tags}] {date} {time}"
    assert format_clip_name(pattern, {
        "map": "Ardennes", "event_type": "Kill + Headshot", "event_tags": "kill, headshot",
        "date": "2026-10-10", "time": "21-05-09",
    }) == "Ardennes - Kill + Headshot [kill, headshot] 2026-10-10 21-05-09"


def test_unknown_or_unclosed_placeholder_is_rejected():
    with pytest.raises(ValueError, match="placeholder"):
        validate_clip_name_pattern("{map} {map_name}")
    with pytest.raises(ValueError, match="placeholder"):
        validate_clip_name_pattern("{map")


def test_result_is_safe_for_windows_and_empty_values_are_removed():
    actual = format_clip_name("{map} - {event_type} {result}", {"map": "Bad:/Map. ", "event_type": "Kill", "result": ""})
    assert actual == "Bad Map. - Kill"
    assert all(char not in actual for char in '<>:"/\\|?*')
    assert len(format_clip_name("x" * 400, {})) <= 160


def test_default_pattern_is_valid():
    assert validate_clip_name_pattern(DEFAULT_CLIP_NAME_PATTERN) == DEFAULT_CLIP_NAME_PATTERN

def test_victim_placeholder_is_optional_and_filename_safe():
    assert format_clip_name('{map} {event_type} {victim}', {'map':'Map','event_type':'kill','victim':'Enemy:Name'}) == 'Map kill Enemy Name'
    assert format_clip_name('{map} {victim}', {'map':'Map'}) == 'Map'
