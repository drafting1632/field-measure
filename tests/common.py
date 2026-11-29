"""Shared setup for the Field Measure tests (Playwright, desktop Chrome, simulated laser)."""
import os, sys, tempfile, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Page under test: first argument, or index.html next to this folder.
PAGE = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "index.html").resolve().as_uri()
# Screenshots the tests save for a human to look at.
SHOTS = os.path.join(tempfile.gettempdir(), "fm-shots")
os.makedirs(SHOTS, exist_ok=True)


def launch(p):
    """Chrome from $CHROME, else the usual Linux path, else whatever Chrome is installed."""
    exe = os.environ.get("CHROME") or ("/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None)
    if exe:
        return p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
    return p.chromium.launch(channel="chrome")
