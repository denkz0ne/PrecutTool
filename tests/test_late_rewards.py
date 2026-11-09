from pathlib import Path
from unittest.mock import patch

import numpy as np

from bf_highlight.detection import classify_score_events, scan_video


def test_headshot_suffixes_seen_in_reward_stack_keep_kill_and_headshot():
    for text in ['+L HEAD SHOTCSY +1 HILL S +1 5CORE', '+1 HEAD SHOT SY +1 HILL S LONG DISTANCE SHOT 4OM +1 SCORE']:
        assert [e['event_type'] for e in classify_score_events(text)] == ['kill', 'headshot']


def test_new_reward_inside_ocr_gap_is_read_before_recording_ends():
    frames = [(90., np.zeros((4, 4, 3), dtype=np.uint8)), (90.5, np.ones((4, 4, 3), dtype=np.uint8)), (91., np.ones((4, 4, 3), dtype=np.uint8))]
    config = {'scan': {'sample_fps': 2}, 'detection': {'score_text_delta_min': .0004, 'score_text_delta_max': 1, 'score_ocr_min_gap_seconds': 2}}
    with patch('bf_highlight.detection.iter_score_hud_frames', return_value=iter(frames)), patch('bf_highlight.detection.reward_text_delta', side_effect=[.01, .02, 0]), patch('bf_highlight.detection.read_score_text', side_effect=['+1 DEATH', '+1 KILL +1 HEADSHOT']):
        events = scan_video(Path('synthetic.mp4'), 1, config, 91.1, 4, 4, 'h264')
    assert [(e['timestamp'], e['event_type']) for e in events] == [(90., 'death'), (90.5, 'kill'), (90.5, 'headshot')]


def test_ocr_spelling_changes_do_not_duplicate_one_notification():
    frames = [(t, np.ones((4, 4, 3), dtype=np.uint8)) for t in [90., 90.5, 91.]]
    config = {'scan': {'sample_fps': 2}, 'detection': {'score_text_delta_min': .0004, 'score_text_delta_max': 1, 'score_ocr_min_gap_seconds': 2}}
    with patch('bf_highlight.detection.iter_score_hud_frames', return_value=iter(frames)), patch('bf_highlight.detection.reward_text_delta', return_value=.02), patch('bf_highlight.detection.read_score_text', side_effect=['+1 HEADSHOT +1 KILL', '+L HEAD SHOTCSY +1 HILL S', '+1 HEAD SHOT SY +1 KILLS']):
        events = scan_video(Path('synthetic.mp4'), 1, config, 91.1, 4, 4, 'h264')
    assert [(e['timestamp'], e['event_type']) for e in events] == [(90., 'kill'), (90., 'headshot')]


def test_excluded_reward_and_changed_kill_counts_allow_subsequent_events():
    texts = ['+1 KILL', '+1 BOT KILL +1 ASSIST', '+1 KILL', '+2 KILLS', '+1 KILL +1 KILL']
    frames = [(n * .5, np.ones((4, 4, 3), dtype=np.uint8)) for n in range(len(texts))]
    config = {'scan': {'sample_fps': 2}, 'detection': {'score_text_delta_min': .0004, 'score_text_delta_max': 1, 'score_ocr_min_gap_seconds': 2}}
    with patch('bf_highlight.detection.iter_score_hud_frames', return_value=iter(frames)), patch('bf_highlight.detection.reward_text_delta', return_value=.02), patch('bf_highlight.detection.read_score_text', side_effect=texts):
        events = scan_video(Path('synthetic.mp4'), 1, config, 2.1, 4, 4, 'h264')
    assert [(e['timestamp'], e['event_type']) for e in events] == [(0., 'kill'), (1., 'kill'), (1.5, 'kill'), (2., 'kill')]


def test_new_classification_survives_canonical_spelling_and_spacing_noise():
    texts = ['+1 HILL', '+1 KILL', '+ 1 KILL']
    frames = [(n * .5, np.ones((4, 4, 3), dtype=np.uint8)) for n in range(len(texts))]
    config = {'scan': {'sample_fps': 2}, 'detection': {'score_text_delta_min': .0004, 'score_text_delta_max': 1, 'score_ocr_min_gap_seconds': 2}}
    with patch('bf_highlight.detection.iter_score_hud_frames', return_value=iter(frames)), patch('bf_highlight.detection.reward_text_delta', return_value=.02), patch('bf_highlight.detection.read_score_text', side_effect=texts):
        events = scan_video(Path('synthetic.mp4'), 1, config, 1.1, 4, 4, 'h264')
    assert [(e['timestamp'], e['event_type']) for e in events if e['event_type'] == 'kill'] == [(.5, 'kill')]

def test_partial_reward_stack_does_not_reemit_visible_events():
    texts = [
        '+1 KILL +1 HEADSHOT',
        '+1 KILL +1 HEADSHOT +1 DEATH',
        '+1 KILL +1 DEATH',
        '+1 KILL +1 HEADSHOT +1 DEATH',
        '+2 KILLS +1 HEADSHOT +1 DEATH',
    ]
    frames = [(n * .5, np.ones((4, 4, 3), dtype=np.uint8)) for n in range(len(texts))]
    config = {'scan': {'sample_fps': 2}, 'detection': {'score_text_delta_min': .0004, 'score_text_delta_max': 1, 'score_ocr_min_gap_seconds': 2}}
    with patch('bf_highlight.detection.iter_score_hud_frames', return_value=iter(frames)), patch('bf_highlight.detection.reward_text_delta', return_value=.02), patch('bf_highlight.detection.read_score_text', side_effect=texts):
        events = scan_video(Path('synthetic.mp4'), 1, config, 2.1, 4, 4, 'h264')
    assert [(e['timestamp'], e['event_type']) for e in events] == [(0., 'kill'), (0., 'headshot'), (.5, 'death'), (2., 'kill')]
