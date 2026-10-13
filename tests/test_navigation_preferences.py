import json
import math
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from bf_highlight.db import connect, save_app_settings, get_app_settings


def client_for(path):
    from bf_highlight.review.navigation_preferences import attach_navigation_routes
    app = FastAPI()
    attach_navigation_routes(app, {"paths": {"database": str(path)}})
    return TestClient(app)


def test_defaults_partial_save_restart_and_group_reset(tmp_path):
    path = tmp_path / "state.sqlite"
    with connect(path) as db:
        save_app_settings(db, {"preview_volume": 0.4})
    client = client_for(path)
    defaults = client.get('/api/navigation-preferences').json()
    assert defaults['preferences']['preview_mouse_hold_delay_ms'] == 500
    saved = client.post('/api/navigation-preferences', json={"preferences": {"preview_mouse_hold_delay_ms": 250, "preview_click_play_pause": False}})
    assert saved.status_code == 200
    assert saved.json()['preferences']['preview_mouse_hold_delay_ms'] == 250
    assert client_for(path).get('/api/navigation-preferences').json() == saved.json()
    assert client.post('/api/navigation-preferences', json={"reset": True}).json() == defaults
    with connect(path) as db:
        assert get_app_settings(db)['preview_volume'] == 0.4


@pytest.mark.parametrize('values', [{"preview_click_play_pause": "false"}, {"preview_mouse_hold_delay_ms": True}, {"preview_mouse_hold_delay_ms": 1}, {"preview_mouse_hold_delay_ms": 250.5}, {"timeline_button_zoom_factor": 100}, {"preview_right_click_action": "bad"}, {"other": 1}, {"timeline_wheel_zoom_sensitivity": float('nan')}, {"timeline_wheel_zoom_sensitivity": float('inf')}])
def test_invalid_preferences_are_rejected_atomically(tmp_path, values):
    client = client_for(tmp_path / 'state.sqlite')
    before = client.get('/api/navigation-preferences').json()
    response = client.post('/api/navigation-preferences', content=json.dumps({"preferences": values}), headers={'Content-Type': 'application/json'})
    assert response.status_code == 400
    assert response.json()['detail']
    assert client.get('/api/navigation-preferences').json() == before


def test_corrupt_saved_keys_normalize_to_defaults(tmp_path):
    path = tmp_path / 'state.sqlite'
    with connect(path) as db:
        db.execute("INSERT INTO app_settings(key,value_json) VALUES(?,?)", ('navigation_preferences', json.dumps({'preview_click_play_pause':'no', 'timeline_button_zoom_factor':2, 'unknown':42})))
    result = client_for(path).get('/api/navigation-preferences').json()['preferences']
    assert result['preview_click_play_pause'] is True
    assert result['timeline_button_zoom_factor'] == 2
    assert 'unknown' not in result


def test_excessively_large_number_returns_validation_error(tmp_path):
    client = client_for(tmp_path / 'state.sqlite')
    response = client.post('/api/navigation-preferences', json={'preferences': {'preview_mouse_hold_delay_ms': 10**1000}})
    assert response.status_code == 400


def test_relative_database_uses_config_root(tmp_path):
    from bf_highlight.review.navigation_preferences import attach_navigation_routes
    app = FastAPI()
    attach_navigation_routes(app, {'_root': str(tmp_path), 'paths': {'database': 'navigation-relative-test.sqlite'}})
    client = TestClient(app)
    response = client.post('/api/navigation-preferences', json={'preferences': {'timeline_button_zoom_factor': 2}})
    assert response.status_code == 200
    assert (tmp_path / 'navigation-relative-test.sqlite').is_file()
    with connect(tmp_path / 'navigation-relative-test.sqlite') as db:
        assert json.loads(db.execute("SELECT value_json FROM app_settings WHERE key='navigation_preferences'").fetchone()['value_json'])['timeline_button_zoom_factor'] == 2
