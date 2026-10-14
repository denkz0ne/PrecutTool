import numpy as np
from bf_highlight.review.combat_sam2 import mask_box, assess_track, associate_actions,cache_bytes

def test_background_mask_is_not_target():
    assert mask_box(np.ones((100,100),bool)) is None

def test_track_loss_is_not_appearance():
    masks=[np.zeros((100,100),bool) for _ in range(4)]
    for m in masks[2:]:m[40:60,40:50]=True
    result=assess_track([1,1.1,1.2,1.3],masks,masks,seed_index=3,manual=False,entry_verified=True)
    assert result['first_visible_seconds'] is None
    assert result['visibility_transition_confirmed'] is False

def test_positive_edge_entry_can_establish_visibility():
    masks=[np.zeros((100,100),bool) for _ in range(4)]
    masks[1][40:60,0:8]=True
    masks[2][40:60,2:12]=True
    masks[3][40:60,5:15]=True
    result=assess_track([1,1.1,1.2,1.3],masks,masks,seed_index=3,manual=False,entry_verified=True)
    assert result['first_visible_seconds']==1.1
    assert result['visibility_transition_confirmed']
    assert result['visibility_uncertainty_seconds']==.10000000000000009

def test_disagreement_abstains():
    a=np.zeros((100,100),bool);a[40:60,40:50]=True
    b=np.zeros((100,100),bool);b[40:60,70:80]=True
    result=assess_track([1,1.1],[a,a],[b,b],seed_index=1,manual=True)
    assert not result['forward_agreement']
    assert not result['target_association_confident']

def test_ammo_alone_not_associated_shot():
    m=np.zeros((100,100),bool);m[40:60,45:55]=True
    evidence={'shot_candidates':[{'source_seconds':1,'cues':['ammo_decrease'],'confidence':.99}]}
    associate_actions(evidence,[1],[m],True)
    assert evidence['shot_candidates'][0].get('association')!='crosshair_target'

def test_two_cues_and_crosshair_can_associate_shot():
    m=np.zeros((100,100),bool);m[40:60,45:55]=True
    evidence={'shot_candidates':[{'source_seconds':1,'cues':['ammo_decrease','muzzle_flash'],'confidence':.99}]}
    associate_actions(evidence,[1],[m],True)
    assert evidence['shot_candidates'][0]['association']=='crosshair_target'

def test_coarse_later_crosshair_does_not_associate_source_shot():
    m=np.zeros((100,100),bool);m[40:60,45:55]=True
    evidence={'shot_candidates':[{'source_seconds':1,'cues':['ammo_decrease','muzzle_flash'],'confidence':.99}]}
    associate_actions(evidence,[1.08],[m],True)
    assert evidence['shot_candidates'][0].get('association')!='crosshair_target'

def test_mask_reacquisition_at_edge_without_image_validation_unknown():
    m=np.zeros((100,100),bool);m[40:60,:8]=True
    frames=[np.zeros((100,100),bool),m,m,m]
    result=assess_track([0,.1,.2,.3],frames,frames,3)
    assert result['first_visible_seconds'] is None

def test_cache_accounts_for_model_frame_state():
    frame=np.zeros((100,100,3),np.uint8)
    assert cache_bytes([(0,frame)])>16*1024*1024

def test_shot_bracket_can_retain_target_before_recoil():
    a=np.zeros((100,100),bool);a[40:60,45:55]=True
    b=np.zeros((100,100),bool);b[30:45,45:55]=True
    evidence={'shot_candidates':[{'source_seconds':1.04,'source_interval':[1,1.04],'cues':['ammo_decrease','calibrated_hit_marker'],'confidence':.99}]}
    associate_actions(evidence,[1,1.04],[a,b],True)
    assert evidence['shot_candidates'][0]['association_source_seconds']==1


def test_reacquired_identity_cannot_supply_prior_visibility_or_action_masks():
    from bf_highlight.review.combat_sam2 import verified_masks
    edge=np.zeros((100,100),bool);edge[40:60,:8]=True
    center=np.zeros((100,100),bool);center[40:60,45:55]=True
    empty=np.zeros_like(center)
    masks=[empty,edge,edge,edge,empty,center,center]
    times=[i/10 for i in range(len(masks))]
    r=assess_track(times,masks,masks,6,entry_verified=True)
    assert [sample['time_seconds'] for sample in r['track']]==[.5,.6]
    assert r['first_visible_seconds'] is None
    filtered=verified_masks(times,masks,r)
    assert not any(m.any() for m in filtered[:5])
    assert filtered[5].any()
