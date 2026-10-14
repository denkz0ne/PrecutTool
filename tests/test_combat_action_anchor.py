import importlib.util
from pathlib import Path


def module():
    spec=importlib.util.spec_from_file_location('combat_action_anchor_engine',Path(__file__).resolve().parents[1]/'scripts/combat_ai_engine.py')
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


def test_shot_frame_slightly_after_delayed_event_anchor_is_eligible():
    engine=module();e={'shot_candidates':[{'source_seconds':91.033,'cues':['ammo_decrease','calibrated_hit_marker']}]}
    assert engine.eligible_shots(e,91,89,92)==e['shot_candidates']
    assert engine.eligible_shots(e,90,89,92)==[]
    assert engine.eligible_shots(e,91,91.1,92)==[]
