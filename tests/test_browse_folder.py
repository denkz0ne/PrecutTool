import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bf_highlight.review.app import browse_folder_payload, choose_folder


class BrowseFolderTests(unittest.TestCase):
    @patch("bf_highlight.review.app.os.name", "nt")
    @patch("bf_highlight.review.app.subprocess.run")
    def test_choose_folder_uses_windows_sta_dialog(self, run):
        run.return_value = Mock(returncode=0, stdout="C:\\Media\\Minecraft\n", stderr="")

        selected = choose_folder()

        self.assertEqual(Path("C:/Media/Minecraft"), selected)
        command = run.call_args.args[0]
        self.assertEqual("powershell.exe", command[0])
        self.assertIn("-STA", command)

    def test_browse_folder_payload_returns_selected_path(self):
        folder = Path("C:/Media/BlockFront")
        with patch("bf_highlight.review.app.choose_folder", return_value=folder):
            payload = browse_folder_payload()

        self.assertEqual({"path": str(folder)}, payload)

    def test_browse_folder_payload_returns_empty_path_when_canceled(self):
        with patch("bf_highlight.review.app.choose_folder", return_value=None):
            payload = browse_folder_payload()

        self.assertEqual({"path": ""}, payload)


if __name__ == "__main__":
    unittest.main()
