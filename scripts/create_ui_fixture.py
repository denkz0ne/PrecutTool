"""Create an isolated synthetic profile for desktop UI acceptance, never user footage."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bf_highlight.db import add_activity_log, add_highlight, connect, replace_events, save_app_settings, save_detection_proposal, set_detection_job, set_video_match, upsert_blockfront_matches, upsert_video


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--encoder", choices=("libopenh264", "libx264"), default="libopenh264")
    parser.add_argument("--port", type=int, default=58720)
    args = parser.parse_args()
    root = args.root.resolve(); media = root / "synthetic-sources"; media.mkdir(parents=True, exist_ok=True)
    data = root / "data"; data.mkdir(exist_ok=True)
    config_dir = root / "config"; config_dir.mkdir(exist_ok=True)
    config = yaml.safe_load((Path(__file__).resolve().parents[1] / "config/pipeline.example.yaml").read_text())
    config["paths"].update(database=str(data / "precuttool.sqlite"), export_json=str(data / "highlights.json"), vegas_json=str(data / "vegas.json"), ffmpeg=str(args.ffmpeg.resolve()), ffprobe=str(args.ffmpeg.resolve().with_name("ffprobe.exe")))
    config["review"].update(host="127.0.0.1", port=args.port)
    (config_dir / "pipeline.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    db = connect(data / "precuttool.sqlite")
    db.execute("UPDATE projects SET name='Demo project', input_dir=? WHERE id=1", (str(media),))
    db.execute("INSERT OR IGNORE INTO projects(id,name) VALUES(2,'Empty project')"); db.commit()
    for i, color in enumerate(["0x233d56", "0x3a4e3d", "0x594338"], start=1):
        fps = [120, 60, 30][i - 1]
        path = media / f"Capture {i:02d}.mp4"
        if not path.exists():
            subprocess.run([str(args.ffmpeg), "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate={fps}", "-vf", f"drawbox=x=0:y=0:w=640:h=60:color={color}:t=fill", "-t", "95", "-c:v", args.encoder, "-pix_fmt", "yuv420p", "-b:v", "700k", "-y", str(path)], check=True, timeout=180)
        probe = subprocess.run([str(args.ffmpeg.resolve().with_name("ffprobe.exe")), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,avg_frame_rate,nb_frames", "-of", "json", str(path)], capture_output=True, text=True, check=True)
        streams = json.loads(probe.stdout).get("streams", [])
        if not streams or int(streams[0].get("nb_frames") or 0) < fps * 90:
            raise RuntimeError(f"Synthetic Capture {i:02d} did not contain the expected video frames")
        vid = upsert_video(db, {"project_id":1, "path":str(path), "sha256":hashlib.sha256(path.read_bytes()).hexdigest(), "size_bytes":path.stat().st_size, "duration":95, "fps":fps, "width":640, "height":360, "video_codec":"h264", "audio_codec":"", "audio_channels":0, "recording_time_utc":"2026-10-08T18:23:34Z", "recording_time_source":"metadata"})
        match = {"match_id":f"demo-{i}", "map":["Storm","Ursprung","Vicoli"][i-1], "game":"dom", "result":"win", "duration_seconds":1050, "started_at":"2026-10-08T18:15:00Z", "ended_at":"2026-10-08T18:32:31Z"}
        upsert_blockfront_matches(db,[match]); set_video_match(db,vid,match)
        events=[]
        for n, time in enumerate([13,27,42,58,74,88]):
            kind=["kill","headshot","kill","death","kill","headshot"][n]
            events.append({"timestamp":time,"event_type":kind,"confidence":.9,"signals":{"tags":[kind]}})
            if db.execute("SELECT count(*) FROM highlights WHERE video_id=?",(vid,)).fetchone()[0]<6:
                clip_id=add_highlight(db,vid,time-7,min(95,time+3),category=f"{match['map']} · {kind.replace('_',' ').title()} {n+1:02d}",status=["selected","draft","candidate","draft","used","selected"][n],tags=kind,notes="Synthetic UI acceptance clip")
                db.execute("UPDATE highlights SET kills_json=? WHERE id=?",(json.dumps([{"time":time,"type":kind,"confidence":.9}]),clip_id));db.commit()
        replace_events(db,vid,events)
        db.execute("UPDATE videos SET review_status=? WHERE id=?",(["done","in_progress","new"][i-1],vid));db.commit()
        if i==3:set_detection_job(db,vid,"failed",error="Synthetic detector failure — retry is available")
    proposal_event={"timestamp":92.0,"event_type":"kill","confidence":.94,"signals":{"tags":["kill"]}}
    first=db.execute("SELECT id FROM videos WHERE path LIKE '%Capture 01.mp4'").fetchone()[0]
    save_detection_proposal(db,first,"synthetic-acceptance",[proposal_event],[{"start":85.0,"end":95.0,"category":"Storm · Proposal event","status":"draft","tags":"kill","notes":"AUTO_SCORE: synthetic proposal","confidence":.94,"kills":[{"time":92.0,"type":"kill","confidence":.94}]}])
    set_detection_job(db,first,"proposal_ready","proposal")
    renders=root/"synthetic-renders";renders.mkdir(exist_ok=True)
    render=renders/"demo-final.mp4"
    if not render.exists():shutil.copy2(media/"Capture 01.mp4",render)
    db.execute("INSERT OR IGNORE INTO final_renders(project_id,path,size_bytes,mtime_ns,duration,width,height,video_codec,state) VALUES(1,?,?,?,?,640,360,'h264','candidate')",(str(render),render.stat().st_size,render.stat().st_mtime_ns,95))
    db.commit()
    save_app_settings(db,{"auto_detect_on_scan":False,"last_active_project_id":1,"vegas_fps":30,"ui_scale":1})
    if not db.execute("SELECT count(*) FROM activity_logs").fetchone()[0]:
        for message in ["Synthetic project prepared", "Detection completed: six events and six clips", "Review context is ready"]:add_activity_log(db,message)
    assert db.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 3, "Synthetic profile must contain three distinct videos"
    db.close();print(config_dir/"pipeline.yaml")


if __name__=="__main__": main()
