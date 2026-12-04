import argparse
import copy
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter
import tkinter.font as tkfont
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

try:
    import customtkinter as ctk
except ImportError:
    print("CustomTkinter is not installed. Run: python -m pip install --user -r requirements.txt")
    sys.exit(1)

from noctty_config import (
    ANSI_COLOR_NAMES,
    THEME_SPECIAL_COLORS,
    ConfigError,
    EditorModel,
    NocttyCLI,
    cycle_choice,
    list_shaders,
    normalize_hex,
    parse_theme_colors,
    read_text,
    resolve_theme_path,
    save_new_theme,
    step_number,
    theme_slug,
)

# ---------------------------------------------------------------- look & feel
BG = "#0d1117"
CARD = "#161b22"
BORDER = "#30363d"
FIELD = "#0d1117"
MUTED = "#8b949e"
TEXT = "#e6edf3"
ACCENT = "#1f6feb"
GREEN = "#238636"
RED = "#b42318"
WARN = "#d29922"
HOVER = "#21262d"

RESERVED_PROFILE_IDS = {
    "pwsh.exe", "powershell.exe", "cmd.exe", "git-bash", "wsl-default", "pwsh", "powershell", "powershell-7",
    "powershell-core", "windows-powershell", "ps", "git", "gitbash", "cmd", "command-prompt", "wsl",
    "default-wsl", "wsl-distro", "distro", "user", "ssh", "vs",
}

# one preview, rendered with the selected theme colors and font (tag cN = ANSI color N)
PREVIEW = [
    [("c2", "user"), ("", "@"), ("c6", "phosphor "), ("c4", "~/projects "), ("c5", "\ue0a0 main "), ("c3", "\u2713")],
    [("c8", "\u276f "), ("", "ls -la")],
    [("c4", "drwxr-xr-x "), ("", "noctty/   "), ("c2", "-rwxr-xr-x "), ("c2", "install.ps1")],
    [("c8", "\u276f "), ("", "git status")],
    [("c1", "error: "), ("", "sample  "), ("c3", "warning: "), ("", "sample  "), ("c2", "ok "), ("c6", "\uf015  \uf07c  \uf121  \ue0b0")],
    [("c5", "fn "), ("c4", "main"), ("", "() { "), ("c6", '"Aa Bb 0123 {}[]() => != <= -> ==="'), ("", " }")],
    [item for i in range(8) for item in ((f"b{i}", "    "), ("", " "))],
    [item for i in range(8, 16) for item in ((f"b{i}", "    "), ("", " "))],
]


def find_noctty():
    candidates = [
        Path(r"C:\Program Files\noctty\noctty.com"),
        Path(shutil.which("noctty.com") or ""),
        Path(shutil.which("noctty") or ""),
    ]
    for candidate in candidates:
        if candidate and str(candidate) not in ("", ".") and candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("Noctty was not found. Pass --noctty with the path to noctty.com.")


def default_config_path():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        raise FileNotFoundError("LOCALAPPDATA is not set.")
    return Path(local_app_data) / "noctty" / "config.ghostty"


def is_nerd_font(name):
    lowered = name.lower()
    return "nerd font" in lowered or "nerdfont" in lowered or re.search(r"\bnfm?\b", lowered) is not None


