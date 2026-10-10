"""Validated workflow preferences, stored additively outside media records."""
from __future__ import annotations

import copy
import json
import math
import re
from datetime import datetime
from pathlib import Path

from .db import connect, get_app_settings, validate_project_settings

EVENT_TYPES = ('kill', 'headshot', 'no_scope', 'death', 'first_blood', 'score_event')
FIELDS = {
    'sample_fps': ('Score samples per second', 'scan', 'score_sample_fps', .25, 30, 2),
    'ocr_gap': ('Retry interval for unreadable score text (s)', 'detection', 'score_ocr_min_gap_seconds', 0, 10, 2),
    'delta_min': ('Minimum score-text change', 'detection', 'score_text_delta_min', 0, 1, .0004),
    'delta_max': ('Maximum score-text change', 'detection', 'score_text_delta_max', 0, 1, 1),
    'pre_roll': ('Clip padding before event (s)', 'scan', 'clip_pre_seconds', 0, 120, 10),
    'post_roll': ('Clip padding after event (s)', 'scan', 'clip_post_seconds', 0, 120, 3),
    'merge_epsilon': ('Extra overlap tolerance (s)', 'scan', 'clip_merge_epsilon_seconds', 0, 1, 0),
    'confidence_min': ('Minimum detector confidence', 'detection', 'confidence_min', 0, 1, 0),
}

def read_preferences(db):
    row = db.execute("SELECT value_json FROM app_settings WHERE key='workflow_preferences'").fetchone()
    result = json.loads(row[0]) if row else {'global': {}, 'presets': {}}
    result['projects'] = {}
    for project in db.execute('SELECT id,settings_json FROM projects'):
        settings = json.loads(project['settings_json'] or '{}')
        scope = {section: settings[f'{section}_profile'] for section in ('detector', 'export') if f'{section}_profile' in settings}
        if scope:
            result['projects'][str(project['id'])] = scope
    return result

