"""Validated global preview/timeline preferences, stored without schema migration."""
import json
import math
from contextlib import closing
from fastapi import HTTPException, Request
from bf_highlight.db import connect
from bf_highlight.config import project_path

DEFAULTS = {
    'preview_click_play_pause': True,
    'preview_mouse_frame_hold_enabled': True,
    'preview_mouse_hold_delay_ms': 500,
    'preview_mouse_frame_interval_ms': 500,
    'preview_right_click_action': 'frame_back',
    'preview_keyboard_frame_repeat_enabled': True,
    'preview_keyboard_frame_interval_ms': 100,
    'timeline_wheel_zoom_enabled': True,
    'timeline_wheel_zoom_sensitivity': 0.002,
    'timeline_wheel_zoom_inverted': False,
    'timeline_button_zoom_factor': 1.5,
    'timeline_ruler_min_tick_spacing': 80,
    'timeline_follow_paused_playhead': True,
}
# Millisecond integer ranges keep repeats bounded; zoom sensitivity is per pixel.
RANGES = {
    'preview_mouse_hold_delay_ms': (100, 3000),
    'preview_mouse_frame_interval_ms': (20, 2000),
    'preview_keyboard_frame_interval_ms': (20, 2000),
    'timeline_wheel_zoom_sensitivity': (0.0002, 0.01),
    'timeline_button_zoom_factor': (1.05, 4),
    'timeline_ruler_min_tick_spacing': (30, 240),
}


def validate_value(key, value):
    if key not in DEFAULTS:
        raise ValueError(f'Unsupported navigation setting: {key}')
    default = DEFAULTS[key]
    if isinstance(default, bool):
        valid = type(value) is bool
    elif key in RANGES:
        low, high = RANGES[key]
        valid = type(value) in (int, float) and low <= value <= high and math.isfinite(value)
        if type(default) is int:
            valid = valid and float(value).is_integer()
    else:
        valid = value in ('frame_back', 'context_menu')
    if not valid:
        bounds = f' ({RANGES[key][0]}–{RANGES[key][1]})' if key in RANGES else ''
        raise ValueError(f'Invalid value for {key}{bounds}.')
    return int(value) if type(default) is int else value


def get_navigation_preferences(conn):
    result = dict(DEFAULTS)
    row = conn.execute("SELECT value_json FROM app_settings WHERE key='navigation_preferences'").fetchone()
    try:
        saved = json.loads(row['value_json']) if row else {}
    except (ValueError, TypeError):
        saved = {}
    if isinstance(saved, dict):
        for key, value in saved.items():
            try:
                result[key] = validate_value(key, value)
            except (ValueError, TypeError):
                pass
    return result


def save_navigation_preferences(conn, changes=None, *, reset=False):
    if not isinstance(changes, dict):
        raise ValueError('Preferences must be an object.')
    validated = {key: validate_value(key, value) for key, value in changes.items()}
    result = dict(DEFAULTS) if reset else get_navigation_preferences(conn)
    result.update(validated)
    conn.execute("INSERT INTO app_settings(key,value_json) VALUES('navigation_preferences',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (json.dumps(result),))
    conn.commit()
    return result


def attach_navigation_routes(app, config):
    def response(conn):
        return {'preferences': get_navigation_preferences(conn), 'defaults': dict(DEFAULTS), 'ranges': {key: list(value) for key, value in RANGES.items()}}

    @app.get('/api/navigation-preferences')
    def read_preferences():
        with closing(connect(project_path(config, config['paths']['database']))) as conn:
            return response(conn)

    @app.post('/api/navigation-preferences')
    async def update_preferences(request: Request):
        try:
            payload = await request.json()
            if not isinstance(payload, dict) or set(payload) - {'preferences', 'reset'}:
                raise ValueError('Use preferences or reset for this settings group.')
            reset = payload.get('reset', False)
            if type(reset) is not bool:
                raise ValueError('Reset must be true or false.')
            if reset and payload.get('preferences'):
                raise ValueError('Reset cannot include changed preferences.')
            with closing(connect(project_path(config, config['paths']['database']))) as conn:
                save_navigation_preferences(conn, payload.get('preferences', {}), reset=reset)
                return response(conn)
        except (ValueError, TypeError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
