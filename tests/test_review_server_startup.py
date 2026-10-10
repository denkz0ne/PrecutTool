from pathlib import Path


def test_review_server_installer_uses_headless_python_and_startup_fallback():
    script = (Path(__file__).parents[1] / "scripts" / "Install-BlockFrontReviewServer.ps1").read_text(encoding="utf-8")

    assert "pythonw.exe" in script
    assert "--no-browser" in script
    assert "Register-ScheduledTask" in script
    assert "BlockFront Highlight Pipeline Review Server.lnk" in script
