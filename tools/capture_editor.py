"""Screenshot the config editor (Windows only). Uses a scratch config, never your real one.

    python tools/capture_editor.py [page ...]     # default: appearance theme

Output: docs/editor-<page>.png. Needs Pillow and customtkinter. The window is grabbed by handle
(Pillow 11.2+), so other windows never end up in the image (about 30 s per page: fonts load in the background).
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
user32 = ctypes.windll.user32
user32.SetProcessDPIAware()


def find_window():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value == "Noctty Config Editor" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def main(pages):
    scratch = Path(tempfile.mkdtemp(prefix="pd-editor-"))
    data = scratch / "noctty"
    for folder in ("themes", "shaders"):
        (data / folder).mkdir(parents=True, exist_ok=True)
        for item in (ROOT / folder).iterdir():
            (data / folder / item.name).write_bytes(item.read_bytes())
    config = data / "config.ghostty"
    config.write_text((ROOT / "config.ghostty").read_text(encoding="utf-8").replace(
        r"C:\Users\<you>\AppData\Local\noctty\shaders", str(data / "shaders")), encoding="utf-8")
    env = dict(os.environ, LOCALAPPDATA=str(scratch), PYTHONDONTWRITEBYTECODE="1")
    for page in pages:
        proc = subprocess.Popen([sys.executable, str(ROOT / "config-editor.py"), "--config", str(config), "--page", page], env=env)
        try:
            hwnd = None
            for _ in range(60):
                time.sleep(1)
                hwnd = find_window()
                if hwnd:
                    break
            if not hwnd:
                raise RuntimeError("editor window not found")
            time.sleep(30)  # font and theme catalogs load in the background
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
            time.sleep(1.5)
            out = ROOT / "docs" / f"editor-{page}.png"
            # grab the window itself, not the screen: other windows on top must never end up in the image
            ImageGrab.grab(window=hwnd).save(out, optimize=True)
            print("saved", out)
        finally:
            proc.terminate()


if __name__ == "__main__":
    main(sys.argv[1:] or ["appearance", "theme"])
