from bf_highlight.processing_profile import calibrated_cpu_options, persist_cpu_calibration


def test_profile_requires_verified_events_and_matches_workload(tmp_path):
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fixture")
    config = {"_root": tmp_path, "paths": {"ffmpeg": str(ffmpeg)}, "scan": {"sample_fps": 2}}
    report = {
        "codec": "h264", "width": 640, "height": 360, "event_count": 0,
        "recommendation": {"cpu": {"threads": 4, "adapter": None}, "reason": "Verified"},
    }
    assert not persist_cpu_calibration(config, report)
    assert calibrated_cpu_options(config, "h264", 640, 360).threads == 2

    assert persist_cpu_calibration(config, {**report, "event_count": 1})
    assert calibrated_cpu_options(config, "h264", 640, 360).threads == 4
    assert calibrated_cpu_options(config, "hevc", 640, 360).threads == 2
    assert calibrated_cpu_options({**config, "scan": {"sample_fps": 4}}, "h264", 640, 360).threads == 2

    ffmpeg.write_bytes(b"replacement")
    assert calibrated_cpu_options(config, "h264", 640, 360).threads == 2
