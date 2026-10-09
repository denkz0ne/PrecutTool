"""Start the local UI directly from this checkout, or open the running UI."""
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bf_highlight.config import load_config
from bf_highlight.cli import main


def running(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return "BlockFront" in response.read().decode("utf-8")
    except OSError:
        return False


def open_when_ready(url):
    for _ in range(30):
        if running(url):
            webbrowser.open(url)
            return
        time.sleep(0.5)


if __name__ == "__main__":
    config = load_config()
    url = "http://{}:{}/".format(config["review"]["host"], config["review"]["port"])
    if running(url):
        print("BlockFront is already running: " + url)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
    else:
        if "--no-browser" not in sys.argv:
            threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
        sys.exit(main(["review"]))