class NocttyEditorApp(ctk.CTk):
    PAGES = (
        ("appearance", "Appearance"),
        ("theme", "Theme & Palette"),
        ("effects", "Cursor & Effects"),
        ("profiles", "Profiles"),
        ("backups", "Backups"),
    )
    # keys whose change is written and reloaded right away, so the terminal previews them live
    LIVE_KEYS = (
        "font-family", "font-size", "theme", "background-opacity", "unfocused-split-opacity",
        "cursor-style", "custom-shader", "cursor-opacity", "background-image", "background-image-opacity",
        "minimum-contrast", "font-thicken", "font-thicken-strength", "faint-opacity",
    )

    def __init__(self, config_path, noctty_command, backup_keep=20):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=BG)
        self.config_path = Path(config_path)
        self.noctty_command = noctty_command
        self.cli = NocttyCLI(noctty_command)
        self.model = EditorModel(self.config_path, self.cli, keep=backup_keep)
        self.fonts = []
        self.themes = []
        self.backup_entries = []
        self.dirty = False
        self.loading = True
        self.reverting = False
        self.live_job = None
        self.live_pending = set()
        self.live_running = False
        self.live_result = None
        self.live_backed_up = False  # live previews write often; only the first one makes a recovery point
        self.baseline = {}
        self.palette_values = {}
        self.palette_baseline = {}
        self.palette_buttons = {}
        self.palette_source_path = None
        self.palette_theme = None
        self.previews = []
        self.preview_font = tkfont.Font(family="Consolas", size=12)
        self.pages = {}
        self.nav_buttons = {}
        self.profile_items = []
        self.profile_hidden = set()
        self.profile_default = ""
        self.profile_loaded = {}
        self.profile_baseline = ""
        self.profile_initial_refs = []
        self.loading_profile = False

        self.title("Noctty Config Editor")
        self.geometry("1120x800")
        self.minsize(980, 680)

        self.font_var = ctk.StringVar()
        self.font_size_var = ctk.StringVar()
        self.theme_var = ctk.StringVar()
        self.width_var = ctk.StringVar()
        self.height_var = ctk.StringVar()
        self.padding_x_var = ctk.StringVar()
        self.padding_y_var = ctk.StringVar()
        self.decoration_var = ctk.StringVar()
        self.window_theme_var = ctk.StringVar()
        self.opacity_var = ctk.IntVar()
        self.opacity_cells_var = ctk.BooleanVar(value=False)
        self.split_opacity_var = ctk.IntVar()
        self.cursor_style_var = ctk.StringVar()
        self.cursor_blink_var = ctk.BooleanVar(value=True)
        self.shader_var = ctk.StringVar()
        self.shader_animation_var = ctk.BooleanVar(value=True)
        self.cursor_opacity_var = ctk.IntVar(value=100)
        self.cursor_click_var = ctk.BooleanVar(value=True)
        self.bg_image_var = ctk.StringVar()
        self.bg_image_opacity_var = ctk.IntVar(value=100)
        self.bg_image_fit_var = ctk.StringVar()
        self.bg_image_position_var = ctk.StringVar()
        self.bg_image_repeat_var = ctk.BooleanVar(value=False)
        self.min_contrast_var = ctk.DoubleVar(value=1.0)
        self.thicken_var = ctk.BooleanVar(value=False)
        self.thicken_strength_var = ctk.IntVar(value=255)
        self.faint_opacity_var = ctk.IntVar(value=50)
        self.palette_generate_var = ctk.BooleanVar(value=False)
        self.palette_harmonious_var = ctk.BooleanVar(value=False)
        self.alpha_blending_var = ctk.StringVar()
        self.vsync_var = ctk.BooleanVar(value=True)
        self.padding_balance_var = ctk.BooleanVar(value=False)
        self.padding_color_var = ctk.StringVar()
        self.quick_position_var = ctk.StringVar()
        self.quick_size_var = ctk.StringVar()
        self.quick_animation_var = ctk.StringVar()
        self.resize_overlay_var = ctk.StringVar()
        self.resize_duration_var = ctk.StringVar()
        self.font_search_var = ctk.StringVar()
        self.nerd_only_var = ctk.BooleanVar(value=True)
        self.new_theme_var = ctk.StringVar()
        self.status_var = ctk.StringVar(value="Ready")
        self.dirty_var = ctk.StringVar(value="")
        self.profile_name_var = ctk.StringVar()
        self.profile_cwd_var = ctk.StringVar()
        self.profile_default_var = ctk.BooleanVar(value=False)
        self.profile_hidden_var = ctk.BooleanVar(value=False)

        self.build_ui()
        self.populate()
        self.load_catalog()
        self.refresh_backups()
        self.bind_traces()
        self.show_page("appearance")
        self.bind("<Control-s>", lambda event: self.apply(reload=True))
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ layout
    def build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0, fg_color=CARD, border_width=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(len(self.PAGES) + 2, weight=1)
        ctk.CTkLabel(sidebar, text="Noctty", font=("Segoe UI", 24, "bold"), text_color=TEXT).grid(
            row=0, column=0, sticky="w", padx=20, pady=(22, 0)
        )
        ctk.CTkLabel(sidebar, text="Config Editor", font=("Segoe UI", 12), text_color=MUTED).grid(
            row=1, column=0, sticky="w", padx=20, pady=(0, 18)
        )
        for row, (key, title) in enumerate(self.PAGES, start=2):
            button = ctk.CTkButton(
                sidebar, text=title, anchor="w", height=38, corner_radius=8, fg_color="transparent",
                hover_color=HOVER, text_color=TEXT, font=("Segoe UI", 13),
                command=lambda page=key: self.show_page(page),
            )
            button.grid(row=row, column=0, sticky="ew", padx=12, pady=2)
            self.nav_buttons[key] = button
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(len(self.PAGES) + 2, weight=1)
        ctk.CTkButton(
            sidebar, text="Open config file", height=32, fg_color="transparent", border_width=1,
            border_color=BORDER, hover_color=HOVER, command=self.open_config,
        ).grid(row=len(self.PAGES) + 3, column=0, sticky="ew", padx=14, pady=(0, 6))
        ctk.CTkButton(
            sidebar, text="Noctty settings", height=32, fg_color="transparent", border_width=1,
            border_color=BORDER, hover_color=HOVER, command=self.open_settings,
        ).grid(row=len(self.PAGES) + 4, column=0, sticky="ew", padx=14, pady=(0, 16))

        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=0, column=1, sticky="nsew")
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(1, weight=1)
        self.page_title = ctk.CTkLabel(content, text="", font=("Segoe UI", 22, "bold"), text_color=TEXT)
        self.page_title.grid(row=0, column=0, sticky="w", padx=24, pady=(20, 4))
        self.page_host = ctk.CTkFrame(content, fg_color="transparent")
        self.page_host.grid(row=1, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)
        for key, _title in self.PAGES:
            page = ctk.CTkScrollableFrame(self.page_host, fg_color="transparent", corner_radius=0)
            page.grid(row=0, column=0, sticky="nsew", padx=(8, 4))
            page.grid_columnconfigure(0, weight=1)
            self.pages[key] = page

        self.build_appearance(self.pages["appearance"])
        self.build_theme(self.pages["theme"])
        self.build_effects(self.pages["effects"])
        self.build_profiles(self.pages["profiles"])
        self.build_backups(self.pages["backups"])

        footer = ctk.CTkFrame(self, corner_radius=0, fg_color=CARD, height=60)
        footer.grid(row=1, column=0, columnspan=2, sticky="ew")
        footer.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(footer, textvariable=self.dirty_var, text_color=WARN, font=("Segoe UI", 12, "bold"), width=150, anchor="w").grid(
            row=0, column=0, padx=(20, 10), pady=14
        )
        ctk.CTkLabel(footer, textvariable=self.status_var, anchor="w", text_color=MUTED).grid(
            row=0, column=1, sticky="w", pady=14
        )
        ctk.CTkButton(footer, text="Discard", width=96, fg_color="transparent", border_width=1, border_color=BORDER,
                      hover_color=HOVER, command=self.discard).grid(row=0, column=2, padx=6, pady=12)
        ctk.CTkButton(footer, text="Save", width=96, fg_color=ACCENT, command=lambda: self.apply(reload=False)).grid(
            row=0, column=3, padx=6, pady=12
        )
        ctk.CTkButton(footer, text="Apply & Reload  (Ctrl+S)", width=190, fg_color=GREEN,
                      command=lambda: self.apply(reload=True)).grid(row=0, column=4, padx=(6, 20), pady=12)

    def show_page(self, key):
        for name, button in self.nav_buttons.items():
            button.configure(fg_color=ACCENT if name == key else "transparent")
        for name, page in self.pages.items():
            if name != key:
                page.grid_remove()
        self.pages[key].grid()
        if key == "backups":
            self.refresh_backups()
        self.page_title.configure(text=dict(self.PAGES)[key])

    def card(self, page, title, hint=None):
        """A titled section; returns its body frame (2-column form grid, column 1 stretches)."""
        card = ctk.CTkFrame(page, fg_color=CARD, border_width=1, border_color=BORDER, corner_radius=10)
        card.pack(fill="x", padx=14, pady=(8, 6))
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 15, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(14, 0))
        if hint:
            ctk.CTkLabel(card, text=hint, text_color=MUTED, justify="left", wraplength=760).pack(anchor="w", padx=18, pady=(2, 0))
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", padx=18, pady=(8, 14))
        body.grid_columnconfigure(1, weight=1)
        return body

    def field(self, body, row, label, widget, hint=None, keep_column=False):
        ctk.CTkLabel(body, text=label, text_color=TEXT, anchor="w", width=150).grid(row=row, column=0, sticky="w", pady=5)
        widget.grid(row=row, column=1, columnspan=1 if hint or keep_column else 2, sticky="ew", pady=5, padx=(0, 8))
        if hint:
            ctk.CTkLabel(body, text=hint, text_color=MUTED).grid(row=row, column=2, sticky="w", padx=(4, 0))
        return widget

    def entry(self, body, row, label, variable, hint=None, width=None):
        widget = ctk.CTkEntry(body, textvariable=variable, fg_color=FIELD, border_color=BORDER, **({"width": width} if width else {}))
        return self.field(body, row, label, widget, hint)

    def combo(self, body, row, label, variable, values, hint=None):
        widget = ctk.CTkComboBox(body, variable=variable, values=values, state="readonly", fg_color=FIELD, border_color=BORDER,
                                 button_color=BORDER)
        return self.field(body, row, label, widget, hint)

    def switch(self, body, row, text, variable):
        widget = ctk.CTkSwitch(body, text=text, variable=variable)
        widget.grid(row=row, column=0, columnspan=3, sticky="w", pady=6)
        return widget

    def slider(self, body, row, label, variable, low, high, steps=None, fmt=None):
        fmt = fmt or (lambda value: str(value) + "%")
        value_label = ctk.CTkLabel(body, text="", text_color=MUTED, width=48)
        widget = ctk.CTkSlider(body, from_=low, to=high, number_of_steps=steps or high - low, variable=variable)
        self.field(body, row, label, widget, keep_column=True)
        value_label.grid(row=row, column=2, sticky="e")
        variable.trace_add("write", lambda *args: value_label.configure(text=fmt(variable.get())))
        return widget

    def make_preview(self, parent, height=8):
        text = tkinter.Text(parent, height=height, relief="flat", borderwidth=0, highlightthickness=0, wrap="none",
                            padx=14, pady=10, cursor="arrow", takefocus=0, font=self.preview_font)
        # content never changes, so a theme switch only recolors tags (no relayout)
        for line in PREVIEW:
            for tag, chunk in line:
                text.insert("end", chunk, tag)
            text.insert("end", "\n")
        text.configure(state="disabled")
        self.previews.append(text)
        return text

    # ------------------------------------------------------------ pages
    def build_appearance(self, page):
        font = self.card(page, "Font", "Noctty uses one font for every profile.")
        search = ctk.CTkEntry(font, textvariable=self.font_search_var, placeholder_text="Search fonts", fg_color=FIELD, border_color=BORDER)
        self.field(font, 0, "Search", search)
        search.bind("<KeyRelease>", lambda event: self.refresh_fonts())
        nerd = ctk.CTkSwitch(font, text="Nerd Fonts only", variable=self.nerd_only_var, command=self.refresh_fonts)
        self.field(font, 1, "Filter", nerd)
        self.font_count_var = ctk.StringVar(value="0 fonts")
        ctk.CTkLabel(font, textvariable=self.font_count_var, text_color=MUTED).grid(row=1, column=2, sticky="e")
        self.font_combo = ctk.CTkComboBox(font, variable=self.font_var, values=[], command=lambda choice: None, state="readonly",
                                          fg_color=FIELD, border_color=BORDER, button_color=BORDER)
        self.field(font, 2, "Family", self.font_combo)

        size = ctk.CTkFrame(font, fg_color="transparent")
        ctk.CTkButton(size, text="\u2212", width=34, fg_color=HOVER, command=lambda: self.font_size_step(-1)).pack(side="left")
        self.font_size_entry = ctk.CTkEntry(size, textvariable=self.font_size_var, width=64, justify="center", fg_color=FIELD, border_color=BORDER)
        self.font_size_entry.pack(side="left", padx=6)
        ctk.CTkButton(size, text="+", width=34, fg_color=HOVER, command=lambda: self.font_size_step(1)).pack(side="left")
        self.field(font, 3, "Size", size)
        self.font_size_entry.bind("<Up>", lambda event: self.font_size_step(1))
        self.font_size_entry.bind("<Down>", lambda event: self.font_size_step(-1))

        preview = self.make_preview(font, height=9)
        preview.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))

        text = self.card(page, "Text rendering", "How glyphs are drawn. Applies to every profile.")
        self.slider(text, 0, "Minimum contrast", self.min_contrast_var, 1.0, 10.0, steps=90, fmt=lambda v: format(round(v, 1), ".1f"))
        self.slider(text, 1, "Faint text opacity", self.faint_opacity_var, 0, 100)
        self.switch(text, 2, "Thicker font strokes", self.thicken_var)
        self.slider(text, 3, "Stroke strength", self.thicken_strength_var, 0, 255, fmt=str)
        self.combo(text, 4, "Alpha blending", self.alpha_blending_var, ["native", "linear", "linear-corrected"],
                   "linear-corrected looks like native without fringes")

        window = self.card(page, "Window")
        size_row = ctk.CTkFrame(window, fg_color="transparent")
        ctk.CTkEntry(size_row, textvariable=self.width_var, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        ctk.CTkLabel(size_row, text="\u00d7", text_color=MUTED).pack(side="left", padx=8)
        ctk.CTkEntry(size_row, textvariable=self.height_var, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        self.field(window, 0, "Size", size_row, "columns \u00d7 rows")
        pad_row = ctk.CTkFrame(window, fg_color="transparent")
        ctk.CTkEntry(pad_row, textvariable=self.padding_x_var, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        ctk.CTkLabel(pad_row, text="\u00d7", text_color=MUTED).pack(side="left", padx=8)
        ctk.CTkEntry(pad_row, textvariable=self.padding_y_var, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        self.field(window, 1, "Padding", pad_row, "x \u00d7 y (px)")
        self.combo(window, 2, "Decorations", self.decoration_var, ["auto", "none", "client"])
        self.combo(window, 3, "Window theme", self.window_theme_var, ["auto", "system", "light", "dark", "ghostty"])

        glass = self.card(page, "Transparency", "Needs the OpenGL renderer.")
        self.slider(glass, 0, "Background opacity", self.opacity_var, 10, 100)
        self.switch(glass, 1, "Apply opacity to colored cells", self.opacity_cells_var)
        self.slider(glass, 2, "Unfocused split", self.split_opacity_var, 15, 100)

    def build_theme(self, page):
        chooser = self.card(page, "Theme")
        row = ctk.CTkFrame(chooser, fg_color="transparent")
        row.grid_columnconfigure(1, weight=1)
        ctk.CTkButton(row, text="\u25c0", width=34, fg_color=HOVER, command=lambda: self.theme_step(-1)).grid(row=0, column=0)
        self.theme_combo = ctk.CTkComboBox(row, variable=self.theme_var, values=[], command=lambda choice: None, state="readonly",
                                           fg_color=FIELD, border_color=BORDER, button_color=BORDER)
        self.theme_combo.grid(row=0, column=1, sticky="ew", padx=6)
        ctk.CTkButton(row, text="\u25b6", width=34, fg_color=HOVER, command=lambda: self.theme_step(1)).grid(row=0, column=2)
        self.field(chooser, 0, "Theme", row)
        self.make_preview(chooser, height=9).grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))

        palette = self.card(page, "Palette", "Click a swatch to change a color, then save the result as a new theme.")
        self.palette_labels = {
            "background": "Background", "foreground": "Foreground", "cursor-color": "Cursor", "cursor-text": "Cursor text",
            "selection-background": "Selection background", "selection-foreground": "Selection foreground",
        }
        for index, name in enumerate(ANSI_COLOR_NAMES):
            self.palette_labels["palette-" + str(index)] = name
        defaults = parse_theme_colors("")
        self.palette_values = dict(defaults)
        self.palette_baseline = dict(defaults)
        self.palette_info = ctk.StringVar(value="Hover a swatch")
        groups = (
            ("Special", list(THEME_SPECIAL_COLORS)),
            ("Normal", ["palette-" + str(i) for i in range(8)]),
            ("Bright", ["palette-" + str(i) for i in range(8, 16)]),
        )
        for row_index, (title, keys) in enumerate(groups):
            holder = ctk.CTkFrame(palette, fg_color="transparent")
            for key in keys:
                button = tkinter.Frame(holder, width=38, height=38, bg=defaults[key], highlightthickness=1,
                                       highlightbackground=BORDER, highlightcolor=TEXT, cursor="hand2")
                button.pack(side="left", padx=3)
                button.bind("<Button-1>", lambda event, selected=key: self.edit_palette_color(selected))
                button.bind("<Enter>", lambda event, selected=key: self.palette_info.set(self.palette_labels[selected] + "  " + self.palette_values[selected]))
                button.bind("<Leave>", lambda event: self.palette_info.set("Hover a swatch"))
                self.palette_buttons[key] = button
            self.field(palette, row_index, title, holder)
        ctk.CTkLabel(palette, textvariable=self.palette_info, text_color=MUTED).grid(row=3, column=1, sticky="w", pady=(4, 0))

        extended = self.card(page, "Extended palette", "Derive the 256-color palette from the 16 base colors, so apps using it follow the theme.")
        self.switch(extended, 0, "Generate the extended palette", self.palette_generate_var)
        self.switch(extended, 1, "Invert generated colors (light/dark friendly)", self.palette_harmonious_var)

        save = self.card(page, "Save as a new theme", "The source theme is never overwritten. New themes go to the noctty themes folder.")
        name = ctk.CTkEntry(save, textvariable=self.new_theme_var, placeholder_text="My theme", fg_color=FIELD, border_color=BORDER)
        self.field(save, 0, "Name", name)
        ctk.CTkButton(save, text="Save theme", width=130, fg_color=GREEN, command=self.save_theme_as_new).grid(row=0, column=2, padx=(4, 0))

    def build_effects(self, page):
        cursor = self.card(page, "Cursor")
        self.combo(cursor, 0, "Style", self.cursor_style_var, ["block", "bar", "underline", "block_hollow"])
        self.switch(cursor, 1, "Blink", self.cursor_blink_var)
        self.slider(cursor, 2, "Opacity", self.cursor_opacity_var, 10, 100)
        self.switch(cursor, 3, "Click in a prompt to move the cursor", self.cursor_click_var)

        shader = self.card(page, "Cursor shader", "GLSL effect drawn over the terminal. Needs OpenGL 4.3; pick none to turn it off.")
        self.shader_combo = self.combo(shader, 0, "Shader", self.shader_var, ["none"])
        self.switch(shader, 1, "Animate", self.shader_animation_var)

        image = self.card(page, "Background image", "PNG or JPEG behind the text. Needs OpenGL; large images cost video memory in every tab.")
        path_row = ctk.CTkFrame(image, fg_color="transparent")
        path_row.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(path_row, textvariable=self.bg_image_var, placeholder_text="none", fg_color=FIELD, border_color=BORDER).grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(path_row, text="Browse", width=80, fg_color=HOVER, command=self.browse_background_image).grid(row=0, column=1, padx=(6, 0))
        ctk.CTkButton(path_row, text="Clear", width=64, fg_color=HOVER, command=lambda: self.bg_image_var.set("")).grid(row=0, column=2, padx=(6, 0))
        self.field(image, 0, "Image", path_row)
        self.slider(image, 1, "Image opacity", self.bg_image_opacity_var, 0, 100)
        self.combo(image, 2, "Fit", self.bg_image_fit_var, ["contain", "cover", "stretch", "none"])
        self.combo(image, 3, "Position", self.bg_image_position_var,
                   ["center", "top-left", "top-center", "top-right", "center-left", "center-right", "bottom-left", "bottom-center", "bottom-right"])
        self.switch(image, 4, "Repeat to fill empty space", self.bg_image_repeat_var)

        quick = self.card(page, "Quick terminal")
        self.combo(quick, 0, "Position", self.quick_position_var, ["top", "bottom", "left", "right", "center"])
        self.entry(quick, 1, "Size", self.quick_size_var, "e.g. 40%")
        self.entry(quick, 2, "Animation", self.quick_animation_var, "seconds")

        overlay = self.card(page, "Resize overlay")
        self.combo(overlay, 0, "Show", self.resize_overlay_var, ["always", "after-first", "never"])
        self.entry(overlay, 1, "Duration", self.resize_duration_var, "e.g. 750ms")

        render = self.card(page, "Rendering")
        self.switch(render, 0, "VSync (off = lower input latency, may tear)", self.vsync_var)
        self.switch(render, 1, "Balance the padding on all four edges", self.padding_balance_var)
        self.combo(render, 2, "Padding color", self.padding_color_var, ["background", "extend", "extend-always"])

    def build_profiles(self, page):
        note = ctk.CTkFrame(page, fg_color="transparent")
        note.pack(fill="x", padx=14, pady=(0, 4))
        ctk.CTkLabel(
            note, justify="left", wraplength=800, text_color=MUTED,
            text=("Noctty has no per-profile font or theme (unlike Windows Terminal): those are global. "
                  "Here you manage what Noctty does support per profile: name, command, start folder, environment, "
                  "order, hidden and default."),
        ).pack(anchor="w", padx=4)

        wrap = ctk.CTkFrame(page, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=14, pady=6)
        wrap.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(wrap, fg_color=CARD, border_width=1, border_color=BORDER, corner_radius=10, width=330)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        left.grid_propagate(False)
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)
        self.profile_list = tkinter.Listbox(
            left, bg=CARD, fg=TEXT, selectbackground=ACCENT, selectforeground="white", borderwidth=0, highlightthickness=0,
            activestyle="none", exportselection=False, font=("Segoe UI", 11), height=16,
        )
        self.profile_list.grid(row=0, column=0, sticky="nsew", padx=10, pady=(12, 6))
        self.profile_list.bind("<<ListboxSelect>>", lambda event: self.profile_selected())
        buttons = ctk.CTkFrame(left, fg_color="transparent")
        buttons.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 12))
        for column, (text, command) in enumerate((
            ("Add", self.profile_add), ("Copy", self.profile_duplicate), ("Remove", self.profile_remove),
            ("\u25b2", lambda: self.profile_move(-1)), ("\u25bc", lambda: self.profile_move(1)),
        )):
            ctk.CTkButton(buttons, text=text, width=44 if column < 3 else 30, height=28, fg_color=HOVER, command=command).grid(
                row=0, column=column, padx=2
            )

        holder = ctk.CTkFrame(wrap, fg_color="transparent")
        holder.grid(row=0, column=1, sticky="nsew")
        right = self.card(holder, "Profile")
        self.profile_ref_var = ctk.StringVar()
        ctk.CTkLabel(right, textvariable=self.profile_ref_var, text_color=MUTED).grid(row=0, column=1, sticky="w")
        self.profile_name_entry = self.entry(right, 1, "Name", self.profile_name_var, "shown in the picker")
        self.profile_command_entry = ctk.CTkTextbox(right, height=84, wrap="word", fg_color=FIELD, border_width=1, border_color=BORDER)
        self.field(right, 2, "Command", self.profile_command_entry)
        self.profile_command_entry.bind("<KeyRelease>", lambda event: self.profile_form_changed())
        self.profile_cwd_entry = self.entry(right, 3, "Start folder", self.profile_cwd_var, "blank = home")
        self.profile_env_box = ctk.CTkTextbox(right, height=90, fg_color=FIELD, border_width=1, border_color=BORDER)
        self.field(right, 4, "Environment", self.profile_env_box, "KEY=VALUE per line")
        self.profile_env_box.bind("<KeyRelease>", lambda event: self.profile_form_changed())
        self.profile_default_switch = ctk.CTkSwitch(right, text="Default profile (new tabs and windows)", variable=self.profile_default_var)
        self.profile_default_switch.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 4))
        self.profile_hidden_switch = ctk.CTkSwitch(right, text="Hide from the picker", variable=self.profile_hidden_var)
        self.profile_hidden_switch.grid(row=6, column=0, columnspan=3, sticky="w", pady=4)

    def build_backups(self, page):
        body = self.card(page, "Recovery points", "Every apply, save and restore keeps a copy of the previous config. The newest 20 are kept; live previews only make one per session.")
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        self.backup_list = tkinter.Listbox(
            body, bg=FIELD, fg=TEXT, selectbackground=ACCENT, selectforeground="white", borderwidth=0, highlightthickness=1,
            highlightbackground=BORDER, activestyle="none", exportselection=False, font=("Segoe UI", 10), width=36, height=16,
        )
        self.backup_list.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        self.backup_list.bind("<<ListboxSelect>>", lambda event: self.show_backup_details())
        self.backup_details = ctk.CTkTextbox(body, height=300, fg_color=FIELD, border_width=1, border_color=BORDER,
                                              font=("Consolas", 12))
        self.backup_details.grid(row=0, column=1, sticky="nsew")
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.grid(row=1, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ctk.CTkButton(buttons, text="Refresh", width=90, fg_color=HOVER, command=self.refresh_backups).pack(side="left", padx=6)
        ctk.CTkButton(buttons, text="Restore selected", width=150, fg_color=RED, command=self.restore_backup).pack(side="left")

    # ------------------------------------------------------------ variable wiring
    def bind_traces(self):
        keyed = (
            (self.font_var, "font-family"), (self.font_size_var, "font-size"), (self.theme_var, "theme"),
            (self.opacity_var, "background-opacity"), (self.split_opacity_var, "unfocused-split-opacity"),
            (self.cursor_style_var, "cursor-style"), (self.shader_var, "custom-shader"),
            (self.width_var, None), (self.height_var, None), (self.padding_x_var, None), (self.padding_y_var, None),
            (self.decoration_var, None), (self.window_theme_var, None), (self.opacity_cells_var, None),
            (self.cursor_blink_var, None), (self.shader_animation_var, None), (self.quick_position_var, None),
            (self.quick_size_var, None), (self.quick_animation_var, None), (self.resize_overlay_var, None),
            (self.resize_duration_var, None),
            (self.cursor_opacity_var, "cursor-opacity"), (self.cursor_click_var, None),
            (self.bg_image_var, "background-image"), (self.bg_image_opacity_var, "background-image-opacity"),
            (self.bg_image_fit_var, None), (self.bg_image_position_var, None), (self.bg_image_repeat_var, None),
            (self.min_contrast_var, "minimum-contrast"), (self.thicken_var, "font-thicken"),
            (self.thicken_strength_var, "font-thicken-strength"), (self.faint_opacity_var, "faint-opacity"),
            (self.palette_generate_var, None), (self.palette_harmonious_var, None), (self.alpha_blending_var, None),
            (self.vsync_var, None), (self.padding_balance_var, None), (self.padding_color_var, None),
        )
        for variable, key in keyed:
            variable.trace_add("write", lambda *args, key=key: self.on_change(key))
        for variable in (self.profile_name_var, self.profile_cwd_var,
                         self.profile_default_var, self.profile_hidden_var):
            variable.trace_add("write", lambda *args: self.profile_form_changed())
        self.bind_arrow_navigation(self.font_combo, self.font_step)
        self.bind_arrow_navigation(self.theme_combo, self.theme_step)

    def bind_arrow_navigation(self, combo, step):
        for widget in (combo, *combo.winfo_children()):
            if widget.winfo_class() != "Menu":
                widget.bind("<Up>", lambda event: step(-1))
                widget.bind("<Down>", lambda event: step(1))

    def on_change(self, key):
        if self.loading or self.reverting:
            return
        if key == "theme" and not self.theme_var_changed():
            return
        if key in ("font-family", "font-size"):
            self.update_preview_font()
        if key in self.LIVE_KEYS:
            self.schedule_live_apply(key)
        self.refresh_dirty_state()

    def live_getter(self, key):
        return {
            "font-family": lambda: self.font_var.get().strip(),
            "font-size": lambda: self.integer(self.font_size_var, "Font size", 6, 72),
            "theme": lambda: self.theme_var.get().strip(),
            "background-opacity": lambda: round(self.opacity_var.get() / 100, 2),
            "unfocused-split-opacity": lambda: round(self.split_opacity_var.get() / 100, 2),
            "cursor-style": lambda: self.cursor_style_var.get(),
            "custom-shader": self.shader_value,
            "cursor-opacity": lambda: round(self.cursor_opacity_var.get() / 100, 2),
            "background-image": lambda: self.bg_image_var.get().strip() or None,
            "background-image-opacity": lambda: round(self.bg_image_opacity_var.get() / 100, 2),
            "minimum-contrast": lambda: format(round(self.min_contrast_var.get(), 1), "g"),
            "font-thicken": lambda: "true" if self.thicken_var.get() else "false",
            "font-thicken-strength": lambda: self.thicken_strength_var.get(),
            "faint-opacity": lambda: round(self.faint_opacity_var.get() / 100, 2),
        }[key]

    def schedule_live_apply(self, key):
        self.live_pending.add(key)
        if self.live_job is not None:
            self.after_cancel(self.live_job)
        self.live_job = self.after(150, self.apply_live_settings)

    def apply_live_settings(self):
        self.live_job = None
        if self.live_running:  # one write at a time; try again when it finishes
            self.live_job = self.after(150, self.apply_live_settings)
            return
        pending, self.live_pending = self.live_pending, set()
        updates = {}
        for key in pending:
            try:
                updates[key] = self.live_getter(key)()
            except ValueError:
                pass  # half-typed number: wait for a valid one
        if not updates:
            return
        if self.model.external_changed():
            self.status_var.set("Live preview paused: the config changed outside this editor")
            return
        # validate + write + reload spawn two noctty processes (~0.7 s): keep them off the UI thread
        self.live_running = True
        self.live_result = None
        self.status_var.set("Applying " + ", ".join(sorted(updates)) + "...")
        threading.Thread(target=self.live_worker, args=(updates, not self.live_backed_up), daemon=True).start()
        self.after(60, self.poll_live)

    def live_worker(self, updates, backup):
        try:
            self.live_result = (updates, self.model.apply(updates, reload=True, backup=backup), None)
        except (ConfigError, ValueError, OSError, subprocess.SubprocessError) as error:
            self.live_result = (updates, None, error)

    def poll_live(self):
        if self.live_result is None:
            self.after(60, self.poll_live)
            return
        updates, result, error = self.live_result
        self.live_result = None
        self.live_running = False
        if error:
            self.status_var.set("Live preview failed")
            messagebox.showerror("Live preview", str(error))
            return
        self.live_backed_up = True
        self.baseline.update(updates)
        self.refresh_dirty_state()
        reloaded = result["reload"].returncode == 0
        self.status_var.set("Applied: " + ", ".join(sorted(updates)) if reloaded else "Saved, but Noctty did not reload")

    def settle_live(self):
        """Wait for a background live write before anything else touches the config file."""
        while self.live_running:
            self.update()
            time.sleep(0.02)

    # ------------------------------------------------------------ fonts & previews
    def load_catalog(self):
        # `noctty +list-fonts` takes ~18 s on a cold cache: run it off the UI thread
        self.catalog = {}
        self.status_var.set("Loading fonts and themes...")
        threading.Thread(target=self.catalog_worker, daemon=True).start()
        self.after(150, self.poll_catalog)

    def catalog_worker(self):
        for name, load in (("fonts", self.cli.list_fonts), ("themes", self.cli.list_themes)):
            try:
                self.catalog[name] = load()
            except (ConfigError, OSError, subprocess.SubprocessError) as error:
                self.catalog[name + "_error"] = str(error) or type(error).__name__
        self.catalog["done"] = True

    def poll_catalog(self):
        if not self.catalog.get("done"):
            self.after(150, self.poll_catalog)
            return
        self.fonts = self.catalog.get("fonts", [])
        self.themes = self.catalog.get("themes", [])
        self.refresh_fonts()
        self.theme_combo.configure(values=self.themes)
        errors = [self.catalog[key] for key in ("fonts_error", "themes_error") if key in self.catalog]
        if errors:
            messagebox.showerror("Fonts and themes", "\n".join(errors))
        self.status_var.set("Ready")

    def refresh_fonts(self):
        search = self.font_search_var.get().strip().lower()
        fonts = [font for font in self.fonts if (not self.nerd_only_var.get() or is_nerd_font(font))]
        if search:
            fonts = [font for font in fonts if search in font.lower()]
        current = self.font_var.get()
        if current and current not in fonts:
            fonts = [current] + fonts
        self.font_combo.configure(values=fonts)
        self.font_count_var.set(str(len(fonts)) + " fonts")

    def update_preview_font(self):
        try:
            size = max(8, min(26, int(self.font_size_var.get())))
        except ValueError:
            return
        self.preview_font.configure(family=self.font_var.get() or "Consolas", size=size)

    def render_previews(self):
        colors = self.palette_values
        for text in self.previews:
            text.configure(bg=colors["background"], fg=colors["foreground"], insertbackground=colors["cursor-color"],
                           selectbackground=colors["selection-background"], selectforeground=colors["selection-foreground"])
            for index in range(16):
                color = colors["palette-" + str(index)]
                text.tag_configure("c" + str(index), foreground=color)
                text.tag_configure("b" + str(index), background=color)

    def font_step(self, direction):
        values = list(self.font_combo.cget("values"))
        if values:
            self.font_var.set(cycle_choice(values, self.font_var.get(), direction))
        return "break"

    def font_size_step(self, direction):
        self.font_size_var.set(str(step_number(self.font_size_var.get(), direction, 6, 72)))
        return "break"

    # ------------------------------------------------------------ theme & palette
    def theme_var_changed(self):
        """True when the new theme should go on to apply; asks first if palette edits would be lost."""
        name = self.theme_var.get().strip()
        if name == self.palette_theme:
            return False
        if self.palette_has_changes() and not messagebox.askyesno("Unsaved palette", "Discard palette edits and switch themes?"):
            self.reverting = True
            self.theme_var.set(self.palette_theme or name)
            self.reverting = False
            return False
        self.load_palette()
        return True

    def theme_step(self, direction):
        values = list(self.theme_combo.cget("values"))
        if values:
            self.theme_var.set(cycle_choice(values, self.theme_var.get(), direction))
        return "break"

    def load_palette(self):
        theme_name = self.theme_var.get().strip()
        if not theme_name:
            return
        try:
            source = resolve_theme_path(theme_name, self.config_path, self.noctty_command)
            colors = parse_theme_colors(read_text(source))
            self.palette_source_path = source
        except (OSError, ValueError):
            colors = parse_theme_colors("")
            self.palette_source_path = None
            self.status_var.set("Palette source unavailable; showing defaults")
        self.palette_theme = theme_name
        self.palette_values = colors
        self.palette_baseline = dict(colors)
        self.update_palette_buttons()

    def update_palette_buttons(self):
        for key, swatch in self.palette_buttons.items():
            color = self.palette_values.get(key, "#000000")
            if swatch.cget("bg") != color:  # plain tk frames: recoloring is instant, unlike CTkButton redraws
                swatch.configure(bg=color)
        self.render_previews()

    def edit_palette_color(self, key):
        current = self.palette_values.get(key, "#000000")
        selected = colorchooser.askcolor(color=current, title="Choose " + self.palette_labels[key] + " color")
        if not selected[1]:
            return
        self.palette_values[key] = normalize_hex(selected[1], current)
        self.update_palette_buttons()
        self.status_var.set("Palette changed; save it as a new theme to keep it")
        self.refresh_dirty_state()

    def palette_has_changes(self):
        return self.palette_values != self.palette_baseline

    def save_theme_as_new(self):
        self.settle_live()
        if self.live_job is not None:
            self.after_cancel(self.live_job)
            self.live_job = None
        if not self.palette_source_path:
            messagebox.showerror("Save theme", "The current theme has no readable source file.")
            return
        try:
            slug = theme_slug(self.new_theme_var.get())
        except ValueError as error:
            messagebox.showerror("Save theme", str(error))
            return
        resolution = self.resolve_external_change()
        if resolution in ("cancel", "disk"):
            return
        created_path = None
        try:
            created_path, slug = save_new_theme(self.palette_source_path, self.palette_values, slug, self.config_path.parent / "themes")
            self.status_var.set("Validating new theme...")
            result = self.model.apply({"theme": slug}, overwrite_external=resolution == "keep", reload=True)
        except (ConfigError, OSError, ValueError) as error:
            if created_path:
                created_path.unlink(missing_ok=True)
            self.status_var.set("Theme save failed")
            messagebox.showerror("Save theme", str(error))
            return
        try:
            self.themes = self.cli.list_themes()
            self.theme_combo.configure(values=self.themes)
        except ConfigError as error:
            messagebox.showwarning("Theme list", str(error))
        self.reverting = True
        self.theme_var.set(slug)
        self.reverting = False
        self.baseline["theme"] = slug
        self.new_theme_var.set("")
        self.load_palette()
        self.refresh_dirty_state()
        self.refresh_backups()
        if result["reload"].returncode != 0:
            self.status_var.set("Theme saved; Noctty reload failed")
            messagebox.showwarning("Theme saved", "The theme was saved, but Noctty did not reload it.")
        else:
            self.status_var.set("Theme saved: " + slug)

    # ------------------------------------------------------------ shader
    def shader_dir(self):
        return self.config_path.parent / "shaders"

    def shader_value(self):
        name = self.shader_var.get()
        if name in ("", "none"):
            return None
        local = self.shader_dir() / name
        return str(local) if local.is_file() else name  # anything else is an external path from the config

    def shader_name(self, value):
        if not value:
            return "none"
        path = Path(value)
        # a path into any "shaders" folder that has a same-named file in ours is one of our shaders
        return path.name if path.parent.name.lower() == "shaders" and (self.shader_dir() / path.name).is_file() else value

    # ------------------------------------------------------------ load / collect / apply
    def populate(self):
        if self.live_job is not None:
            self.after_cancel(self.live_job)
            self.live_job = None
        self.live_pending = set()
        self.loading = True
        config = self.model.config
        self.font_var.set(config.get("font-family", "FantasqueSansM Nerd Font"))
        self.font_size_var.set(config.get("font-size", "14"))
        self.theme_var.set(config.get("theme", "wt-cobalt-neon"))
        self.width_var.set(config.get("window-width", "120"))
        self.height_var.set(config.get("window-height", "40"))
        self.padding_x_var.set(config.get("window-padding-x", "12"))
        self.padding_y_var.set(config.get("window-padding-y", "12"))
        self.decoration_var.set(config.get("window-decoration", "auto"))
        self.window_theme_var.set(config.get("window-theme", "auto"))
        self.opacity_var.set(self.percent(config.get("background-opacity", "1"), 100))
        self.opacity_cells_var.set(config.get("background-opacity-cells", "false") == "true")
        self.split_opacity_var.set(self.percent(config.get("unfocused-split-opacity", "1"), 100))
        self.cursor_style_var.set(config.get("cursor-style", "block"))
        self.cursor_blink_var.set(config.get("cursor-style-blink", "true") == "true")
        shader = self.shader_name(config.get("custom-shader", ""))
        shaders = ["none"] + [path.name for path in list_shaders(self.config_path)]
        if shader not in shaders:
            shaders.append(shader)
        self.shader_combo.configure(values=shaders)
        self.shader_var.set(shader)
        self.shader_animation_var.set(config.get("custom-shader-animation", "false") == "true")
        self.cursor_opacity_var.set(self.percent(config.get("cursor-opacity", "1"), 100))
        self.cursor_click_var.set(config.get("cursor-click-to-move", "true") == "true")
        self.bg_image_var.set(config.get("background-image", ""))
        self.bg_image_opacity_var.set(self.percent(config.get("background-image-opacity", "1"), 100))
        self.bg_image_fit_var.set(config.get("background-image-fit", "contain"))
        self.bg_image_position_var.set(config.get("background-image-position", "center"))
        self.bg_image_repeat_var.set(config.get("background-image-repeat", "false") == "true")
        try:
            self.min_contrast_var.set(float(config.get("minimum-contrast", "1")))
        except ValueError:
            self.min_contrast_var.set(1.0)
        self.thicken_var.set(config.get("font-thicken", "false") == "true")
        self.thicken_strength_var.set(self.integer_or(config.get("font-thicken-strength", "255"), 255))
        self.faint_opacity_var.set(self.percent(config.get("faint-opacity", "0.5"), 50))
        self.palette_generate_var.set(config.get("palette-generate", "false") == "true")
        self.palette_harmonious_var.set(config.get("palette-harmonious", "false") == "true")
        self.alpha_blending_var.set(config.get("alpha-blending", "linear-corrected"))
        self.vsync_var.set(config.get("window-vsync", "true") == "true")
        self.padding_balance_var.set(config.get("window-padding-balance", "false") == "true")
        self.padding_color_var.set(config.get("window-padding-color", "background"))
        self.quick_position_var.set(config.get("quick-terminal-position", "top"))
        self.quick_size_var.set(config.get("quick-terminal-size", "40%"))
        self.quick_animation_var.set(config.get("quick-terminal-animation-duration", "0.2"))
        self.resize_overlay_var.set(config.get("resize-overlay", "after-first"))
        self.resize_duration_var.set(config.get("resize-overlay-duration", "750ms"))
        self.refresh_fonts()
        self.update_preview_font()
        self.load_palette()
        self.load_profiles()
        self.baseline = self.collect_updates()
        self.profile_baseline = self.profile_snapshot()
        self.loading = False
        self.refresh_dirty_state()
        self.status_var.set("Ready")

    @staticmethod
    def integer_or(value, default):
        try:
            return int(value)
        except ValueError:
            return default

    def browse_background_image(self):
        chosen = filedialog.askopenfilename(title="Background image", filetypes=[("PNG or JPEG", "*.png *.jpg *.jpeg")])
        if chosen:
            self.bg_image_var.set(str(Path(chosen)))

    @staticmethod
    def percent(value, default):
        try:
            number = float(value)
            if number <= 1:
                number *= 100
            return max(0, min(100, round(number)))
        except ValueError:
            return default

    def integer(self, variable, label, minimum, maximum):
        try:
            value = int(variable.get())
        except (ValueError, tkinter.TclError):
            raise ValueError(label + " must be a whole number.")
        if value < minimum or value > maximum:
            raise ValueError(label + " must be between " + str(minimum) + " and " + str(maximum) + ".")
        return value

    def collect_updates(self):
        if not self.font_var.get().strip():
            raise ValueError("Choose a font family.")
        if not self.theme_var.get().strip():
            raise ValueError("Choose a theme.")
        return {
            "font-family": self.font_var.get().strip(),
            "font-size": self.integer(self.font_size_var, "Font size", 6, 72),
            "theme": self.theme_var.get().strip(),
            "window-width": self.integer(self.width_var, "Window columns", 20, 500),
            "window-height": self.integer(self.height_var, "Window rows", 5, 200),
            "window-padding-x": self.integer(self.padding_x_var, "Padding X", 0, 100),
            "window-padding-y": self.integer(self.padding_y_var, "Padding Y", 0, 100),
            "window-decoration": self.decoration_var.get(),
            "window-theme": self.window_theme_var.get(),
            "background-opacity": round(self.opacity_var.get() / 100, 2),
            "background-opacity-cells": "true" if self.opacity_cells_var.get() else "false",
            "unfocused-split-opacity": round(self.split_opacity_var.get() / 100, 2),
            "cursor-style": self.cursor_style_var.get(),
            "cursor-style-blink": "true" if self.cursor_blink_var.get() else "false",
            "custom-shader": self.shader_value(),
            "custom-shader-animation": "true" if self.shader_animation_var.get() else "false",
            "cursor-opacity": round(self.cursor_opacity_var.get() / 100, 2),
            "cursor-click-to-move": "true" if self.cursor_click_var.get() else "false",
            "background-image": self.bg_image_var.get().strip() or None,
            "background-image-opacity": round(self.bg_image_opacity_var.get() / 100, 2),
            "background-image-fit": self.bg_image_fit_var.get(),
            "background-image-position": self.bg_image_position_var.get(),
            "background-image-repeat": "true" if self.bg_image_repeat_var.get() else "false",
            "minimum-contrast": format(round(self.min_contrast_var.get(), 1), "g"),
            "font-thicken": "true" if self.thicken_var.get() else "false",
            "font-thicken-strength": self.thicken_strength_var.get(),
            "faint-opacity": round(self.faint_opacity_var.get() / 100, 2),
            "alpha-blending": self.alpha_blending_var.get(),
            "window-vsync": "true" if self.vsync_var.get() else "false",
            "window-padding-balance": "true" if self.padding_balance_var.get() else "false",
            "window-padding-color": self.padding_color_var.get(),
            "palette-generate": "true" if self.palette_generate_var.get() else "false",
            "palette-harmonious": "true" if self.palette_harmonious_var.get() else "false",
            "quick-terminal-position": self.quick_position_var.get(),
            "quick-terminal-size": self.quick_size_var.get().strip(),
            "quick-terminal-animation-duration": self.quick_animation_var.get().strip(),
            "resize-overlay": self.resize_overlay_var.get(),
            "resize-overlay-duration": self.resize_duration_var.get().strip(),
        }

    def refresh_dirty_state(self):
        try:
            self.dirty = (
                self.collect_updates() != self.baseline
                or self.palette_has_changes()
                or json.dumps(self.profile_snapshot(), sort_keys=True) != json.dumps(self.profile_baseline, sort_keys=True)
            )
        except ValueError:
            self.dirty = True
        self.dirty_var.set("\u25cf Unsaved changes" if self.dirty else "")

    def resolve_external_change(self):
        if not self.model.external_changed():
            return "none"
        answer = messagebox.askyesnocancel(
            "External config change",
            "The config changed outside this editor.\n\nKeep the GUI draft and overwrite disk?\n(No = load the disk version)",
        )
        if answer is None:
            return "cancel"
        if answer:
            return "keep"
        self.model.reload()
        self.populate()
        self.status_var.set("Loaded config from disk")
        return "disk"

    def apply(self, reload=True):
        self.settle_live()
        if self.live_job is not None:
            self.after_cancel(self.live_job)
            self.live_job = None
        try:
            updates = self.collect_updates()
            profile_state = self.profile_state()
            resolution = self.resolve_external_change()
            if resolution in ("cancel", "disk"):
                return
            self.status_var.set("Validating and writing config...")
            self.update_idletasks()
            result = self.model.apply(updates, overwrite_external=resolution == "keep", reload=reload, profile_state=profile_state)
            self.baseline = updates
            selected = self.selected_ref()
            self.loading = True
            self.load_profiles(selected)
            self.loading = False
            self.profile_baseline = self.profile_snapshot()
            self.refresh_dirty_state()
            self.refresh_backups()
            if reload and result["reload"].returncode != 0:
                self.status_var.set("Saved; Noctty reload failed")
                messagebox.showwarning("Saved without reload", "The config was saved, but Noctty did not reload it.\nOpen Noctty and press Ctrl+Shift+,.")
            else:
                self.status_var.set("Applied" if reload else "Saved")
        except (ConfigError, ValueError, OSError) as error:
            self.status_var.set("Error")
            messagebox.showerror("Noctty Config Editor", str(error))

    def discard(self):
        self.settle_live()
        self.refresh_dirty_state()
        if self.dirty and not messagebox.askyesno("Discard changes", "Discard the GUI draft and reload from disk?"):
            return
        try:
            self.model.reload()
            self.populate()
            self.status_var.set("Loaded config from disk")
        except OSError as error:
            messagebox.showerror("Discard", str(error))

    # ------------------------------------------------------------ profiles
    def load_profiles(self, select=None):
        config = self.model.config
        profiles = {profile["id"]: copy.deepcopy(profile) for profile in config.profiles()}
        self.profile_loaded = config.profile_lists()
        refs = list(self.profile_loaded["order"])
        for pid in profiles:
            if "user:" + pid not in refs:
                refs.append("user:" + pid)
        self.profile_initial_refs = list(refs)
        self.profile_items = []
        for ref in refs:
            pid = ref[5:] if ref.startswith("user:") else None
            self.profile_items.append({"ref": ref, "profile": profiles.get(pid)})
        self.profile_hidden = set(self.profile_loaded["hidden"])
        self.profile_default = self.profile_loaded["default"]
        self.refresh_profile_list(select or (self.profile_items[0]["ref"] if self.profile_items else None))

    def profile_label(self, item):
        profile = item["profile"]
        text = (profile["name"] or profile["id"]) if profile else item["ref"] + "  (detected)"
        flags = ("  [default]" if item["ref"] == self.profile_default else "") + ("  [hidden]" if item["ref"] in self.profile_hidden else "")
        return text + flags

    def refresh_profile_list(self, select=None):
        self.profile_list.delete(0, "end")
        for item in self.profile_items:
            self.profile_list.insert("end", self.profile_label(item))
        refs = [item["ref"] for item in self.profile_items]
        index = refs.index(select) if select in refs else (0 if refs else None)
        if index is not None:
            self.profile_list.selection_set(index)
            self.profile_list.see(index)
        self.profile_selected()

    def selected_index(self):
        selection = self.profile_list.curselection()
        return selection[0] if selection else None

    def selected_item(self):
        index = self.selected_index()
        return self.profile_items[index] if index is not None else None

    def selected_ref(self):
        item = self.selected_item()
        return item["ref"] if item else None

    def profile_selected(self):
        item = self.selected_item()
        self.loading_profile = True
        profile = item["profile"] if item else None
        self.profile_ref_var.set(item["ref"] if item else "")
        self.profile_name_var.set(profile["name"] if profile else "")
        self.profile_cwd_var.set(profile["cwd"] if profile else "")
        for box, value in ((self.profile_command_entry, profile["command"] if profile else ""),
                           (self.profile_env_box, "\n".join(profile["env"]) if profile else "")):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", value)
        self.profile_default_var.set(bool(item) and item["ref"] == self.profile_default)
        self.profile_hidden_var.set(bool(item) and item["ref"] in self.profile_hidden)
        editable = "normal" if profile else "disabled"
        for widget in (self.profile_name_entry, self.profile_command_entry, self.profile_cwd_entry, self.profile_env_box):
            widget.configure(state=editable)
        toggles = "normal" if item else "disabled"
        self.profile_default_switch.configure(state=toggles)
        self.profile_hidden_switch.configure(state=toggles)
        self.loading_profile = False

    def profile_form_changed(self):
        if self.loading or self.loading_profile:
            return
        item = self.selected_item()
        if not item:
            return
        profile = item["profile"]
        if profile:
            profile["name"] = self.profile_name_var.get().strip()
            profile["command"] = " ".join(self.profile_command_entry.get("1.0", "end").split("\n")).strip()
            profile["cwd"] = self.profile_cwd_var.get().strip()
            profile["env"] = [line.strip() for line in self.profile_env_box.get("1.0", "end").splitlines() if line.strip()]
        ref = item["ref"]
        if self.profile_default_var.get():
            self.profile_default = ref
        elif self.profile_default == ref:
            self.profile_default = ""
        (self.profile_hidden.add if self.profile_hidden_var.get() else self.profile_hidden.discard)(ref)
        self.update_profile_labels()
        self.refresh_dirty_state()

    def update_profile_labels(self):
        selected = self.selected_index()
        for index, item in enumerate(self.profile_items):
            label = self.profile_label(item)
            if self.profile_list.get(index) != label:
                self.profile_list.delete(index)
                self.profile_list.insert(index, label)
        if selected is not None:
            self.profile_list.selection_set(selected)

    def profile_state(self):
        """Keyword arguments for noctty_config.apply_profiles, or an error if a profile is incomplete."""
        profiles = [item["profile"] for item in self.profile_items if item["profile"]]
        for profile in profiles:
            if not profile["command"]:
                raise ValueError("Profile '" + (profile["name"] or profile["id"]) + "' needs a command.")
        refs = [item["ref"] for item in self.profile_items]
        shown = set(refs)
        hidden = [ref for ref in self.profile_loaded["hidden"] if ref not in shown or ref in self.profile_hidden]
        hidden += [ref for ref in refs if ref in self.profile_hidden and ref not in hidden]
        default = self.profile_default
        if default.startswith("user:") and default not in shown:
            default = ""
        return {
            "profiles": copy.deepcopy(profiles),
            "order": self.profile_loaded["order"] if refs == self.profile_initial_refs else refs,
            "hidden": hidden,
            "default": default,
        }

    def profile_snapshot(self):
        try:
            return self.profile_state()
        except ValueError:
            return {"invalid": True}

    def profile_add(self):
        dialog = ctk.CTkInputDialog(text="Profile name:", title="New profile")
        name = (dialog.get_input() or "").strip()
        if not name:
            return
        profile = {"id": self.unique_profile_id(name), "command": "pwsh.exe", "name": name, "cwd": "%USERPROFILE%", "env": []}
        self.insert_profile(profile)

    def profile_duplicate(self):
        item = self.selected_item()
        if not item or not item["profile"]:
            return
        profile = copy.deepcopy(item["profile"])
        profile["name"] = (profile["name"] or profile["id"]) + " copy"
        profile["id"] = self.unique_profile_id(profile["id"] + "-copy")
        self.insert_profile(profile)

    def insert_profile(self, profile):
        index = self.selected_index()
        position = len(self.profile_items) if index is None else index + 1
        self.profile_items.insert(position, {"ref": "user:" + profile["id"], "profile": profile})
        self.refresh_profile_list("user:" + profile["id"])
        self.refresh_dirty_state()

    def unique_profile_id(self, name):
        base = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "profile"
        used = {item["profile"]["id"] for item in self.profile_items if item["profile"]}
        candidate, number = base, 2
        while candidate in used or candidate in RESERVED_PROFILE_IDS:
            candidate = base + "-" + str(number)
            number += 1
        return candidate

    def profile_remove(self):
        item = self.selected_item()
        index = self.selected_index()
        if not item or not item["profile"]:
            messagebox.showinfo("Remove profile", "Only profiles defined in your config can be removed. Hide detected ones instead.")
            return
        if not messagebox.askyesno("Remove profile", "Remove '" + (item["profile"]["name"] or item["profile"]["id"]) + "'?"):
            return
        del self.profile_items[index]
        self.profile_hidden.discard(item["ref"])
        self.profile_loaded["hidden"] = [ref for ref in self.profile_loaded["hidden"] if ref != item["ref"]]
        if self.profile_default == item["ref"]:
            self.profile_default = ""
        neighbour = self.profile_items[min(index, len(self.profile_items) - 1)]["ref"] if self.profile_items else None
        self.refresh_profile_list(neighbour)
        self.refresh_dirty_state()

    def profile_move(self, direction):
        index = self.selected_index()
        if index is None or not 0 <= index + direction < len(self.profile_items):
            return
        items = self.profile_items
        items[index], items[index + direction] = items[index + direction], items[index]
        self.refresh_profile_list(items[index + direction]["ref"])
        self.refresh_dirty_state()

    # ------------------------------------------------------------ backups
    def refresh_backups(self):
        self.backup_entries = self.model.backups.list()
        self.backup_list.delete(0, "end")
        for entry in self.backup_entries:
            when = str(entry["created"]).replace("T", " ")[:19]
            keys = ", ".join(entry["changed_keys"][:3]) + (" \u2026" if len(entry["changed_keys"]) > 3 else "")
            self.backup_list.insert("end", when + "   " + (keys or "no key changes"))
        if self.backup_entries:
            self.backup_list.selection_set(0)
            self.show_backup_details()
        else:
            self.set_backup_text("No backups yet. Apply or save a change to create one.")

    def selected_backup(self):
        selection = self.backup_list.curselection()
        return self.backup_entries[selection[0]] if selection else None

    def show_backup_details(self):
        entry = self.selected_backup()
        if not entry:
            return
        try:
            old = read_text(self.config_path).splitlines() if self.config_path.exists() else []
            new = read_text(entry["path"]).splitlines()
        except OSError as error:
            self.set_backup_text(str(error))
            return
        diff = list(difflib.unified_diff(old, new, "current config", "this backup", lineterm="", n=1))
        header = "Changed keys: " + (", ".join(entry["changed_keys"]) or "unknown") + "\n\nRestoring this backup would change:\n\n"
        self.set_backup_text(header + ("\n".join(diff[:300]) if diff else "(identical to the current config)"))

    def set_backup_text(self, text):
        self.backup_details.configure(state="normal")
        self.backup_details.delete("1.0", "end")
        self.backup_details.insert("1.0", text)
        self.backup_details.configure(state="disabled")

    def restore_backup(self):
        self.settle_live()
        entry = self.selected_backup()
        if not entry:
            messagebox.showinfo("Restore", "Select a backup first.")
            return
        if not messagebox.askyesno("Restore backup", "Restore this backup? The current config will be backed up first."):
            return
        try:
            resolution = self.resolve_external_change()
            if resolution in ("cancel", "disk"):
                return
            self.status_var.set("Validating and restoring backup...")
            self.model.restore(entry["path"], overwrite_external=resolution == "keep")
            self.populate()
            self.refresh_backups()
            self.status_var.set("Backup restored")
        except (ConfigError, OSError) as error:
            self.status_var.set("Error")
            messagebox.showerror("Restore backup", str(error))

    # ------------------------------------------------------------ misc
    def open_config(self):
        try:
            os.startfile(self.config_path)
        except OSError as error:
            messagebox.showerror("Open config", str(error))

    def open_settings(self):
        result = self.cli.run(["+perform-action", "open_config"])
        if result.returncode != 0:
            messagebox.showerror("Noctty Settings", "Noctty is not running or the Settings action failed.")

    def on_close(self):
        self.settle_live()
        self.refresh_dirty_state()
        if self.dirty and not messagebox.askyesno("Unsaved changes", "Close without saving?"):
            return
        self.destroy()


def main():
    parser = argparse.ArgumentParser(description="Edit Noctty settings with live reload, profiles and backups.")
    parser.add_argument("--config", default=str(default_config_path()), help="Path to config.ghostty")
    parser.add_argument("--noctty", help="Path to noctty.com")
    parser.add_argument("--backup-keep", type=int, default=20, help="Number of GUI backups to keep")
    parser.add_argument("--page", choices=[key for key, _ in NocttyEditorApp.PAGES], help="Page to open first")
    arguments = parser.parse_args()
    if not arguments.noctty:
        arguments.noctty = find_noctty()
    if arguments.backup_keep < 1:
        parser.error("--backup-keep must be at least 1")
    app = NocttyEditorApp(arguments.config, arguments.noctty, arguments.backup_keep)
    if arguments.page:
        app.show_page(arguments.page)
    app.mainloop()


if __name__ == "__main__":
    main()
