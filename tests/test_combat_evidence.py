import numpy as np
import pytest
from bf_highlight.review.combat_evidence import analyse_evidence, fuse_target_evidence


def image():
    return np.zeros((200,400,3),np.uint8)


def box(x,y,w,h):
    return [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]


def reader_rows(rows):
    return lambda frame: (rows, None)


def row(killer='Owner',victim='Enemy',y=4):
    return [[box(2,y,45,12),killer,.99],[box(90,y,45,12),victim,.99]]


def settings():
    return {'player_aliases':['Owner'],'killfeed_region':[0,0,1,1], 'killfeed_icon_gaps':True}


def test_adjacent_frames_prove_owner_role_and_preserve_geometry():
    result=analyse_evidence([(1,image()),(1.1,image())],settings(),reader_rows(row()))
    assert result['owner_kill_candidates'][0]['victim']=='Enemy'
    assert result['owner_kill_candidates'][0]['notification_seconds']==1
    assert result['feed_observations'][0]['bbox']==[2,4,133,12]
    assert result['feed_observations'][0]['confidence']==.99


def test_assist_owner_and_bot_are_excluded_without_suppressing_real_row():
    rows=row('Ally + Owner','Enemy')+row('Owner','[BOT] Dummy',22)+row('Owner','Real',40)
    result=analyse_evidence([(1,image()),(1.1,image())],settings(),reader_rows(rows))
    assert [c['victim'] for c in result['owner_kill_candidates']]==['Real']


def test_duplicate_rows_scroll_but_two_distinct_kills_survive():
    results=iter([row(),row(y=22)+row(victim='Other'),row(y=40)+row(victim='Other',y=22)])
    result=analyse_evidence([(1,image()),(1.1,image()),(1.2,image())],settings(),lambda f:(next(results),None))
    assert [c['victim'] for c in result['owner_kill_candidates']]==['Enemy','Other']


def test_single_lowconfidence_or_merged_line_abstains():
    rows=[[box(2,4,140,12),'Owner Enemy',.99]]
    assert not analyse_evidence([(1,image()),(1.1,image())],settings(),reader_rows(rows))['owner_kill_candidates']
    assert not analyse_evidence([(1,image())],settings(),reader_rows(row()))['owner_kill_candidates']


