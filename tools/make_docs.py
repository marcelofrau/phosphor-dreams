"""Regenerate docs/ images: screenshots, hero animations, gallery montage, theme swatches.

Usage (from the repo root):
    python tools/make_docs.py shots            # one JPG per shader in docs/screenshots/
    python tools/make_docs.py heroes           # animated WebP/GIF heroes in docs/
    python tools/make_docs.py gallery          # docs/gallery.jpg montage (needs shots)
    python tools/make_docs.py swatches         # docs/themes.png palette strips
    python tools/make_docs.py all

Needs: Microsoft Edge (EDGE env var overrides the path), ffmpeg, ImageMagick (`magick`) and Pillow.
Rendering uses Edge headless with SwiftShader, so it works without a GPU but heavy shaders are slow.
"""
import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SHOTS = DOCS / "screenshots"
EDGE = os.environ.get("EDGE", r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
HEROES = {  # name -> (shader, start time, seconds, fps)
    "hero-matrix-rain": ("trail-matrix-rain", 5.0, 4, 12),
    "hero-flying-toasters": ("trail-flying-toasters", 8.0, 4, 12),
    "hero-synthwave": ("trail-synthwave", 4.0, 4, 12),
    "hero-starfield": ("trail-starfield", 3.0, 4, 12),
}
W, H = 1280, 720
HERO_W, HERO_H = 800, 450


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}/tools/shader-preview/index.html"


def edge_shot(url, out, w=W, h=H, tries=3):
    for attempt in range(tries):  # Edge sometimes exits with -1 under SwiftShader; a retry is enough
        try:
            return _edge_shot(url, out, w, h)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == tries - 1:
                raise


def _edge_shot(url, out, w, h):
    out = Path(out).resolve()  # Edge resolves a relative --screenshot path against its own folder
    prof = tempfile.mkdtemp(prefix="pd-edge-")
    try:
        subprocess.run(
            [EDGE, "--headless=new", "--disable-gpu-sandbox", f"--user-data-dir={prof}", f"--window-size={w},{h}",
             f"--screenshot={out}", "--virtual-time-budget=4000", "--use-angle=swiftshader",
             "--enable-unsafe-swiftshader", "--hide-scrollbars", url],
            check=True, capture_output=True, timeout=180)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    if not Path(out).exists():
        raise RuntimeError(f"no screenshot for {url}")


# sahaj-b cursor shaders overload built-ins (normalize) and use non-constant globals: fine in desktop GLSL 4.30,
# rejected by WebGL2, so the preview harness cannot render them
NO_PREVIEW = {"cursor-warp", "cursor-sweep", "cursor-tail", "cursor-sonic-boom", "cursor-ring", "cursor-rect-boom",
              "cursor-rect-ripple"}


def shaders():
    return sorted(p.stem for p in (ROOT / "shaders").glob("*.glsl") if p.stem not in NO_PREVIEW)


def shots(base):
    SHOTS.mkdir(parents=True, exist_ok=True)

    def one(name):
        png = SHOTS / f"{name}.png"
        edge_shot(f"{base}?shader={name}&t=6&cc=0.12", png)
        subprocess.run(["magick", str(png), "-resize", "960x540", "-quality", "82", str(SHOTS / f"{name}.jpg")], check=True)
        png.unlink()
        print("shot", name)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, shaders()))


def heroes(base):
    def frames(item):
        name, (shader, t0, secs, fps) = item
        if (DOCS / f"{name}.webp").exists() and not os.environ.get("FORCE"):
            return  # set FORCE=1 to rebuild
        tmp = Path(tempfile.mkdtemp(prefix=f"pd-{name}-"))
        n = secs * fps
        for i in range(n):
            png = tmp / f"f{i:03d}.png"
            # cc cycles so the cursor trail is visible in the loop
            edge_shot(f"{base}?shader={shader}&t={t0 + i / fps:.3f}&cc={0.05 + (i % fps) / fps * 0.5:.3f}&w={W}&h={H}", png)
        out = DOCS / f"{name}.webp"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(tmp / "f%03d.png"),
                        "-vf", f"scale={HERO_W}:{HERO_H}:flags=lanczos", "-loop", "0", "-quality", "55",
                        "-compression_level", "6", str(out)], check=True)
        gif = DOCS / f"{name}.gif"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(tmp / "f%03d.png"),
                        "-vf", "scale=640:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                        "-loop", "0", str(gif)], check=True)
        shutil.rmtree(tmp, ignore_errors=True)
        print("hero", name, out.stat().st_size // 1024, "KB webp", gif.stat().st_size // 1024, "KB gif")

    with ThreadPoolExecutor(2) as ex:
        list(ex.map(frames, HEROES.items()))


def gallery():
    files = [str(SHOTS / f"{n}.jpg") for n in shaders() if (SHOTS / f"{n}.jpg").exists()]
    subprocess.run(["magick", "montage", *files, "-tile", "4x", "-geometry", "480x270+4+4", "-background", "#0b0f14",
                    "-label", "%t", "-fill", "white", "-pointsize", "14", "-quality", "80", str(DOCS / "gallery.jpg")], check=True)


def swatches():
    from PIL import Image, ImageDraw, ImageFont

    themes = sorted(p for p in (ROOT / "themes").iterdir() if p.is_file())
    cols, cell, label_w, row_h = 2, 20, 290, 30
    rows = (len(themes) + cols - 1) // cols
    img = Image.new("RGB", (cols * (label_w + 20 * cell + 30), rows * row_h + 20), "#0b0f14")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("consola.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
    for i, p in enumerate(themes):
        kv, pal = {}, {}
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = (s.strip() for s in line.split("=", 1))
                if k == "palette":
                    n, c = v.split("=")
                    pal[int(n)] = c
                else:
                    kv[k] = v
        x0 = (i % cols) * (label_w + 20 * cell + 30) + 10
        y0 = (i // cols) * row_h + 10
        d.text((x0, y0 + 6), p.name.removeprefix("wt-"), fill="#d0d7de", font=font)
        x = x0 + label_w
        d.rectangle([x, y0, x + 2 * cell - 2, y0 + row_h - 8], fill=kv.get("background", "#000"))
        d.rectangle([x + 2 * cell, y0, x + 4 * cell - 2, y0 + row_h - 8], fill=kv.get("foreground", "#fff"))
        for n in range(16):
            xx = x + (4 + n) * cell
            d.rectangle([xx, y0, xx + cell - 2, y0 + row_h - 8], fill=pal.get(n, kv.get("background", "#000")))
    img.save(DOCS / "themes.png", optimize=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    DOCS.mkdir(exist_ok=True)
    srv, base = serve()
    if cmd in ("shots", "all"):
        shots(base)
    if cmd in ("heroes", "all"):
        heroes(base)
    if cmd in ("gallery", "all"):
        gallery()
    if cmd in ("swatches", "all"):
        swatches()
    srv.shutdown()
