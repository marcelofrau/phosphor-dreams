<div align="center">

# phosphor-dreams

**A glassy, animated Noctty/Ghostty-style terminal: CRT phosphor, aurora, bokeh, cursor trails and retro screensaver scenes.**

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D4.svg)](#requirements)
[![Terminal: Noctty](https://img.shields.io/badge/terminal-Noctty-8FF586.svg)](https://github.com/amanthanvi/noctty)

<img src="docs/hero-synthwave.webp" alt="Synthwave shader behind a terminal" width="720">

</div>

33 GLSL shaders, 52 color themes, a ready-to-use `config.ghostty`, a one-command installer and a GUI config editor for [Noctty](https://github.com/amanthanvi/noctty) on Windows. The shaders use the Ghostty/Shadertoy custom-shader interface (`mainImage`, `iTime`, `iChannel0`, `iCurrentCursor`, ...).

<table>
<tr>
<td><img src="docs/hero-matrix-rain.webp" alt="Matrix rain" width="360"></td>
<td><img src="docs/hero-flying-toasters.webp" alt="Flying toasters" width="360"></td>
</tr>
<tr>
<td><img src="docs/hero-starfield.webp" alt="Starfield" width="360"></td>
<td><img src="docs/hero-synthwave.webp" alt="Synthwave" width="360"></td>
</tr>
</table>

> Animated GIF versions of each hero sit next to the WebP files in `docs/`.

## Features

- **33 shaders**: cursor trails and cursor effects, an optional CRT scanline layer, neon bloom, and ambient scenes (flying toasters, synthwave, matrix rain, starfield, bokeh, rain window, ocean night, northern lights, Mystify, jellyfish, sakura, city night, soundwaves, snowfall, fireflies, caustics, circuit board, lava lamp). Every scene includes the cursor trail.
- **Text stays sharp**: background scenes are drawn only on the plain background, never over text or colored cells.
- **52 themes** imported from Windows Terminal color schemes, ready to use by name.
- **Tunable**: every shader has its constants at the top of the file (opacity, speed, colors, trail length).
- **Glassy window**: 85% background opacity, hidden decorations, quick terminal, session restore.
- **Safe installer**: validates the package, makes a timestamped backup, rewrites machine paths, validates the result with Noctty.
- **GUI config editor** (CustomTkinter) with live preview, a shader gallery with chaining and constant tuning, theme and palette editing, every Noctty setting with its docs, profiles and backups. It works side by side with Noctty's own Settings window.
- **Tested**: unit tests for the editor logic and a script that compile-checks every shader with glslang.

![Gallery of all shaders](docs/gallery.jpg)

## Shader gallery

The `cursor-*` imports from ghostty-cursor-shaders have no preview image (the WebGL harness cannot compile them). They draw over the whole terminal; use them alone, since scenes already have a trail. See [Credits](#credits).

"Animation" means the shader needs `custom-shader-animation = true` (Noctty redraws continuously). GPU cost is a rough guide, not a measurement.

| Preview | Shader | What it does | Animation | GPU |
| --- | --- | --- | --- | --- |
| <img src="docs/screenshots/cursor-trail.jpg" width="240"> | `cursor-trail` | Terminal Trail cursor effect: 80 ms lead, 240 ms tail, motion-blur samples. The default. | yes | low |
| <img src="docs/screenshots/smooth-cursor.jpg" width="240"> | `smooth-cursor` | Simpler caret glide, a fallback for the trail. | yes | low |
| <img src="docs/screenshots/cursor-ripple.jpg" width="240"> | `cursor-ripple` | A soft ring spreads from the cursor on every move. | yes | low |
| <img src="docs/screenshots/cursor-sparks.jpg" width="240"> | `cursor-sparks` | A few embers fly off behind the cursor when it moves. | yes | low |
| <img src="docs/screenshots/neon-glow.jpg" width="240"> | `neon-glow` | Bloom around bright text, tinted by the text color. | no | medium |
| <img src="docs/screenshots/crt-lite.jpg" width="240"> | `crt-lite` | Flat scanlines, phosphor stripes, faint color fringe and vignette (no curvature, so selection stays accurate). Chain it after any scene. | no (only for the optional flicker) | low |
| <img src="docs/screenshots/trail-aurora.jpg" width="240"> | `trail-aurora` | Cursor trail and aurora, without scanlines. | yes | medium |
| <img src="docs/screenshots/trail-flying-toasters.jpg" width="240"> | `trail-flying-toasters` | After Dark homage: flapping winged toasters and toast in three parallax waves, plus cursor trail. | yes | medium-high |
| <img src="docs/screenshots/trail-synthwave.jpg" width="240"> | `trail-synthwave` | 80s Outrun wireframe horizon, segmented sun, twinkling stars. | yes | medium |
| <img src="docs/screenshots/trail-matrix-rain.jpg" width="240"> | `trail-matrix-rain` | Falling digital glyph streams with phosphor heads. | yes | medium |
| <img src="docs/screenshots/trail-starfield.jpg" width="240"> | `trail-starfield` | Four-layer 3D starfield with diffraction glints and a nebula veil. | yes | medium-high |
| <img src="docs/screenshots/trail-soundwaves.jpg" width="240"> | `trail-soundwaves` | Multi-harmonic oscilloscope ribbons and a subtle spectrum meter along the bottom. | yes | medium |
| <img src="docs/screenshots/trail-snowfall.jpg" width="240"> | `trail-snowfall` | Quiet winter night: three layers of soft snowflakes swaying in slow wind gusts, a few big out-of-focus flakes and a faint cold mist at the bottom. | yes | medium |
| <img src="docs/screenshots/trail-fireflies.jpg" width="240"> | `trail-fireflies` | Summer dusk: warm fireflies drift on wandering paths, each blinking on its own, in three depth layers over a teal-to-violet haze. | yes | medium |
| <img src="docs/screenshots/trail-caustics.jpg" width="240"> | `trail-caustics` | Looking up from the bottom of a pool: drifting caustic light networks, faint slanted light shafts and a few wobbling bubbles. | yes | medium |
| <img src="docs/screenshots/trail-circuit.jpg" width="240"> | `trail-circuit` | Dim circuit board of emerald traces and solder pads, with cyan and amber data pulses running along them. | yes | low-medium |
| <img src="docs/screenshots/trail-lava-lamp.jpg" width="240"> | `trail-lava-lamp` | Slow retro lava lamp: soft magenta-to-orange blobs rise, stretch, merge and sink over a glow warmed from below. | yes | low-medium |
| <img src="docs/screenshots/trail-bokeh.jpg" width="240"> | `trail-bokeh` | Cursor trail and slowly drifting blurred lights. `BOKEH_SPEED = 0` freezes them. | yes | medium |
| <img src="docs/screenshots/trail-starfield-dark.jpg" width="240"> | `trail-starfield-dark` | Dimmer starfield with a subdued nebula. | yes | medium-high |
| <img src="docs/screenshots/trail-rain-window.jpg" width="240"> | `trail-rain-window` | Rainy night window with bokeh city lights and sliding drops. | yes | medium |
| <img src="docs/screenshots/trail-ocean-night.jpg" width="240"> | `trail-ocean-night` | Low moon and a moonlight glitter path on slow swells. | yes | low |
| <img src="docs/screenshots/trail-northern-lights.jpg" width="240"> | `trail-northern-lights` | Folding aurora ribbons over a dark ridge, faint stars. | yes | low |
| <img src="docs/screenshots/trail-mystify.jpg" width="240"> | `trail-mystify` | Windows Mystify homage: two bouncing polygons with fading echoes. | yes | medium |
| <img src="docs/screenshots/trail-jellyfish.jpg" width="240"> | `trail-jellyfish` | Glowing jellyfish pulsing upward through marine snow. | yes | low-medium |
| <img src="docs/screenshots/trail-sakura.jpg" width="240"> | `trail-sakura` | Pink petals drifting in three depth layers. | yes | low |
| <img src="docs/screenshots/trail-city-night.jpg" width="240"> | `trail-city-night` | Hazy skyline, windows turning on and off, blinking antenna. | yes | low |
| — | `cursor-warp` | Neovide-style smear between the old and new cursor spot. | yes | low |
| — | `cursor-sweep` | Cursor shape contracts from the old spot to the new one. | yes | low |
| — | `cursor-tail` | Comet tail behind the cursor, like kitty. | yes | low |
| — | `cursor-sonic-boom` | Shock wave when the cursor changes shape (for example Vim modes). | yes | low |
| — | `cursor-ring` | Ring burst when the cursor changes shape. | yes | low |
| — | `cursor-rect-boom` | Rectangular burst when the cursor changes shape. | yes | low |
| — | `cursor-rect-ripple` | Rectangular ripple when the cursor changes shape. | yes | low |

The cursor shaders need the real terminal cursor to be visible. Some programs hide it and draw their own; `config.ghostty` sets `CLAUDE_CODE_ACCESSIBILITY=1` so Claude Code keeps the real one. Remove that line if you do not use it.

The screenshots come from a small WebGL2 harness (see [Regenerating the images](#regenerating-the-images)), not from Noctty itself. Colors and blending are close, but not pixel-identical.

## Themes

52 Windows Terminal color schemes, stored as extensionless files in `themes/` (Noctty finds themes by exact file name). Each strip shows background, foreground, then the 16 ANSI colors.

![Theme swatches](docs/themes.png)

Switch with `theme = wt-dracula` in `config.ghostty`, or from the editor. List them with `noctty +list-themes`.

## Requirements

- Windows 10 1809 or newer, or Windows 11.
- [Noctty](https://github.com/amanthanvi/noctty) 1.3.138 or newer, with the OpenGL renderer (custom shaders need OpenGL 4.3; D3D11/WARP does not render them).
- A Nerd Font. The config uses `FantasqueSansM Nerd Font`; change `font-family` if you prefer another.
- PowerShell 7 to run the installer.
- Python 3 for the config editor (developed on 3.14), plus `pip install -r requirements.txt` (CustomTkinter, and Pillow for the shader thumbnails).
- Optional: Git Bash, WSL, Nushell, Elvish. Missing shells are dropped from the profile menu.

## Installation

```powershell
git clone https://github.com/marcelofrau/phosphor-dreams.git
cd phosphor-dreams
pwsh -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

The execution policy applies to that process only. Options:

```powershell
# Check the package and your Noctty install without writing anything
pwsh -NoProfile -File .\install.ps1 -DryRun

# Noctty installed somewhere else
pwsh -NoProfile -File .\install.ps1 -NocttyCommand 'D:\Apps\noctty\noctty.com'

# Reload a running Noctty afterwards (-Reload takes a value, it is not a switch)
pwsh -NoProfile -File .\install.ps1 -Reload $true
```

What the installer does:

1. Validates the package and finds Noctty (`C:\Program Files\noctty\noctty.com` or `PATH`).
2. Backs up your current config, themes and shaders to `%LOCALAPPDATA%\noctty\backups\phosphor-dreams-<timestamp>`.
3. Copies `themes/` and `shaders/` to `%LOCALAPPDATA%\noctty\`, updating packaged files without deleting personal assets.
4. On upgrades, leaves the existing `%LOCALAPPDATA%\noctty\config.ghostty` unchanged, including fonts, opacity, keybindings and all other preferences.
5. On first install only, rewrites placeholder paths and drops unavailable shell entries in the packaged config, then writes it to `%LOCALAPPDATA%\noctty\config.ghostty`.
6. Runs `noctty +validate-config` and checks that the themes load; it also checks profiles on first install.

### Manual installation

1. Copy `themes\*` to `%LOCALAPPDATA%\noctty\themes\` and `shaders\*` to `%LOCALAPPDATA%\noctty\shaders\`.
2. Copy `config.ghostty` to `%LOCALAPPDATA%\noctty\config.ghostty`.
3. Replace `C:\Users\<you>\AppData\Local\noctty\shaders` with your real shader folder, and `//wsl$/Ubuntu/home/<you>` with your WSL home (or `%USERPROFILE%`).
4. Validate: `noctty +validate-config`.

## Usage

### Config editor

```powershell
python -m pip install --user -r requirements.txt
python config-editor.py          # add --page shaders (or appearance, theme, effects, profiles, all, backups)
```

Or double-click `config-editor.cmd`. `Ctrl+S` applies and reloads; with **Live preview** on, most changes reach the running Noctty as you make them.

| Appearance | Theme & Palette |
| --- | --- |
| ![Appearance page](docs/editor-appearance.png) | ![Theme page](docs/editor-theme.png) |
| **Shaders** | **All settings** |
| ![Shaders page](docs/editor-shaders.png) | ![All settings page](docs/editor-all.png) |

Pages with a list show it on the left (one click picks an item, arrow keys step through it) and the details on the right. Each pane scrolls on its own; no scroll area sits inside another.

Pages:

- **Appearance**: searchable font list (Nerd Fonts filter, fallback fonts kept), size and text rendering.
- **Theme & Palette**: searchable list of every bundled and user theme, an optional second theme for light mode (`theme = light:A,dark:B`, pick it with the list's *Light-mode theme* button), palette editing and *save as a new theme*.
- **Shaders**: one click on a scene or cursor effect makes it the active shader. Post effects (`crt-lite`, `neon-glow`) are switches and always run after the scene. On the right, a **Preview** tab shows the image and description, and a **Settings** tab tunes the constants at the top of the shader (sliders, color pickers, *save as copy*, *restore pack version*). Animation is switched on for you when a shader needs it.
- **Window & Cursor**: window size and padding, transparency, cursor, background image, copy/paste and close behavior, quick terminal, resize overlay, rendering.
- **Profiles**: name, command, start folder, environment, order, hidden and default.
- **All settings**: every key from `noctty +show-config --default --docs` with its documentation, default and allowed values; edit or reset any of them, including `keybind` lines.
- **Backups**: recovery points with a diff against the current config, and restore.

How it writes the config:

- Only the settings you changed are written, in place; comments, keybindings and every other line stay as they are. Nothing is written (and no backup is made) when nothing changed.
- Each write is merged into the file as it is on disk at that moment, so changes saved by Noctty's own Settings window (`Ctrl+,`) or a text editor are kept. The editor watches the file and shows those changes within a second, without touching your unsaved edits.
- If the same setting changed in both places, Apply asks which value to keep.
- Every candidate is checked with `noctty +validate-config` before it replaces the file, and the 20 newest backups are kept.
- Shader tuning edits the installed file in `%LOCALAPPDATA%\noctty\shaders` and keeps the original in `backups\shaders`. The installer refreshes packaged shaders, so use *Save as copy* for variants you want to keep.

### Switching shaders and themes

Edit `config.ghostty` (or use the editor), then press `Ctrl+Shift+,` to reload:

```ini
custom-shader = C:\Users\<you>\AppData\Local\noctty\shaders\trail-synthwave.glsl
custom-shader-animation = true
theme = wt-dracula
```

Set `custom-shader-animation = false` only for the non-animated shaders (`neon-glow`, `crt-lite`). The scenes already include the cursor trail, so use one scene on its own. Several `custom-shader` lines run in order, so `crt-lite` can follow any scene to add CRT scanlines. The editor's **CRT scanlines** switch adds or removes it for you and keeps it last in the chain.

Older CRT variants (`aurora-bg`, `trail-aurora-crt`, `trail-flying-toasters-crt`, `trail-bokeh-crt`, `crt-bokeh-static`, `trail-starfield-crt`) are retired. On upgrade the installer rewrites them in your config (for example `trail-aurora-crt` becomes `trail-aurora` + `crt-lite`, `trail-starfield-crt` becomes `trail-starfield-dark` + `crt-lite`, `crt-bokeh-static` and `trail-bokeh-crt` become `trail-bokeh` + `crt-lite`) and deletes the retired files from `%LOCALAPPDATA%\noctty\shaders`; the backup keeps them.

### Community Ghostty shaders

Noctty runs Ghostty shaders as they are. To try the 36 shaders from [hackr-sh/ghostty-shaders](https://github.com/hackr-sh/ghostty-shaders) (galaxy, underwater, fireworks, retro-terminal, bettercrt, ...):

```powershell
pwsh -NoProfile -File .\tools\fetch-ghostty-shaders.ps1
```

That repo has no license, so its files are not part of this pack: the script downloads them from a pinned commit and saves them in `%LOCALAPPDATA%\noctty\shaders` as `ghostty-<name>.glsl`, with a header that links the source. They show up in the editor gallery without a preview image. They are full-screen effects and most of them also draw over text. `-Ref main` fetches the newest version; `.\validate-shaders.ps1 -Dir $env:LOCALAPPDATA\noctty\shaders` compile-checks them.

### Tuning

Each shader starts with a block of constants, for example in `trail-synthwave.glsl`:

```glsl
const float SCENE_OPACITY = 0.12; // overall brightness on background (0 = off)
const float GRID_SPEED = 0.55;    // forward scroll speed of the wireframe floor
const float TAIL = 0.24;          // cursor trail length in seconds
```

Scenes also have `SOFTNESS` (0 = crisp, higher = more out of focus), useful because they sit behind the text.

Edit the file in `%LOCALAPPDATA%\noctty\shaders\` and reload. Scenes are deliberately subtle; raise `SCENE_OPACITY` if you want them louder. To save power, lower `unfocused-render-fps`.

### Active setup and keys

Theme `wt-cobalt-neon`, font size 14, window 252x30 with padding 12, opacity 0.85, no decorations, block cursor with blink, quick terminal at the top (40%).

| Action | Keys |
| --- | --- |
| Settings / reload config | `Ctrl+,` / `Ctrl+Shift+,` |
| Quick terminal | `Ctrl+Backquote` |
| Toggle transparency | `Ctrl+Shift+B` |
| Toggle decorations | `Ctrl+Alt+D` |
| New tab / close tab | `Ctrl+Shift+T` / `Ctrl+W` |
| Split down / right | `Ctrl+Shift+Enter` / `Ctrl+Shift+\` |
| Fullscreen | `F11` or `Alt+Enter` |

The full list is at the bottom of `config.ghostty`.

### Profiles

The config defines ten profiles: `starship`, `oh-my-posh`, `pwsh`, `bash`, `zsh`, `fish` (WSL Ubuntu), `git-bash`, `cmd`, `nushell` and `elvish`. The `starship` and `oh-my-posh` ones start PowerShell and initialize the prompt only if the tool is installed (oh-my-posh uses the `cobalt2` theme from `$env:POSH_THEMES_PATH`). Edit the `profile-command` lines to point at your own profile scripts.

## Testing

```powershell
python -m pip install pytest
python -m pytest tests                  # or: python -m unittest discover -s tests -t .
pwsh -NoProfile -File .\validate-shaders.ps1                 # all shaders
pwsh -NoProfile -File .\validate-shaders.ps1 crt-lite.glsl   # one shader
```

`validate-shaders.ps1` needs [glslang](https://github.com/KhronosGroup/glslang) (`scoop install glslang`). It wraps each shader in the prelude Ghostty adds and compiles it as GLSL 4.30.

## Regenerating the images

Everything in `docs/` is generated:

```powershell
python -m pip install pillow
python tools/make_docs.py all            # shots, heroes, gallery, swatches
python tools/capture_editor.py appearance theme shaders all   # editor screenshots (needs a Windows desktop, ~30 s per page)
```

`tools/make_docs.py` serves the repo on a local HTTP port and drives Edge headless with SwiftShader against `tools/shader-preview/index.html`. It needs Edge (set `EDGE` for a custom path), `ffmpeg` and ImageMagick (`magick`). To try a shader live in any WebGL2 browser:

```powershell
python -m http.server 8000
# open http://localhost:8000/tools/shader-preview/index.html?shader=trail-synthwave&live=1&theme=wt-dracula
```

Query parameters: `shader`, `theme`, `t` (time in seconds), `cc` (seconds since the cursor moved), `w`/`h`, `live=1` to animate. The harness provides `iResolution`, `iTime`, `iChannel0` (a fake terminal frame), the cursor uniforms (`iCurrentCursor`, `iPreviousCursor`, `iTimeCursorChange`, colors, style, visibility) and `iBackgroundColor`. `capture_editor.py` runs the editor against a scratch config, never your real one.

## Troubleshooting

- **No shader effect**: run `noctty +validate-config` and check that the renderer is OpenGL; D3D11/WARP ignores custom shaders and background images.
- **Cursor trail never shows**: the program in the terminal may hide the real cursor. Keep `cursor-opacity = 1` and `cursor-style-blink = true` with the shipped shaders. Never set `cursor-opacity = 0` with a shader that draws the cursor (it caused full-terminal flicker in Noctty 1.3.138).
- **High GPU use**: use `crt-lite` alone (no animation, very light), lower `SCENE_OPACITY`, or lower `unfocused-render-fps`.
- **Missing icons or glyphs**: install a Nerd Font and set `font-family`.
- **Installer says Noctty not found**: pass `-NocttyCommand` with the full path to `noctty.com`.
- **Editor does not start**: `python -m pip install --user -r requirements.txt`.
- **Restore the old config**: copy `config.ghostty` back from the backup folder the installer printed (stop Noctty first if you restore themes or shaders too).
- Acrylic, Mica, background blur and native titlebar transparency are not supported by Noctty on Windows; this pack hides the titlebar instead. Font ligatures are on by default; add `font-feature = -calt` to turn them off.

## Credits

- **Flying toasters** are an homage to Berkeley Systems' *After Dark* (1989) screensaver and to Bryan Braun's [after-dark-css](https://github.com/bryanbraun/after-dark-css) (Wallpaper Engine Workshop ID 1139994774). The toaster art style belongs to its original authors; this project is not affiliated with them.
- **Cursor effects** `cursor-warp`, `cursor-sweep`, `cursor-tail`, `cursor-sonic-boom`, `cursor-ring`, `cursor-rect-boom` and `cursor-rect-ripple` come from [sahaj-b/ghostty-cursor-shaders](https://github.com/sahaj-b/ghostty-cursor-shaders) (MIT, Copyright (c) 2026 Sahaj Bhatt). The license is in `licenses/ghostty-cursor-shaders-MIT.txt`.
- **Cursor trail** is ported from [Terminal Trail](https://github.com/KOR1K1/windows-terminal-cursor-trail/blob/trail/samples/PixelShaders/CursorTrail.hlsl) (`CursorTrail.hlsl`).
- **Smooth cursor** builds on [thdxg's gist](https://gist.github.com/thdxg/e43956748b9f685492011c2e8754080d) and [chrisintheshell/ghostty-shaders](https://github.com/chrisintheshell/ghostty-shaders/blob/main/smooth_cursor_movement.glsl).
- **Themes** are Windows Terminal color schemes imported as Noctty themes. They keep their original authors' credit; thanks to everyone who published them.
- Built for [Noctty](https://github.com/amanthanvi/noctty); see its [Windows Terminal migration guide](https://github.com/amanthanvi/noctty/blob/main/docs/migrate-from-windows-terminal.md).

## License

[GPL-3.0](LICENSE).