def test_fusion_requires_unique_feed_and_target_identity():
    evidence={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':2,'confidence':.95}], 'shot_candidates':[], 'damage_candidates':[], 'uncertainty':[]}
    assert fuse_target_evidence({},evidence,2,{})['proposed_victim'] is None
    track={'target_association_confident':True,'forward_agreement':True,'first_visible_seconds':1,'visibility_transition_confirmed':True}
    assert fuse_target_evidence(track,evidence,2,{})['proposed_victim'] is None
    track['object_terminal_evidence']={'confirmed':True,'kind':'disappearance','source_seconds':1.9}
    result=fuse_target_evidence(track,evidence,2,{})
    assert result['proposed_victim']=='Enemy'
    assert result['metrics']['observable_response_ms'] is None
    evidence['owner_kill_candidates'].append({'victim':'Other','notification_seconds':2.05,'confidence':.99})
    assert fuse_target_evidence(track,evidence,2,{})['proposed_victim'] is None


def test_fusion_keeps_notifications_distinct_and_prefiring_null():
    evidence={'owner_kill_candidates':[], 'shot_candidates':[{'source_seconds':.9,'confidence':.99,'cues':['ammo_decrease','muzzle_flash'],'association':'crosshair_target'}], 'damage_candidates':[], 'uncertainty':[]}
    track={'target_association_confident':True,'forward_agreement':True,'first_visible_seconds':1,'visibility_transition_confirmed':True}
    result=fuse_target_evidence(track,evidence,2,{})
    assert result['metrics']['first_shot_seconds']==.9
    assert result['metrics']['observable_response_ms'] is None
    assert 'prefiring' in result['uncertainty']


def test_ammo_only_is_not_a_confirmed_shot_and_no_global_flash():
    rows=iter([[[box(2,4,45,12),'10/30',.99]],[[box(2,4,45,12),'9/30',.99]]])
    frames=[(1,image()),(1.1,np.full_like(image(),255))]
    result=analyse_evidence(frames,{'ammo_region':[0,0,1,1],'killfeed_region':[0,0,0,0]},lambda f:(next(rows),None))
    assert len(result['shot_candidates'])==1
    assert result['shot_candidates'][0]['cues']==['ammo_decrease']
    assert fuse_target_evidence({'target_association_confident':True},result,1.1,{})['first_shot_seconds'] is None


def test_terminal_unconfirmed_or_far_from_feed_cannot_name_victim():
    e={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':2,'confidence':.99}]}
    for terminal in ({'confirmed':False,'source_seconds':1.9},{'confirmed':True,'source_seconds':.1}):
        assert fuse_target_evidence({'target_association_confident':True,'object_terminal_evidence':terminal},e,2,{})['victim_name'] is None


def test_localized_muzzle_flash_and_ammo_drop_corroborate_source_time():
    base=image(); flashed=base.copy(); flashed[100:120,190:215]=[20,220,255]
    rows=iter([[[box(2,4,45,12),'10/30',.99]],[[box(2,4,45,12),'9/30',.99]],[[box(2,4,45,12),'9/30',.99]]])
    result=analyse_evidence([(1,base),(1.01,flashed),(1.02,base)],{'ammo_region':[0,0,1,1],'muzzle_region':[.3,.35,.4,.4],'ammo_sample_fps':120,'killfeed_region':[0,0,0,0]},lambda f:(next(rows),None))
    assert result['shot_candidates'][0]['source_seconds']==1.01
    assert set(result['shot_candidates'][0]['cues'])=={'ammo_decrease','muzzle_flash'}
    assert result['shot_candidates'][0]['association']=='unknown'


def test_panel_name_extraction_requires_plus_for_three_colored_names():
    frame=np.full_like(image(),100);frame[30:50,10:150]=10
    frame[34:46,14:44]=[30,40,180];frame[34:46,65:95]=[30,40,180];frame[34:46,115:145]=[30,180,40]
    # A fake reader is necessary to isolate geometry from external model weights.
    def read(crop):
        h,w=crop.shape[:2]
        if w>200: return ([],None)
        return ([[box(0,0,20,10),'Owner',.99]],None)
    r=analyse_evidence([(1,frame),(1.1,frame)],{'player_aliases':['Owner'],'killfeed_region':[0,0,1,1]},read)
    assert not r['owner_kill_candidates']


def test_black_panel_recovers_two_separate_colored_name_tokens():
    frame=np.full_like(image(),100);frame[30:50,10:150]=10
    frame[34:46,14:44]=[30,40,180];frame[34:46,115:145]=[30,180,40]
    def read(crop):
        if crop.shape[1]>200: return ([],None)
        text='Owner' if crop[:,:,2].sum()>crop[:,:,1].sum() else 'Enemy'
        return ([[box(0,0,20,10),text,.99]],None)
    r=analyse_evidence([(1,frame),(1.1,frame)],{'player_aliases':['Owner'],'killfeed_region':[0,0,1,1]},read)
    assert r['owner_kill_candidates'][0]['victim']=='Enemy'


def test_streaming_generator_retains_only_local_flash_evidence():
    base=image();flash=base.copy();flash[100:120,190:215]=[20,220,255]
    rows=iter([[[box(2,4,45,12),'10/30',.99]],[[box(2,4,45,12),'9/30',.99]],[[box(2,4,45,12),'9/30',.99]]])
    frames=((t,f) for t,f in [(1,base),(1.01,flash),(1.02,base)])
    r=analyse_evidence(frames,{'ammo_region':[0,0,1,1],'muzzle_region':[.3,.35,.4,.4],'ammo_sample_fps':120,'killfeed_roi':[0,0,0,0]},lambda f:(next(rows),None))
    assert set(r['shot_candidates'][0]['cues'])=={'ammo_decrease','muzzle_flash'}


def test_notification_anchor_does_not_become_lethal_hit():
    r=fuse_target_evidence({}, {'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':2,'confidence':.99}]},2,{})
    assert r['action_anchors']==[{'kind':'kill_notification','source_seconds':2.0}]
    assert r['lethal_hit_seconds'] is None


def test_feed_sampling_is_bounded_independently_of_fast_frames():
    calls=[]
    def read(f):calls.append(1);return ([],None)
    analyse_evidence([(1,image()),(1.01,image()),(1.02,image()),(1.1,image())],{'killfeed_roi':[0,0,1,1],'killfeed_icon_gaps':True,'feed_sample_fps':10},read)
    assert len(calls)==2


