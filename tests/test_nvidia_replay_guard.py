import unittest
from pathlib import Path


class NvidiaReplayGuardTests(unittest.TestCase):
    def test_guard_only_targets_blockfront_and_restarts_replay_once(self):
        script = Path("scripts/Start-BlockFrontReplayGuard.ps1").read_text(encoding="utf-8")

        self.assertIn("BlockFront", script)
        self.assertIn("javaw.exe", script)
        self.assertIn("%+{F10}", script)
        self.assertIn("[int]$ReplayResetDelaySeconds = 35", script)
        self.assertIn("Start-Sleep -Seconds $ReplayResetDelaySeconds", script)
        self.assertIn("Start-Sleep -Seconds 2", script)
        self.assertIn("$handled", script)

    def test_installer_has_non_admin_startup_fallback(self):
        installer = Path("scripts/Install-BlockFrontReplayGuard.ps1").read_text(encoding="utf-8")

        self.assertIn("Register-ScheduledTask", installer)
        self.assertIn("SpecialFolder]::Startup", installer)
        self.assertIn("BlockFront Replay Guard.lnk", installer)


if __name__ == "__main__":
    unittest.main()
