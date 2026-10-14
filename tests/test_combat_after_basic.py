import logging
import time

import pytest
from fastapi.testclient import TestClient
from bf_highlight.db import connect, upsert_video
from bf_highlight.review.app import create_app


@pytest.mark.parametrize('proposal,fails,expected',[(False,False,1),(True,False,0),(False,True,1)])
def test_successful_basic_detection_schedules_optional_combat_without_failing_basic(tmp_path,monkeypatch,proposal,fails,expected):
    monkeypatch.setenv('PRECUTTOOL_AUTH_TOKEN','synthetic-test-token')
    monkeypatch.setattr('bf_highlight.review.app.detect_video_events',lambda *args,**kwargs:{'events':0,'clips':0,'proposal_only':proposal})
    config={'_root':str(tmp_path),'paths':{'database':str(tmp_path/'state.sqlite'),'export_json':str(tmp_path/'export.json')}}
    app=create_app(config);calls=[]
    def after_basic(video_id):
        calls.append(video_id)
        if fails:raise ValueError('Optional runtime unavailable')
        return {'jobs':[]}
    monkeypatch.setattr(app.state.combat_service,'after_basic',after_basic)
    db=connect(tmp_path/'state.sqlite')
    vid=upsert_video(db,{'path':str(tmp_path/'synthetic.mp4'),'sha256':'synthetic','size_bytes':1,'duration':3,'fps':120,'width':140,'height':90,'video_codec':'h264','audio_codec':'','audio_channels':0});db.close()
    try:
        with TestClient(app) as client:
            headers={'Authorization':'Bearer synthetic-test-token'}
            assert client.post(f'/api/videos/{vid}/detect',headers=headers).status_code==200
            for _ in range(100):
                result=client.get('/api/detections',headers=headers).json().get(str(vid),{})
                if result.get('state') in ('complete','proposal_ready','failed'):break
                time.sleep(.02)
            schedule_deadline=time.monotonic()+3
            while len(calls)<expected and time.monotonic()<schedule_deadline:
                time.sleep(.01)
            assert result['state']==('proposal_ready' if proposal else 'complete')
            assert len(calls)==expected
    finally:
        logger=logging.getLogger(f"bf-highlight-detection-{config['paths']['database']}")
        for handler in list(logger.handlers):
            logger.removeHandler(handler);handler.close()