def test_supported_terminal_needs_unique_owner_feed_hit_and_persistent_collapse():
    from bf_highlight.review.combat_evidence import analyze_target_actions
    frames=[];masks=[]
    for i in range(6):
        f=image();m=np.zeros(f.shape[:2],bool)
        if i<2:m[70:130,190:210]=True
        else:m[110:125,180:225]=True
        if i==1:f[98:103,198:203]=[0,0,255]
        frames.append((1+i*.1,f));masks.append(m)
    e={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':1.5,'confidence':.99}], 'shot_candidates':[{'source_seconds':1.1,'association':'crosshair_target','cues':['ammo_decrease','muzzle_flash'],'confidence':.99}]}
    config={'hit_marker_region':[.48,.48,.04,.04],'hit_marker_color_bgr':[0,0,255]}
    r=analyze_target_actions(frames,masks,e,config)
    assert r['object_terminal_evidence']['confirmed']
    assert r['object_terminal_evidence']['source_seconds']==1.1
    e['owner_kill_candidates'].append({'victim':'Other','notification_seconds':1.5,'confidence':.99})
    assert analyze_target_actions(frames,masks,e,config)['object_terminal_evidence'] is None


def test_mask_loss_or_crouching_without_local_hit_never_proves_lethal():
    from bf_highlight.review.combat_evidence import analyze_target_actions
    frames=[(i*.1,image()) for i in range(6)]
    masks=[np.zeros(image().shape[:2],bool) for _ in frames]
    for m in masks[:2]:m[70:130,190:210]=True
    e={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':.5,'confidence':.99}]}
    assert analyze_target_actions(frames,masks,e,{})['object_terminal_evidence'] is None


def test_aim_start_requires_camera_motion_toward_tracked_target():
    from bf_highlight.review.combat_evidence import analyze_target_actions
    rng=np.random.default_rng(93);base=rng.integers(40,180,(200,400,3),dtype=np.uint8)
    frames=[];masks=[]
    for i in range(4):
        frame=np.roll(base,-4*i,axis=1);mask=np.zeros((200,400),bool);mask[70:130,260-4*i:280-4*i]=True
        frames.append((1+i*.1,frame));masks.append(mask)
    result=analyze_target_actions(frames,masks,{}, {})
    assert result['aim_start_seconds']==1.1
    assert result['aim_uncertainty_seconds']==pytest.approx(.1)
    # Target movement in a stationary scene cannot establish camera correction.
    stationary=[(t,base.copy()) for t,_ in frames]
    assert analyze_target_actions(stationary,masks,{}, {})['aim_start_seconds'] is None


def test_fusion_camera_aim_and_terminal_metrics_require_verified_track():
    track={'target_association_confident':True,'forward_agreement':True,'visibility_transition_confirmed':True,'first_visible_seconds':1,'aim_start_seconds':1.1,'aim_uncertainty_seconds':.1,'object_terminal_evidence':{'kind':'lethal_hit','confirmed':True,'source_seconds':1.3,'uncertainty_seconds':.1}}
    e={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':1.5,'confidence':.95}]}
    r=fuse_target_evidence(track,e,1.5,{})
    assert r['aim_start_seconds']==1.1
    assert r['metrics']['aim_response']['seconds']==pytest.approx(.1)
    assert r['metrics']['visible_encounter']['seconds']==pytest.approx(.3)
    track['forward_agreement']=False
    r=fuse_target_evidence(track,e,1.5,{})
    assert r['aim_start_seconds'] is None
    assert r['victim_name'] is None


def test_missing_forward_verification_abstains_from_numeric_actions():
    e={'shot_candidates':[{'source_seconds':1.1,'confidence':.99,'cues':['ammo_decrease','muzzle_flash'],'association':'crosshair_target'}]}
    r=fuse_target_evidence({'target_association_confident':True},e,1.5,{})
    assert r['first_shot_seconds'] is None


def test_nullable_killfeed_roi_uses_observed_default_without_crashing():
    r=analyse_evidence([(1,image())],{'killfeed_roi':None},lambda frame:([],None))
    assert r['owner_kill_candidates']==[]
    assert 'player_aliases_not_calibrated' in r['uncertainty']


def test_interval_uncertainty_includes_both_visibility_and_action_boundaries():
    track={'target_association_confident':True,'forward_agreement':True,'visibility_transition_confirmed':True,'first_visible_seconds':1,'visibility_uncertainty_seconds':.1,'aim_start_seconds':1.2,'aim_uncertainty_seconds':.02,'object_terminal_evidence':{'kind':'lethal_hit','confirmed':True,'source_seconds':1.4,'uncertainty_seconds':.03}}
    evidence={'shot_candidates':[{'source_seconds':1.3,'confidence':.99,'cues':['ammo_decrease','muzzle_flash'],'association':'crosshair_target','uncertainty_seconds':.01}]}
    r=fuse_target_evidence(track,evidence,1.5,{})
    assert r['metrics']['visual_response_to_shot']['uncertainty_seconds']==pytest.approx(.11)
    assert r['metrics']['aim_response']['uncertainty_seconds']==pytest.approx(.12)
    assert r['metrics']['visible_encounter']['uncertainty_seconds']==pytest.approx(.13)
    assert r['metrics']['engagement_to_lethal_hit']['uncertainty_seconds']==pytest.approx(.04)


def test_row_already_visible_at_window_boundary_cannot_link_automatic_victim():
    e=analyse_evidence([(1,image()),(1.1,image())],settings(),reader_rows(row()))
    assert e['owner_kill_candidates'][0]['notification_onset_confirmed'] is False
    track={'target_association_confident':True,'forward_agreement':True,'object_terminal_evidence':{'confirmed':True,'kind':'lethal_hit','source_seconds':.95}}
    assert fuse_target_evidence(track,e,1,{})['victim_name'] is None


def test_new_row_after_a_sample_has_positive_observed_onset():
    inputs=iter([[],row(),row()])
    e=analyse_evidence([(1,image()),(1.1,image()),(1.2,image())],settings(),lambda f:(next(inputs),None))
    assert e['owner_kill_candidates'][0]['notification_onset_confirmed'] is True


def test_ammo_ocr_cadence_is_bounded_but_marker_remains_native():
    calls=[]
    def reader(f):calls.append(1);return ([[box(1,1,20,10),'5/15',.99]],None)
    frames=[(i/120,image()) for i in range(13)]
    analyse_evidence(frames,{'killfeed_roi':[0,0,0,0],'ammo_region':[.8,.9,.1,.1],'ammo_sample_fps':30},reader)
    assert len(calls)==4


def test_calibrated_native_hit_marker_corroborates_ammo_shot():
    frames=[]
    for i in range(7):
        f=image()
        if i==3:f[97:100,197:200]=[0,0,200]
        frames.append((i/120,f))
    values=iter(['5/15','4/15'])
    r=analyse_evidence(frames,{'killfeed_roi':[0,0,0,0],'ammo_region':[.8,.9,.1,.1],'ammo_sample_fps':30,'hit_marker_region':[.48,.48,.04,.04],'hit_marker_color_bgr':[0,0,200],'hit_marker_min_pixels':4},lambda f:([[box(1,1,20,10),next(values),.99]],None))
    shot=r['shot_candidates'][0]
    assert set(shot['cues'])=={'ammo_decrease','calibrated_hit_marker'}
    assert shot['source_seconds']==pytest.approx(4/120)
    assert shot['hit_marker_seconds']==pytest.approx(3/120)


def test_compact_owner_feed_needs_local_kill_notice_and_icon_geometry():
    def frame(active):
        f=np.full_like(image(),100)
        if active:
            f[30:50,0:150]=10;f[34:46,12:35]=255;f[34:46,60:145]=[30,180,40];f[160:180,320:360]=200
        return f
    def read(crop):
        if crop.shape[:2]==(20,40):return ([[box(1,1,30,12),'+1 Kill(s)',.99]],None) if crop.mean()>150 else ([],None)
        if crop.shape[1]<350:return ([[box(1,1,50,12),'Enemy',.99]],None)
        return ([],None)
    config={'player_aliases':['Owner'],'owner_feed_compact':True,'killfeed_roi':[0,0,1,1],'local_kill_region':[.8,.8,.1,.1]}
    r=analyse_evidence([(1,frame(False)),(1.1,frame(True)),(1.2,frame(True))],config,read)
    assert r['owner_kill_candidates'][0]['victim']=='Enemy'
    assert r['owner_kill_candidates'][0]['local_kill_notice_seconds']==1.1
    assert r['feed_observations'][0]['owner_role']=='killer'
    config.pop('local_kill_region')
    assert analyse_evidence([(1,frame(False)),(1.1,frame(True)),(1.2,frame(True))],config,read)['owner_kill_candidates']==[]


def test_terminal_tilt_and_local_white_particles_with_hit_is_positive():
    from bf_highlight.review.combat_evidence import analyze_target_actions
    frames=[];masks=[]
    for i in range(6):
        f=np.full_like(image(),100);m=np.zeros(f.shape[:2],np.uint8)
        if i<2:m[70:130,190:210]=1
        else:
            import cv2
            rect=cv2.boxPoints(((200,108),(20,60),45)).astype(np.int32);cv2.fillConvexPoly(m,rect,1)
            for x,y in [(194,98),(205,106),(197,115)]:f[y:y+3,x:x+3]=255
        if i==1:f[98:103,198:203]=[0,0,255]
        frames.append((1+i*.1,f));masks.append(m.astype(bool))
    e={'owner_kill_candidates':[{'victim':'Enemy','notification_seconds':1.5,'confidence':.99}], 'shot_candidates':[{'source_seconds':1.1,'association':'crosshair_target','cues':['ammo_decrease','calibrated_hit_marker'],'confidence':.99}]}
    settings={'hit_marker_region':[.48,.48,.04,.04],'hit_marker_color_bgr':[0,0,255]}
    r=analyze_target_actions(frames,masks,e,settings)
    assert r['object_terminal_evidence']['confirmed']
    assert 'localized_death_particles' in r['object_terminal_evidence']['cues']
    for _,f in frames:f[:]=100
    assert analyze_target_actions(frames,masks,e,settings)['object_terminal_evidence'] is None


def test_font_geometry_retains_white_owner_assist_roles_with_measured_iou():
    from unittest.mock import patch
    tokens=[{'text':name,'confidence':.6,'font_match_accepted':True,'bbox':[x,4,w,12]} for name,x,w in [('Owner',2,35),('+',43,8),('Ally',60,35),('Enemy',140,35)]]
    with patch('bf_highlight.review.combat_evidence._font_tokens',return_value=tokens):
        r=analyse_evidence([(1,image()),(1.1,image())],{**settings(),'font_atlas_path':'local-profile-font'},lambda f:([],None))
    assert r['owner_kill_candidates'][0]['victim']=='Enemy'
    assert r['feed_observations'][0]['roles']['assist']==['Ally']
    assert r['feed_observations'][0]['confidence']==.6
    tokens[0]['text']='Ally';tokens[2]['text']='Owner'
    with patch('bf_highlight.review.combat_evidence._font_tokens',return_value=tokens):
        r=analyse_evidence([(1,image()),(1.1,image())],{**settings(),'font_atlas_path':'local-profile-font'},lambda f:([],None))
    assert not r['owner_kill_candidates']
    assert r['feed_observations'][0]['owner_role']=='assist'


def test_unreadable_first_actor_with_visible_owner_assist_never_becomes_owner_kill():
    from unittest.mock import patch
    tokens=[{'text':'','unreadable_name':True,'confidence':.6,'bbox':[2,4,35,12]}, {'text':'+','font_match_accepted':True,'confidence':.7,'bbox':[43,4,8,12]}, {'text':'Owner','font_match_accepted':True,'confidence':.7,'bbox':[60,4,35,12]}, {'text':'Enemy','font_match_accepted':True,'confidence':.7,'bbox':[140,4,35,12]}]
    with patch('bf_highlight.review.combat_evidence._font_tokens',return_value=tokens):
        r=analyse_evidence([(1,image()),(1.1,image())],{**settings(),'font_atlas_path':'local-profile-font'},lambda f:([],None))
    assert not r['owner_kill_candidates']
    assert r['feed_observations'][0]['owner_role']=='assist'
    tokens[0].update(text='Owner',font_match_accepted=True,unreadable_name=False);tokens[2].update(text='',unreadable_name=True,font_match_accepted=False)
    with patch('bf_highlight.review.combat_evidence._font_tokens',return_value=tokens):
        r=analyse_evidence([(1,image()),(1.1,image())],{**settings(),'font_atlas_path':'local-profile-font'},lambda f:([],None))
    assert r['owner_kill_candidates'][0]['victim']=='Enemy'
    assert r['feed_observations'][0]['assist_unknown_count']==1


def test_feed_consensus_survives_one_uncertain_ocr_frame_and_assist_variation():
    low=row();low[1][2]=.5
    rows=iter([row(),low,row()])
    r=analyse_evidence([(1,image()),(1.1,image()),(1.2,image())],settings(),lambda f:(next(rows),None))
    assert len(r['owner_kill_candidates'])==1
    assert r['owner_kill_candidates'][0]['observation_indices']==[0,2]