def write_preferences(db, values):
    db.execute("INSERT INTO app_settings(key,value_json) VALUES('workflow_preferences',?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (json.dumps({key: value for key, value in values.items() if key != 'projects'}, ensure_ascii=False),))
    db.commit()

def detector_defaults(config):
    values = {key: config.get(section, {}).get(setting, fallback) for key, (_, section, setting, _, _, fallback) in FIELDS.items()}
    values['roi'] = list(config.get('roi', {}).get('score_hud', [.7, .17, .29, .38]))
    values['enabled_events'] = list(EVENT_TYPES)
    return values

def number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{label} must be a finite number between {low} and {high}')
    return float(value)

def validate_detector(values):
    if not isinstance(values, dict) or set(values) - (set(FIELDS) | {'roi', 'enabled_events'}):
        raise ValueError('Unknown detector preference')
    result = {}
    for key, value in values.items():
        if key in FIELDS:
            label, _, _, low, high, _ = FIELDS[key]
            result[key] = number(value, low, high, label)
        elif key == 'roi':
            if not isinstance(value, list) or len(value) != 4:
                raise ValueError('Score ROI must contain x, y, width, height')
            result[key] = [number(item, 0, 1, 'ROI coordinate') for item in value]
            x, y, width, height = result[key]
            if not width or not height or x + width > 1.000001 or y + height > 1.000001:
                raise ValueError('Score ROI must fit inside the source frame')
        else:
            if not isinstance(value, list) or len(value) > len(EVENT_TYPES) or any(item not in EVENT_TYPES for item in value):
                raise ValueError('Unknown event class')
            result[key] = list(dict.fromkeys(value))
    return result

def effective_detector(db, config, project_id):
    prefs = read_preferences(db)
    result = {**detector_defaults(config), **prefs.get('global', {}).get('detector', {}), **prefs.get('projects', {}).get(str(project_id), {}).get('detector', {})}
    if result['delta_min'] > result['delta_max']:
        raise ValueError('Minimum score change exceeds maximum')
    return result

def detection_config(db, config, project_id):
    result = copy.deepcopy(config)
    values = effective_detector(db, config, project_id)
    for key, (_, section, setting, _, _, _) in FIELDS.items():
        result.setdefault(section, {})[setting] = values[key]
    result.setdefault('roi', {})['score_hud'] = values['roi']
    result.setdefault('detection', {})['enabled_events'] = values['enabled_events']
    return result

EXPORT_DEFAULTS = {'filename_pattern': '{project}', 'marker_labels': {}, 'vegas_executable': ''}

def effective_export(db, project_id):
    prefs = read_preferences(db)
    result = {**EXPORT_DEFAULTS, **prefs.get('global', {}).get('export', {}), **prefs.get('projects', {}).get(str(project_id), {}).get('export', {})}
    result['marker_labels'] = {**prefs.get('global', {}).get('export', {}).get('marker_labels', {}), **prefs.get('projects', {}).get(str(project_id), {}).get('export', {}).get('marker_labels', {})}
    return result

def validate_export(values):
    if not isinstance(values, dict) or set(values) - set(EXPORT_DEFAULTS):
        raise ValueError('Unknown export preference')
    result = {}
    for key, value in values.items():
        if key == 'filename_pattern':
            if not isinstance(value, str) or not value.strip() or len(value) > 150:
                raise ValueError('Export filename pattern must contain 1–150 characters')
            rest = re.sub(r'\{(?:project|date)\}', '', value)
            if '{' in rest or '}' in rest:
                raise ValueError('Export filename fields: {project}, {date}')
            result[key] = value.strip()
        elif key == 'marker_labels':
            if not isinstance(value, dict) or set(value) - set(EVENT_TYPES):
                raise ValueError('Unknown marker class')
            if any(not isinstance(label, str) or not label.strip() or len(label) > 80 or any(ord(c) < 32 for c in label) for label in value.values()):
                raise ValueError('Marker labels must contain 1–80 printable characters')
            result[key] = {kind: label.strip() for kind, label in value.items()}
        else:
            if not isinstance(value, str) or len(value) > 1000:
                raise ValueError('Invalid VEGAS executable path')
            value = value.strip()
            if value and (not Path(value).is_absolute() or not Path(value).is_file() or Path(value).suffix.lower() != '.exe'):
                raise ValueError('Choose an existing absolute VEGAS .exe path or leave it empty for discovery')
            result[key] = value
    return result

def export_base_name(settings, project):
    return settings['filename_pattern'].replace('{project}', project).replace('{date}', datetime.now().strftime('%Y-%m-%d'))

def install_workflow_routes(app, db_path, config):
    from fastapi import Body, HTTPException, Query
    from fastapi.responses import JSONResponse
    from .vegas_bridge import find_vegas_executable

    def require_project(db, project_id):
        if not db.execute('SELECT id FROM projects WHERE id=?', (project_id,)).fetchone():
            raise HTTPException(status_code=404, detail='Project not found')

    @app.get('/api/workflow-preferences')
    def read(project_id: int = Query(ge=1)):
        db = connect(db_path)
        try:
            require_project(db, project_id)
            prefs = read_preferences(db)
            export = effective_export(db, project_id)
            return {'global': prefs.get('global', {}), 'global_effective': {**detector_defaults(config), **prefs.get('global', {}).get('detector', {})}, 'global_export': {**EXPORT_DEFAULTS, **prefs.get('global', {}).get('export', {})}, 'project': prefs.get('projects', {}).get(str(project_id), {}), 'effective': effective_detector(db, config, project_id), 'effective_export': export, 'presets': prefs.get('presets', {}), 'fields': [{'key': key, 'label': data[0], 'min': data[3], 'max': data[4]} for key, data in FIELDS.items()], 'event_types': EVENT_TYPES, 'integration': {'executable_found': bool(export['vegas_executable'] or find_vegas_executable()), 'workers': 1, 'profile': 'BlockFront', 'managed_in_vegas': ['final render encoding', 'GPU worker scheduling', 'audio normalization', 'append to existing project']}}
        finally:
            db.close()

    @app.post('/api/workflow-preferences')
    def save(payload: dict = Body(...)):
        db = connect(db_path)
        try:
            project_id = payload.get('project_id')
            if project_id is not None:
                if isinstance(project_id, bool) or not isinstance(project_id, int) or project_id < 1:
                    raise ValueError('Invalid project scope')
                require_project(db, project_id)
            section = payload.get('section')
            if not isinstance(section, str) or section not in {'detector', 'export'}:
                raise ValueError('Unknown preference section')
            prefs = read_preferences(db)
            scope = prefs.setdefault('global', {}) if project_id is None else prefs.setdefault('projects', {}).setdefault(str(project_id), {})
            if payload.get('reset') is True:
                scope.pop(section, None)
            else:
                scope[section] = validate_detector(payload.get('values')) if section == 'detector' else validate_export(payload.get('values'))
            # Validate inheritance before committing any scope changes.
            detector = {**detector_defaults(config), **prefs.get('global', {}).get('detector', {}), **prefs.get('projects', {}).get(str(project_id), {}).get('detector', {})}
            if detector['delta_min'] > detector['delta_max']:
                raise ValueError('Minimum score change exceeds maximum')
            for override in prefs.get('projects', {}).values():
                merged = {**detector_defaults(config), **prefs.get('global', {}).get('detector', {}), **override.get('detector', {})}
                if merged['delta_min'] > merged['delta_max']:
                    raise ValueError('Thresholds conflict with a project override')
            if project_id is None:
                write_preferences(db, prefs)
            else:
                current = json.loads(db.execute('SELECT settings_json FROM projects WHERE id=?', (project_id,)).fetchone()[0] or '{}')
                if payload.get('reset') is True:
                    current.pop(f'{section}_profile', None)
                else:
                    current[f'{section}_profile'] = scope[section]
                db.execute('UPDATE projects SET settings_json=? WHERE id=?', (json.dumps(current, ensure_ascii=False), project_id))
                db.commit()
            return {'ok': True}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()

    @app.post('/api/export-presets')
    def save_preset(payload: dict = Body(...)):
        db = connect(db_path)
        try:
            name = payload.get('name')
            if not isinstance(name, str) or not name.strip() or len(name) > 80:
                raise ValueError('Preset name must contain 1–80 characters')
            if not isinstance(payload.get('settings'), dict):
                raise ValueError('Preset settings must be a width/height/FPS mapping')
            settings = validate_project_settings(payload['settings'])
            if set(settings) != {'vegas_width', 'vegas_height', 'vegas_fps'}:
                raise ValueError('Preset requires width, height and FPS')
            prefs = read_preferences(db)
            presets = prefs.setdefault('presets', {})
            if name.strip() not in presets and len(presets) >= 50:
                raise ValueError('At most 50 named presets')
            presets[name.strip()] = settings
            write_preferences(db, prefs)
            return {'ok': True}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()

    @app.delete('/api/export-presets/{name:path}')
    def remove_preset(name: str):
        db = connect(db_path)
        try:
            prefs = read_preferences(db)
            prefs.setdefault('presets', {}).pop(name, None)
            write_preferences(db, prefs)
            return {'ok': True}
        finally:
            db.close()

    def render_record(db, render_id):
        row = db.execute('SELECT * FROM final_renders WHERE id=?', (render_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail='Final render not found')
        if row['state'] != 'confirmed':
            raise HTTPException(status_code=400, detail='Confirm this final render before preparing publication')
        return row

    def read_draft(db, render_id):
        row = db.execute('SELECT value_json FROM app_settings WHERE key=?', (f'publish_draft:{render_id}',)).fetchone()
        identity = render_identity(db, render_id)
        envelope = json.loads(row[0]) if row else {}
        return envelope['draft'] if envelope.get('render_identity') == identity else {'title': '', 'caption': '', 'hashtags': '', 'platform': 'both', 'cover_seconds': 0, 'variants': '', 'state': 'draft'}

    def render_identity(db, render_id):
        row = db.execute('SELECT project_id,path,size_bytes,mtime_ns FROM final_renders WHERE id=?', (render_id,)).fetchone()
        return list(row)

    @app.get('/api/final-renders/{render_id}/publishing')
    def publishing(render_id: int):
        db = connect(db_path)
        try:
            render_record(db, render_id)
            return read_draft(db, render_id)
        finally:
            db.close()

    @app.post('/api/final-renders/{render_id}/publishing')
    def save_publishing(render_id: int, payload: dict = Body(...)):
        db = connect(db_path)
        try:
            render = render_record(db, render_id)
            allowed = {'title', 'caption', 'hashtags', 'platform', 'cover_seconds', 'variants', 'state'}
            if set(payload) - allowed:
                raise ValueError('Unknown publication preparation field')
            draft = read_draft(db, render_id)
            for key, limit in {'title': 150, 'caption': 5000, 'hashtags': 1500, 'variants': 1000}.items():
                value = payload.get(key, draft[key])
                if not isinstance(value, str) or len(value) > limit or '\x00' in value:
                    raise ValueError(f'{key} must be text up to {limit} characters')
                draft[key] = value
            draft['platform'] = payload.get('platform', draft['platform'])
            draft['state'] = payload.get('state', draft['state'])
            if not isinstance(draft['platform'], str) or not isinstance(draft['state'], str) or draft['platform'] not in {'instagram', 'youtube', 'both'} or draft['state'] not in {'draft', 'ready'}:
                raise ValueError('Invalid preparation platform/state')
            draft['cover_seconds'] = number(payload.get('cover_seconds', draft['cover_seconds']), 0, max(0, float(render['duration']) - .001), 'Cover time')
            envelope = {'render_identity': render_identity(db, render_id), 'draft': draft}
            db.execute("INSERT INTO app_settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=CURRENT_TIMESTAMP", (f'publish_draft:{render_id}', json.dumps(envelope, ensure_ascii=False)))
            db.commit()
            return draft
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()

    @app.get('/api/final-renders/{render_id}/publishing/download')
    def download_publishing(render_id: int):
        db = connect(db_path)
        try:
            render = render_record(db, render_id)
            draft = read_draft(db, render_id)
            return JSONResponse({'format': 'precuttool-publishing-preparation-v1', 'render': {'filename': Path(render['path']).name, 'duration': render['duration'], 'width': render['width'], 'height': render['height']}, 'preparation': draft, 'cover_url': f"/final-renders/{render_id}/thumbnail?time={draft['cover_seconds']}", 'uploaded': False}, headers={'Content-Disposition': f'attachment; filename="render-{render_id}-publishing.json"'})
        finally:
            db.close()
