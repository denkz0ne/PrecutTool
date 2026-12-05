from unittest.mock import patch

from bf_highlight.processing_policy import DecodeOptions
from bf_highlight.processing_profile import calibrated_gpu_options, set_processing_override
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


def test_gpu_gates_and_profile_override(tmp_path):
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"fixture")
    config = {"_root": tmp_path, "paths": {"ffmpeg": str(ffmpeg)}}
    cpu, gpu = {"threads": 4, "adapter": None}, {"threads": 2, "adapter": 1}
    def observed(options):
        return {"options": options, "seconds": [1.0, 1.0, 1.0],
                "matches_events": True, "verified_decode": True}
    report = {"codec": "h264", "width": 640, "height": 360, "event_count": 1,
              "recommendation": {"cpu": cpu, "accelerated": gpu, "reason": "Verified"},
              "measurements": [observed(cpu), observed(gpu)]}
    workload = (config, "h264", 640, 360)
    with patch("bf_highlight.processing_profile.gpu_fingerprint", return_value="verified-device"):
        assert persist_cpu_calibration(config, report, include_gpu=True)
        assert calibrated_gpu_options(*workload) == DecodeOptions(**gpu)
        assert set_processing_override(*workload, 0, DecodeOptions(**cpu))["revision"] == 1
        assert calibrated_gpu_options(*workload) is None
        try:
            set_processing_override(*workload, 0, None)
        except ValueError as error:
            assert "revision" in str(error)
        else:
            raise AssertionError("A stale revision replaced the override")
        try:
            set_processing_override(*workload, 1, DecodeOptions(threads=3))
        except ValueError as error:
            assert "verified" in str(error)
        else:
            raise AssertionError("An unmeasured option was accepted")
        assert set_processing_override(*workload, 1, None)["revision"] == 2
        assert calibrated_gpu_options(*workload) == DecodeOptions(**gpu)
    with patch("bf_highlight.processing_profile.gpu_fingerprint", return_value="changed-driver"):
        assert calibrated_gpu_options(*workload) is None
