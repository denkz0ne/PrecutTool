from __future__ import annotations

import sqlite3


def project_statistics(conn: sqlite3.Connection, project_id: int) -> dict:
    if conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
        raise ValueError("Project not found")

    video = conn.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(duration), 0) AS seconds, "
        "COALESCE(SUM(CASE WHEN review_status='done' THEN 1 ELSE 0 END), 0) AS done "
        "FROM videos WHERE project_id=?",
        (project_id,),
    ).fetchone()
    events = {
        str(row["event_type"]).lower(): int(row["count"])
        for row in conn.execute(
            "SELECT e.event_type, COUNT(*) AS count FROM events e "
            "JOIN videos v ON v.id=e.video_id WHERE v.project_id=? "
            "GROUP BY e.event_type ORDER BY e.event_type",
            (project_id,),
        ).fetchall()
    }
    clips = {
        str(row["status"]): int(row["count"])
        for row in conn.execute(
            "SELECT h.status, COUNT(*) AS count FROM highlights h "
            "JOIN videos v ON v.id=h.video_id WHERE v.project_id=? GROUP BY h.status",
            (project_id,),
        ).fetchall()
    }
    selected_seconds = conn.execute(
        "SELECT COALESCE(SUM(h.end-h.start), 0) FROM highlights h "
        "JOIN videos v ON v.id=h.video_id WHERE v.project_id=? AND h.status='selected'",
        (project_id,),
    ).fetchone()[0]
    exports = {
        str(row["state"]): int(row["count"])
        for row in conn.execute(
            "SELECT state, COUNT(*) AS count FROM vegas_export_jobs WHERE project_id=? GROUP BY state",
            (project_id,),
        ).fetchall()
    }
    renders = {
        str(row["state"]): int(row["count"])
        for row in conn.execute(
            "SELECT state, COUNT(*) AS count FROM final_renders WHERE project_id=? GROUP BY state",
            (project_id,),
        ).fetchall()
    }
    return {
        "videos": {
            "video_count": int(video["count"]),
            "source_seconds": round(float(video["seconds"]), 2),
            "done_videos": int(video["done"]),
        },
        "events": events,
        "clips": {
            **clips,
            "total": sum(clips.values()),
            "selected_seconds": round(float(selected_seconds), 2),
        },
        "exports": {**exports, "total": sum(exports.values())},
        "final_renders": {**renders, "total": sum(renders.values())},
    }
