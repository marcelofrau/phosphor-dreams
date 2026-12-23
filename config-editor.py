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
from datetime import datetime
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

try:
    import customtkinter as ctk
except ImportError:
    print("CustomTkinter is not installed. Run: python -m pip install --user -r requirements.txt")
    sys.exit(1)

try:
    from PIL import Image
except ImportError:  # thumbnails are optional
    Image = None

from noctty_config import (
    ANSI_COLOR_NAMES,
    REPEATABLE_KEYS,
    THEME_SPECIAL_COLORS,
    ConfigError,
    ConflictError,
    EditorModel,
    NocttyCLI,
    as_values,
    atomic_write,
    list_shaders,
    normalize_hex,
    parse_config,
    parse_theme_colors,
    read_text,
    resolve_theme_path,
    same_values,
    save_new_theme,
    shader_constants,
    shader_info,
    step_number,
    theme_slug,
    update_shader_constants,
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

REPO = Path(__file__).resolve().parent
SCREENSHOTS = REPO / "docs" / "screenshots"
PACK_SHADERS = REPO / "shaders"
# post effects run on the finished picture, so they can follow any scene; everything else is used one at a time
POST_EFFECTS = {"crt-lite", "neon-glow"}
THUMB_SIZE = (400, 225)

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

COEXIST_HINT = ("Works side by side with Noctty Settings (Ctrl+,): only the settings you change here are written, "
                "and changes saved there show up here within a second.")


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


def fmt_number(value, digits=2):
    text = format(round(float(value), digits), "." + str(digits) + "f").rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def float_or(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def doc_choices(doc):
    """Values listed as "* `value`" bullets in a Noctty option doc."""
    return list(dict.fromkeys(re.findall(r"^\s*\*\s*`([A-Za-z0-9_.:+-]+)`", doc, re.MULTILINE)))


def split_theme(value):
    """`light:A,dark:B` -> (B, A); a plain name -> (name, "")."""
    parts = dict(part.split(":", 1) for part in value.split(",") if ":" in part)
    if "dark" in parts or "light" in parts:
        return parts.get("dark", "").strip(), parts.get("light", "").strip()
    return value.strip(), ""


class Field:
    """One config key bound to a widget variable. get() returns the values to write (a list), set() shows them.

    `disk` holds the values in the file when the field was last synced, `shown` what the widget showed then;
    the field is dirty while the widget differs from `shown`.
    """

    def __init__(self, key, var=None, kind="text", fallback="", low=None, high=None, live=False, label=None,
                 getter=None, setter=None):
        self.key = key
        self.var = var
        self.kind = kind
        self.fallback = fallback
        self.low = low
        self.high = high
        self.live = live
        self.label = label or key
        self.getter = getter
        self.setter = setter
        self.disk = []
        self.shown = []

    def get(self):
        if self.getter:
            return self.getter()
        if self.kind == "bool":
            return ["true" if self.var.get() else "false"]
        if self.kind == "percent":
            return [fmt_number(self.var.get() / 100)]
        if self.kind == "float":
            return [fmt_number(self.var.get(), 1)]
        if self.kind == "int":
            raw = str(self.var.get()).strip()
            try:
                value = int(raw)
            except ValueError:
                raise ValueError(self.label + " must be a whole number.") from None
            if (self.low is not None and value < self.low) or (self.high is not None and value > self.high):
                raise ValueError(self.label + " must be between " + str(self.low) + " and " + str(self.high) + ".")
            return [str(value)]
        value = str(self.var.get()).strip()
        return [value] if value else []

    def set(self, values):
        if self.setter:
            return self.setter(values)
        value = values[-1] if values else ""
        if self.kind == "bool":
            self.var.set(value.lower() == "true")
        elif self.kind == "percent":
            self.var.set(max(self.low, min(self.high, round(float_or(value, 1.0) * 100))))
        elif self.kind == "float":
            self.var.set(max(self.low, min(self.high, float_or(value, self.low))))
        elif self.kind == "int" and isinstance(self.var, tkinter.IntVar):
            self.var.set(max(self.low, min(self.high, int(float_or(value, self.low)))))
        else:
            self.var.set(value)

    def dirty(self):
        try:
            return not same_values(self.get(), self.shown)
        except ValueError:
            return True  # half-typed number


class NocttyEditorApp(ctk.CTk):
    PAGES = (
        ("appearance", "Appearance"),
        ("theme", "Theme & Palette"),
        ("shaders", "Shaders"),
        ("effects", "Window & Cursor"),
        ("profiles", "Profiles"),
        ("all", "All settings"),
        ("backups", "Backups"),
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
        try:
            self.schema = self.cli.schema()
        except (ConfigError, OSError, subprocess.SubprocessError):
            self.schema = {}
        self.model.defaults = {key: entry["default"] for key, entry in self.schema.items()}
        self.fields = {}
        self.fonts = []
        self.themes = []
        self.backup_entries = []
        self.loading = True
        self.reverting = False
        self.live_job = None
        self.live_running = False
        self.live_result = None
        self.live_backed_up = False  # live previews write often; only the first one makes a recovery point
        self.synced_hash = None
        self.file_sig = None
        self.palette_values = {}
        self.palette_baseline = {}
        self.palette_buttons = {}
        self.palette_source_path = None
        self.palette_theme = None
        self.previews = []
        # a plain (family, size) tuple, not a named tkfont.Font: changing a named font makes Tk recompute
        # every widget in the window (about a second here), while setting it on the previews touches only them
        self.preview_font = ("Consolas", 12)
        self.pages = {}
        self.nav_buttons = {}
        self.current_page = None
        self.profile_items = []
        self.profile_hidden = set()
        self.profile_default = ""
        self.profile_loaded = {}
        self.profile_baseline = ""
        self.profile_base_text = ""
        self.profile_initial_refs = []
        self.loading_profile = False
        self.shader_chain = []
        self.shader_images = {}
        self.shader_cache = {}
        self.shader_names = []
        self.shader_mains = [None]
        self.post_vars = {}
        self.shader_focus = None  # the active shader shown on the right (and tuned)
        self.shown_shader = False  # not shown yet (None means "no shader")
        self.tune_pending = None
        self.tune_shader = None
        self.tune_vars = {}
        self.tune_job = None
        self.shader_backed_up = set()
        self.all_keys = []
        self.all_selected = None
        self.all_disk = []

        self.title("Noctty Config Editor")
        self.geometry("1240x860")
        self.minsize(1040, 700)

        self.font_var = ctk.StringVar()
        self.font_fallback_var = ctk.StringVar()
        self.font_size_var = ctk.StringVar()
        self.theme_var = ctk.StringVar()
        self.light_theme_var = ctk.StringVar()
        self.follow_system_var = ctk.BooleanVar(value=False)
        self.shader_animation_var = ctk.StringVar()
        self.font_search_var = ctk.StringVar()
        self.theme_search_var = ctk.StringVar()
        self.theme_target_var = ctk.StringVar(value="Theme")
        self.nerd_only_var = ctk.BooleanVar(value=True)
        self.new_theme_var = ctk.StringVar()
        self.status_var = ctk.StringVar(value="Ready")
        self.dirty_var = ctk.StringVar(value="")
        self.live_var = ctk.BooleanVar(value=True)
        self.profile_name_var = ctk.StringVar()
        self.profile_cwd_var = ctk.StringVar()
        self.profile_default_var = ctk.BooleanVar(value=False)
        self.profile_hidden_var = ctk.BooleanVar(value=False)
        self.all_search_var = ctk.StringVar()
        self.all_only_set_var = ctk.BooleanVar(value=False)
        self.all_title_var = ctk.StringVar()
        self.all_default_var = ctk.StringVar()

        self.build_ui()
        self.sync_fields(force=True)
        self.load_catalog()
        self.refresh_backups()
        self.refresh_all_keys()
        self.show_page("appearance")
        self.bind("<Control-s>", lambda event: self.apply(reload=True))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(1000, self.watch_file)

    # ------------------------------------------------------------ field registry
    def add_field(self, key, var=None, kind="text", **options):
        field = Field(key, var, kind, **options)
        self.fields[key] = field
        if var is not None and not options.get("getter"):
            var.trace_add("write", lambda *args: self.on_change(key))
        return field

    def default_values(self, key):
        if key in self.schema:
            return list(self.schema[key]["default"])
        return as_values(self.fields[key].fallback) if key in self.fields and self.fields[key].fallback != "" else []

    def doc(self, key):
        return self.schema.get(key, {}).get("doc", "")

    def choices(self, key, fallback):
        found = doc_choices(self.doc(key))
        return found if len(found) >= 2 else list(fallback)

    # ------------------------------------------------------------ layout
    def build_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0, fg_color=CARD, border_width=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(sidebar, text="Noctty", font=("Segoe UI", 24, "bold"), text_color=TEXT).grid(
            row=0, column=0, sticky="w", padx=20, pady=(22, 0)
        )
        ctk.CTkLabel(sidebar, text="phosphor-dreams editor", font=("Segoe UI", 12), text_color=MUTED).grid(
            row=1, column=0, sticky="w", padx=20, pady=(0, 18)
        )
        for row, (key, title) in enumerate(self.PAGES, start=2):
            button = ctk.CTkButton(
                sidebar, text=title, anchor="w", height=36, corner_radius=8, fg_color="transparent",
                hover_color=HOVER, text_color=TEXT, font=("Segoe UI", 13),
                command=lambda page=key: self.show_page(page),
            )
            button.grid(row=row, column=0, sticky="ew", padx=12, pady=2)
            self.nav_buttons[key] = button
        sidebar.grid_rowconfigure(len(self.PAGES) + 2, weight=1)
        for offset, (text, command) in enumerate((
            ("Open config file", self.open_config), ("Noctty Settings", self.open_settings),
            ("Reload from disk", self.discard),
        )):
            ctk.CTkButton(
                sidebar, text=text, height=30, fg_color="transparent", border_width=1,
                border_color=BORDER, hover_color=HOVER, command=command,
            ).grid(row=len(self.PAGES) + 3 + offset, column=0, sticky="ew", padx=14, pady=(0, 6))
        ctk.CTkLabel(sidebar, text=str(self.config_path), text_color=MUTED, font=("Segoe UI", 9), wraplength=180,
                     justify="left").grid(row=len(self.PAGES) + 6, column=0, sticky="w", padx=16, pady=(4, 14))

        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=0, column=1, sticky="nsew")
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(2, weight=1)
        self.page_title = ctk.CTkLabel(content, text="", font=("Segoe UI", 22, "bold"), text_color=TEXT)
        self.page_title.grid(row=0, column=0, sticky="w", padx=24, pady=(18, 0))
        coexist = ctk.CTkLabel(content, text=COEXIST_HINT, text_color=MUTED, font=("Segoe UI", 11), anchor="w",
                               justify="left", wraplength=800)
        coexist.grid(row=1, column=0, sticky="w", padx=24, pady=(0, 4))
        self.autowrap(coexist, content, 48)
        self.page_host = ctk.CTkFrame(content, fg_color="transparent")
        self.page_host.grid(row=2, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)
        for key, _title in self.PAGES:
            # one scroll area per pane, never one inside another: form pages scroll as a whole,
            # list pages split into a list (its own scrollbar) and a details pane next to it
            if key == "effects":
                page = ctk.CTkScrollableFrame(self.page_host, fg_color="transparent", corner_radius=0)
            else:
                page = ctk.CTkFrame(self.page_host, fg_color="transparent", corner_radius=0)
            page.grid(row=0, column=0, sticky="nsew", padx=(8, 4))
            page.grid_columnconfigure(0, weight=1)
            self.pages[key] = page

        self.build_appearance(self.pages["appearance"])
        self.build_theme(self.pages["theme"])
        self.build_shaders(self.pages["shaders"])
        self.build_effects(self.pages["effects"])
        self.build_profiles(self.pages["profiles"])
        self.build_all(self.pages["all"])
        self.build_backups(self.pages["backups"])

        footer = ctk.CTkFrame(self, corner_radius=0, fg_color=CARD, height=60)
        footer.grid(row=1, column=0, columnspan=2, sticky="ew")
        footer.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(footer, textvariable=self.dirty_var, text_color=WARN, font=("Segoe UI", 12, "bold"), width=170,
                     anchor="w").grid(row=0, column=0, padx=(20, 10), pady=14)
        ctk.CTkLabel(footer, textvariable=self.status_var, anchor="w", text_color=MUTED, wraplength=520,
                     justify="left").grid(row=0, column=1, sticky="w", pady=14)
        ctk.CTkSwitch(footer, text="Live preview", variable=self.live_var, width=120).grid(row=0, column=2, padx=8)
        ctk.CTkButton(footer, text="Discard", width=90, fg_color="transparent", border_width=1, border_color=BORDER,
                      hover_color=HOVER, command=self.discard).grid(row=0, column=3, padx=6, pady=12)
        ctk.CTkButton(footer, text="Save", width=90, fg_color=ACCENT, command=lambda: self.apply(reload=False)).grid(
            row=0, column=4, padx=6, pady=12
        )
        ctk.CTkButton(footer, text="Apply & Reload  (Ctrl+S)", width=190, fg_color=GREEN,
                      command=lambda: self.apply(reload=True)).grid(row=0, column=5, padx=(6, 20), pady=12)

    def show_page(self, key):
        for name, button in self.nav_buttons.items():
            button.configure(fg_color=ACCENT if name == key else "transparent")
        # raise the page instead of unmapping the others: remapping a page made CTk redraw all of its widgets
        page = self.pages[key]
        getattr(page, "_parent_frame", page).tkraise()  # a CTkScrollableFrame lives inside an outer frame
        self.current_page = key
        if key == "backups":
            self.refresh_backups()
        if key == "all":
            self.refresh_all_keys()
        self.page_title.configure(text=dict(self.PAGES)[key])

    def card(self, page, title, hint=None, expand=False):
        """A titled section; returns its body frame (3-column form grid, column 1 stretches)."""
        card = ctk.CTkFrame(page, fg_color=CARD, border_width=1, border_color=BORDER, corner_radius=10)
        card.pack(fill="both" if expand else "x", expand=expand, padx=14, pady=(8, 6))
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 15, "bold"), text_color=TEXT).pack(anchor="w", padx=18, pady=(14, 0))
        if hint:
            label = ctk.CTkLabel(card, text=hint, text_color=MUTED, justify="left", wraplength=560)
            label.pack(anchor="w", padx=18, pady=(2, 0))
            self.autowrap(label, card, 40)
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=expand, padx=18, pady=(8, 14))
        body.grid_columnconfigure(1, weight=1)
        return body

    @staticmethod
    def autowrap(label, container, margin):
        """Wrap the label at the container's width, so text never runs past the edge of a narrow pane."""
        def resize(event):
            scale = label._get_widget_scaling()
            width = max(200, int((event.width - margin * scale) / scale))
            if label.cget("wraplength") != width:
                label.configure(wraplength=width)
        container.bind("<Configure>", resize, add="+")

    def split(self, page, width, scroll=True):
        """A list pane on the left and a details pane on the right, side by side (never nested scroll areas)."""
        page.grid_columnconfigure(0, weight=0)
        page.grid_columnconfigure(1, weight=1)
        page.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(page, width=width, fg_color=CARD, border_width=1, border_color=BORDER, corner_radius=10)
        left.grid(row=0, column=0, sticky="ns", padx=(14, 0), pady=(8, 10))
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)
        if scroll:
            right = ctk.CTkScrollableFrame(page, fg_color="transparent", corner_radius=0)
        else:
            right = ctk.CTkFrame(page, fg_color="transparent", corner_radius=0)
        right.grid(row=0, column=1, sticky="nsew", pady=(0, 2))
        return left, right

    def side_label(self, parent, row, text, hint=None):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 13, "bold"), text_color=TEXT, anchor="w").grid(
            row=row, column=0, sticky="w", padx=14, pady=(12, 0))
        if hint:
            label = ctk.CTkLabel(parent, text=hint, text_color=MUTED, anchor="w", justify="left", wraplength=240)
            label.grid(row=row + 1, column=0, sticky="w", padx=14)
            self.autowrap(label, parent, 30)

    @staticmethod
    def search_box(entry, variable, refresh):
        """CTkEntry hides its placeholder when it has a textvariable, so copy the text over on each key instead."""
        def typed(event):
            if variable.get() != entry.get():
                variable.set(entry.get())
                refresh()
        entry.bind("<KeyRelease>", typed)

    def list_pane(self, parent, row, font=("Segoe UI", 11), pady=(6, 12)):
        """A listbox that takes the free height of its pane, with a scrollbar that shows only when needed."""
        holder = ctk.CTkFrame(parent, fg_color="transparent")
        holder.grid(row=row, column=0, sticky="nsew", padx=12, pady=pady)
        holder.grid_rowconfigure(0, weight=1)
        holder.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(row, weight=1)
        box = self.listbox(holder, height=1, width=1, font=font)
        box.grid(row=0, column=0, sticky="nsew")
        bar = ctk.CTkScrollbar(holder, command=box.yview, width=14)
        bar.grid(row=0, column=1, sticky="ns", padx=(4, 0))

        state = {"shown": True, "span": None}

        def scrolled(first, last):
            # Tk calls this on every redraw of the list. Touch the scrollbar only when something changed:
            # re-gridding it each time relaid out the whole window, and a CTkScrollbar redraw is not cheap.
            span = (float(first), float(last))
            if span == state["span"]:
                return
            state["span"] = span
            needed = span[0] > 0.0 or span[1] < 1.0
            if needed != state["shown"]:
                state["shown"] = needed
                (bar.grid if needed else bar.grid_remove)()
            if needed:
                bar.set(first, last)
        box.configure(yscrollcommand=scrolled)
        return box

    def field_row(self, body, row, label, widget, hint=None, keep_column=False):
        ctk.CTkLabel(body, text=label, text_color=TEXT, anchor="w", width=160).grid(row=row, column=0, sticky="w", pady=5)
        widget.grid(row=row, column=1, columnspan=1 if hint or keep_column else 2, sticky="ew", pady=5, padx=(0, 8))
        if hint:
            ctk.CTkLabel(body, text=hint, text_color=MUTED).grid(row=row, column=2, sticky="w", padx=(4, 0))
        return widget

    def entry(self, body, row, label, variable, hint=None, width=None):
        widget = ctk.CTkEntry(body, textvariable=variable, fg_color=FIELD, border_color=BORDER, **({"width": width} if width else {}))
        return self.field_row(body, row, label, widget, hint)

    def combo(self, body, row, label, variable, values, hint=None):
        widget = ctk.CTkComboBox(body, variable=variable, values=list(values), state="readonly", fg_color=FIELD,
                                 border_color=BORDER, button_color=BORDER)
        return self.field_row(body, row, label, widget, hint)

    def switch(self, body, row, text, variable):
        widget = ctk.CTkSwitch(body, text=text, variable=variable)
        widget.grid(row=row, column=0, columnspan=3, sticky="w", pady=6)
        return widget

    def slider(self, body, row, label, variable, low, high, steps=None, fmt=None):
        fmt = fmt or (lambda value: str(round(value)) + "%")
        value_label = ctk.CTkLabel(body, text="", text_color=MUTED, width=52)
        widget = ctk.CTkSlider(body, from_=low, to=high, number_of_steps=steps or int(high - low), variable=variable)
        self.field_row(body, row, label, widget, keep_column=True)
        value_label.grid(row=row, column=2, sticky="e")
        variable.trace_add("write", lambda *args: value_label.configure(text=fmt(variable.get())))
        return widget

    def listbox(self, parent, height=12, width=None, font=("Segoe UI", 11)):
        return tkinter.Listbox(
            parent, bg=FIELD, fg=TEXT, selectbackground=ACCENT, selectforeground="white", borderwidth=0,
            highlightthickness=1, highlightbackground=BORDER, activestyle="none", exportselection=False, font=font,
            height=height, **({"width": width} if width else {}),
        )

    def make_preview(self, parent, height=8):
        # a fixed-size box: a new font or size re-measures the text inside it, but nothing around it moves
        # (otherwise every widget below shifts, and CTk redraws each one that moved)
        box = tkinter.Frame(parent, height=int(26 * height * ctk.ScalingTracker.get_widget_scaling(self)), bg=FIELD,
                            highlightthickness=0, borderwidth=0)
        box.pack_propagate(False)
        text = tkinter.Text(box, width=1, height=1, relief="flat", borderwidth=0, highlightthickness=0, wrap="none",
                            padx=14, pady=10, cursor="arrow", takefocus=0, font=self.preview_font)
        text.pack(fill="both", expand=True)
        # content never changes, so a theme switch only recolors tags (no relayout)
        for line in PREVIEW:
            for tag, chunk in line:
                text.insert("end", chunk, tag)
            text.insert("end", "\n")
        text.configure(state="disabled")
        self.previews.append(text)
        return box

    # ------------------------------------------------------------ pages
    def build_appearance(self, page):
        left, right = self.split(page, 320)
        search = ctk.CTkEntry(left, placeholder_text="Search fonts",
                              fg_color=FIELD, border_color=BORDER)
        search.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        self.search_box(search, self.font_search_var, self.refresh_fonts)
        options = ctk.CTkFrame(left, fg_color="transparent")
        options.grid(row=1, column=0, sticky="ew", padx=12)
        options.grid_columnconfigure(1, weight=1)
        ctk.CTkSwitch(options, text="Nerd Fonts only", variable=self.nerd_only_var, command=self.refresh_fonts).grid(
            row=0, column=0, sticky="w")
        self.font_count_var = ctk.StringVar(value="loading fonts...")
        ctk.CTkLabel(options, textvariable=self.font_count_var, text_color=MUTED).grid(row=0, column=1, sticky="e")
        self.font_list = self.list_pane(left, 2)
        self.font_list.bind("<<ListboxSelect>>", lambda event: self.font_picked())

        font = self.card(right, "Font", "Click a font on the left to use it. Noctty uses one font for every profile. "
                                        "Fallback fonts cover glyphs the main font lacks.")
        ctk.CTkLabel(font, textvariable=self.font_var, text_color=TEXT, font=("Segoe UI", 17, "bold"), anchor="w").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        size = ctk.CTkFrame(font, fg_color="transparent")
        ctk.CTkButton(size, text="\u2212", width=34, fg_color=HOVER, command=lambda: self.font_size_step(-1)).pack(side="left")
        self.font_size_entry = ctk.CTkEntry(size, textvariable=self.font_size_var, width=64, justify="center", fg_color=FIELD,
                                            border_color=BORDER)
        self.font_size_entry.pack(side="left", padx=6)
        ctk.CTkButton(size, text="+", width=34, fg_color=HOVER, command=lambda: self.font_size_step(1)).pack(side="left")
        self.field_row(font, 1, "Size", size)
        self.font_size_entry.bind("<Up>", lambda event: self.font_size_step(1))
        self.font_size_entry.bind("<Down>", lambda event: self.font_size_step(-1))
        self.entry(font, 2, "Fallback fonts", self.font_fallback_var, "comma separated")
        self.make_preview(font, height=9).grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))

        self.add_field("font-family", self.font_var, live=True, getter=self.font_values, setter=self.set_font_values)
        self.font_var.trace_add("write", lambda *args: self.on_change("font-family"))
        self.font_fallback_var.trace_add("write", lambda *args: self.on_change("font-family"))
        self.add_field("font-size", self.font_size_var, "int", fallback="13", low=4, high=200, live=True, label="Font size")

        text = self.card(right, "Text rendering", "How glyphs are drawn. Applies to every profile.")
        contrast = ctk.DoubleVar(value=1.0)
        self.slider(text, 0, "Minimum contrast", contrast, 1.0, 21.0, steps=200, fmt=lambda v: format(round(v, 1), ".1f"))
        self.add_field("minimum-contrast", contrast, "float", fallback="1", low=1.0, high=21.0, live=True)
        faint = ctk.IntVar(value=50)
        self.slider(text, 1, "Faint text opacity", faint, 0, 100)
        self.add_field("faint-opacity", faint, "percent", fallback="0.5", low=0, high=100, live=True)
        thicken = ctk.BooleanVar(value=False)
        self.switch(text, 2, "Thicker font strokes", thicken)
        self.add_field("font-thicken", thicken, "bool", fallback="false", live=True)
        strength = ctk.IntVar(value=255)
        self.slider(text, 3, "Stroke strength", strength, 0, 255, fmt=lambda v: str(round(v)))
        self.add_field("font-thicken-strength", strength, "int", fallback="255", low=0, high=255, live=True)
        blending = ctk.StringVar()
        self.combo(text, 4, "Alpha blending", blending, self.choices("alpha-blending", ["native", "linear", "linear-corrected"]))
        self.add_field("alpha-blending", blending, fallback="linear-corrected")
        ctk.CTkLabel(text, text="linear-corrected looks like native without fringes", text_color=MUTED).grid(
            row=5, column=1, sticky="w")

    def build_theme(self, page):
        left, right = self.split(page, 320)
        ctk.CTkSegmentedButton(left, values=["Theme", "Light-mode theme"], variable=self.theme_target_var,
                               command=lambda value: self.select_theme_in_list()).grid(
            row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        search = ctk.CTkEntry(left, placeholder_text="Search themes", fg_color=FIELD,
                              border_color=BORDER)
        search.grid(row=1, column=0, sticky="ew", padx=12)
        self.search_box(search, self.theme_search_var, self.refresh_theme_list)
        self.theme_count_var = ctk.StringVar(value="loading themes...")
        ctk.CTkLabel(left, textvariable=self.theme_count_var, text_color=MUTED, anchor="w").grid(
            row=2, column=0, sticky="w", padx=14, pady=(4, 0))
        self.theme_list = self.list_pane(left, 3, pady=(2, 12))
        self.theme_list.bind("<<ListboxSelect>>", lambda event: self.theme_picked())

        chooser = self.card(right, "Theme", "Click a theme on the left to use it; arrow keys step through the list. "
                                            "Bundled Noctty themes plus the ones in your themes folder.")
        ctk.CTkLabel(chooser, textvariable=self.theme_var, text_color=TEXT, font=("Segoe UI", 17, "bold"), anchor="w").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        pair = ctk.CTkFrame(chooser, fg_color="transparent")
        pair.grid_columnconfigure(1, weight=1)
        ctk.CTkSwitch(pair, text="Another theme in light mode", variable=self.follow_system_var).grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(pair, textvariable=self.light_theme_var, placeholder_text="light theme", fg_color=FIELD,
                     border_color=BORDER).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        self.field_row(chooser, 1, "Light mode", pair)
        ctk.CTkLabel(chooser, text="To pick it from the list, switch the list to Light-mode theme.", text_color=MUTED).grid(
            row=2, column=1, sticky="w")
        self.make_preview(chooser, height=9).grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.add_field("theme", self.theme_var, live=True, getter=self.theme_values, setter=self.set_theme_values)
        for variable in (self.theme_var, self.light_theme_var, self.follow_system_var):
            variable.trace_add("write", lambda *args: self.on_change("theme"))

        palette = self.card(right, "Palette", "Click a swatch to change a color, then save the result as a new theme.")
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
                button = tkinter.Frame(holder, width=34, height=34, bg=defaults[key], highlightthickness=1,
                                       highlightbackground=BORDER, highlightcolor=TEXT, cursor="hand2")
                button.pack(side="left", padx=3)
                button.bind("<Button-1>", lambda event, selected=key: self.edit_palette_color(selected))
                button.bind("<Enter>", lambda event, selected=key: self.palette_info.set(
                    self.palette_labels[selected] + "  " + self.palette_values[selected]))
                button.bind("<Leave>", lambda event: self.palette_info.set("Hover a swatch"))
                self.palette_buttons[key] = button
            self.field_row(palette, row_index, title, holder)
        ctk.CTkLabel(palette, textvariable=self.palette_info, text_color=MUTED).grid(row=3, column=1, sticky="w", pady=(4, 0))
        ctk.CTkButton(palette, text="Undo palette edits", width=150, fg_color=HOVER, command=self.reset_palette).grid(
            row=3, column=2, sticky="e")

        extended = self.card(right, "Extended palette", "Derive the 256-color palette from the 16 base colors, so apps using it follow the theme.")
        generate, harmonious = ctk.BooleanVar(value=False), ctk.BooleanVar(value=False)
        self.switch(extended, 0, "Generate the extended palette", generate)
        self.switch(extended, 1, "Invert generated colors (light/dark friendly)", harmonious)
        self.add_field("palette-generate", generate, "bool", fallback="false", live=True)
        self.add_field("palette-harmonious", harmonious, "bool", fallback="false", live=True)

        save = self.card(right, "Save as a new theme", "The source theme is never overwritten. New themes go to the noctty themes folder.")
        name = ctk.CTkEntry(save, textvariable=self.new_theme_var, placeholder_text="My theme", fg_color=FIELD, border_color=BORDER)
        self.field_row(save, 0, "Name", name, keep_column=True)
        ctk.CTkButton(save, text="Save theme", width=130, fg_color=GREEN, command=self.save_theme_as_new).grid(row=0, column=2, padx=(4, 0))

    def build_shaders(self, page):
        left, right = self.split(page, 300)
        self.side_label(left, 0, "Scene or cursor effect", "Click one to use it. Scenes already draw the cursor trail, "
                                                            "so only one runs at a time.")
        self.shader_list = self.list_pane(left, 2)
        self.shader_list.bind("<<ListboxSelect>>", lambda event: self.shader_main_picked())
        self.side_label(left, 3, "Post effects", "Run on top of the scene.")
        self.post_box = ctk.CTkFrame(left, fg_color="transparent")
        self.post_box.grid(row=5, column=0, sticky="ew", padx=14, pady=(4, 0))
        animation = ctk.CTkFrame(left, fg_color="transparent")
        animation.grid(row=6, column=0, sticky="ew", padx=14, pady=(12, 0))
        ctk.CTkLabel(animation, text="Animation", anchor="w").pack(side="left")
        ctk.CTkComboBox(animation, variable=self.shader_animation_var, values=["true", "false", "always"], state="readonly",
                        width=110, fg_color=FIELD, border_color=BORDER, button_color=BORDER).pack(side="right")
        hint = ctk.CTkLabel(left, text="true = redraw while focused, always = also unfocused, false = static shaders only",
                            text_color=MUTED, anchor="w", justify="left", wraplength=240)
        hint.grid(row=7, column=0, sticky="w", padx=14, pady=(2, 0))
        self.autowrap(hint, left, 30)
        self.chain_note = ctk.CTkLabel(left, text="", text_color=WARN, anchor="w", justify="left", wraplength=240)
        self.chain_note.grid(row=8, column=0, sticky="w", padx=14, pady=(8, 12))
        self.autowrap(self.chain_note, left, 30)
        self.add_field("custom-shader", None, live=True, getter=self.chain_values, setter=self.set_chain_values)
        self.add_field("custom-shader-animation", self.shader_animation_var, fallback="true", live=True)

        # header: which active shader, and a Preview / Settings switch so the tuner gets its own tab
        head = ctk.CTkFrame(right, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(8, 0))
        head.grid_columnconfigure(0, weight=1)
        self.shader_title = ctk.CTkLabel(head, text="", font=("Segoe UI", 19, "bold"), text_color=TEXT, anchor="w")
        self.shader_title.grid(row=0, column=0, sticky="w")
        self.shader_view_var = ctk.StringVar(value="Preview")
        ctk.CTkSegmentedButton(head, values=["Preview", "Settings"], variable=self.shader_view_var,
                               command=lambda value: self.show_shader_view()).grid(row=0, column=1, sticky="e")
        self.shader_focus_picker = ctk.CTkSegmentedButton(head, values=["-"], command=self.shader_focus_changed)
        self.shader_focus_picker.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        detail = self.card(right, "Preview", "Noctty runs the scene first and the post effects on its output; "
                                             "the buttons above switch between the active shaders.")
        self.shader_preview_card = detail.master
        detail.grid_columnconfigure(0, weight=1)
        self.shader_image = ctk.CTkLabel(detail, text="", width=THUMB_SIZE[0], height=THUMB_SIZE[1], fg_color=FIELD,
                                         corner_radius=6, text_color=MUTED)
        self.shader_image.grid(row=0, column=0, columnspan=3, sticky="w")
        self.shader_desc = ctk.CTkLabel(detail, text="", text_color=MUTED, justify="left", wraplength=560, anchor="w")
        self.shader_desc.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.autowrap(self.shader_desc, detail, 10)

        self.tune_card = self.card(right, "Settings",
                                   "Edits the constants at the top of the installed shader file; live preview applies them as you go. "
                                   "A copy of the original goes to backups\\shaders first. The installer resets packaged "
                                   "shaders, so use Save as copy for variants you want to keep.")
        self.shader_tune_card = self.tune_card.master
        self.tune_card.grid_columnconfigure(1, weight=1)
        self.tune_body = ctk.CTkFrame(self.tune_card, fg_color="transparent")
        self.tune_body.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.tune_body.grid_columnconfigure(1, weight=1)
        tune_buttons = ctk.CTkFrame(self.tune_card, fg_color="transparent")
        tune_buttons.grid(row=1, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ctk.CTkButton(tune_buttons, text="Open file", width=90, fg_color=HOVER, command=self.shader_open).pack(side="left")
        ctk.CTkButton(tune_buttons, text="Restore pack version", width=160, fg_color=HOVER, command=self.tune_restore).pack(side="left", padx=6)
        ctk.CTkButton(tune_buttons, text="Save as copy...", width=130, fg_color=HOVER, command=self.tune_save_copy).pack(side="left")
        ctk.CTkButton(tune_buttons, text="Apply to shader", width=140, fg_color=GREEN, command=lambda: self.tune_apply()).pack(
            side="left", padx=(6, 0))
        self.show_shader_view()

    def show_shader_view(self):
        settings = self.shader_view_var.get() == "Settings"
        self.shader_preview_card.pack_forget()
        self.shader_tune_card.pack_forget()
        card = self.shader_tune_card if settings else self.shader_preview_card
        card.pack(fill="x", padx=14, pady=(8, 6))
        if settings and self.tune_pending is not None:
            self.build_tune_controls(*self.tune_pending)

    def build_effects(self, page):
        window = self.card(page, "Window", "Size is in cells; 0 lets Noctty pick.")
        size_row = ctk.CTkFrame(window, fg_color="transparent")
        width, height = ctk.StringVar(), ctk.StringVar()
        ctk.CTkEntry(size_row, textvariable=width, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        ctk.CTkLabel(size_row, text="\u00d7", text_color=MUTED).pack(side="left", padx=8)
        ctk.CTkEntry(size_row, textvariable=height, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        self.field_row(window, 0, "Size", size_row, "columns \u00d7 rows")
        self.add_field("window-width", width, "int", fallback="0", low=0, high=1000, label="Window columns")
        self.add_field("window-height", height, "int", fallback="0", low=0, high=500, label="Window rows")
        pad_row = ctk.CTkFrame(window, fg_color="transparent")
        pad_x, pad_y = ctk.StringVar(), ctk.StringVar()
        ctk.CTkEntry(pad_row, textvariable=pad_x, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        ctk.CTkLabel(pad_row, text="\u00d7", text_color=MUTED).pack(side="left", padx=8)
        ctk.CTkEntry(pad_row, textvariable=pad_y, width=70, justify="center", fg_color=FIELD, border_color=BORDER).pack(side="left")
        self.field_row(window, 1, "Padding", pad_row, "x \u00d7 y (px)")
        self.add_field("window-padding-x", pad_x, "int", fallback="2", low=0, high=200, label="Padding X", live=True)
        self.add_field("window-padding-y", pad_y, "int", fallback="2", low=0, high=200, label="Padding Y", live=True)
        for row, (key, label, fallback, values) in enumerate((
            ("window-decoration", "Decorations", "auto", ["auto", "none", "client", "server"]),
            ("window-theme", "Window theme", "auto", ["auto", "system", "light", "dark", "ghostty"]),
            ("window-show-tab-bar", "Tab bar", "auto", ["auto", "always", "never"]),
        ), start=2):
            variable = ctk.StringVar()
            self.combo(window, row, label, variable, self.choices(key, values))
            self.add_field(key, variable, fallback=fallback)

        glass = self.card(page, "Transparency", "Needs the OpenGL renderer.")
        opacity = ctk.IntVar(value=100)
        self.slider(glass, 0, "Background opacity", opacity, 10, 100)
        self.add_field("background-opacity", opacity, "percent", fallback="1", low=10, high=100, live=True)
        cells = ctk.BooleanVar(value=False)
        self.switch(glass, 1, "Apply opacity to colored cells", cells)
        self.add_field("background-opacity-cells", cells, "bool", fallback="false", live=True)
        split = ctk.IntVar(value=70)
        self.slider(glass, 2, "Unfocused split", split, 15, 100)
        self.add_field("unfocused-split-opacity", split, "percent", fallback="0.7", low=15, high=100, live=True)

        cursor = self.card(page, "Cursor", "Keep the opacity at 100% with the shipped cursor shaders; they need the real cursor.")
        style = ctk.StringVar()
        self.combo(cursor, 0, "Style", style, self.choices("cursor-style", ["block", "bar", "underline", "block_hollow"]))
        self.add_field("cursor-style", style, fallback="block", live=True)
        blink = ctk.BooleanVar(value=True)
        self.switch(cursor, 1, "Blink", blink)
        self.add_field("cursor-style-blink", blink, "bool", fallback="true")
        opacity = ctk.IntVar(value=100)
        self.slider(cursor, 2, "Opacity", opacity, 10, 100)
        self.add_field("cursor-opacity", opacity, "percent", fallback="1", low=10, high=100, live=True)
        click = ctk.BooleanVar(value=True)
        self.switch(cursor, 3, "Click in a prompt to move the cursor", click)
        self.add_field("cursor-click-to-move", click, "bool", fallback="true")

        image = self.card(page, "Background image", "PNG or JPEG behind the text. Needs OpenGL; large images cost video memory in every tab.")
        path_row = ctk.CTkFrame(image, fg_color="transparent")
        path_row.grid_columnconfigure(0, weight=1)
        image_var = ctk.StringVar()
        ctk.CTkEntry(path_row, textvariable=image_var, placeholder_text="none", fg_color=FIELD, border_color=BORDER).grid(
            row=0, column=0, sticky="ew")
        ctk.CTkButton(path_row, text="Browse", width=80, fg_color=HOVER, command=lambda: self.browse_background_image(image_var)).grid(
            row=0, column=1, padx=(6, 0))
        ctk.CTkButton(path_row, text="Clear", width=64, fg_color=HOVER, command=lambda: image_var.set("")).grid(row=0, column=2, padx=(6, 0))
        self.field_row(image, 0, "Image", path_row)
        self.add_field("background-image", image_var, live=True)
        image_opacity = ctk.IntVar(value=100)
        self.slider(image, 1, "Image opacity", image_opacity, 0, 200)
        self.add_field("background-image-opacity", image_opacity, "percent", fallback="1", low=0, high=200, live=True)
        for row, (key, label, fallback, values) in enumerate((
            ("background-image-fit", "Fit", "contain", ["contain", "cover", "stretch", "none"]),
            ("background-image-position", "Position", "center",
             ["center", "top-left", "top-center", "top-right", "center-left", "center-right", "bottom-left", "bottom-center",
              "bottom-right"]),
        ), start=2):
            variable = ctk.StringVar()
            self.combo(image, row, label, variable, self.choices(key, values))
            self.add_field(key, variable, fallback=fallback, live=True)
        repeat = ctk.BooleanVar(value=False)
        self.switch(image, 4, "Repeat to fill empty space", repeat)
        self.add_field("background-image-repeat", repeat, "bool", fallback="false", live=True)

        behavior = self.card(page, "Behavior")
        for row, (key, label, fallback, values) in enumerate((
            ("copy-on-select", "Copy on select", "false", ["false", "true", "clipboard"]),
            ("right-click-action", "Right click", "context-menu", ["context-menu", "paste", "copy", "copy-or-paste", "ignore"]),
            ("confirm-close-surface", "Confirm close", "true", ["true", "false", "always"]),
            ("window-save-state", "Restore session", "default", ["default", "never", "always"]),
        )):
            variable = ctk.StringVar()
            self.combo(behavior, row, label, variable, self.choices(key, values))
            self.add_field(key, variable, fallback=fallback)
        for row, (key, text, fallback) in enumerate((
            ("mouse-hide-while-typing", "Hide the mouse while typing", "false"),
            ("quit-after-last-window-closed", "Quit when the last window closes", "true"),
        ), start=4):
            variable = ctk.BooleanVar(value=fallback == "true")
            self.switch(behavior, row, text, variable)
            self.add_field(key, variable, "bool", fallback=fallback)

        quick = self.card(page, "Quick terminal")
        position = ctk.StringVar()
        self.combo(quick, 0, "Position", position, self.choices("quick-terminal-position", ["top", "bottom", "left", "right", "center"]))
        self.add_field("quick-terminal-position", position, fallback="top")
        quick_size, quick_animation = ctk.StringVar(), ctk.StringVar()
        self.entry(quick, 1, "Size", quick_size, "e.g. 40%")
        self.add_field("quick-terminal-size", quick_size)
        self.entry(quick, 2, "Animation", quick_animation, "seconds")
        self.add_field("quick-terminal-animation-duration", quick_animation, fallback="0.2")

        overlay = self.card(page, "Resize overlay")
        show, duration = ctk.StringVar(), ctk.StringVar()
        self.combo(overlay, 0, "Show", show, self.choices("resize-overlay", ["always", "after-first", "never"]))
        self.add_field("resize-overlay", show, fallback="after-first")
        self.entry(overlay, 1, "Duration", duration, "e.g. 750ms")
        self.add_field("resize-overlay-duration", duration, fallback="750ms")

        render = self.card(page, "Rendering")
        vsync, balance = ctk.BooleanVar(value=True), ctk.BooleanVar(value=False)
        self.switch(render, 0, "VSync (off = lower input latency, may tear)", vsync)
        self.add_field("window-vsync", vsync, "bool", fallback="true")
        self.switch(render, 1, "Balance the padding on all four edges", balance)
        self.add_field("window-padding-balance", balance, "bool", fallback="false", live=True)
        padding_color = ctk.StringVar()
        self.combo(render, 2, "Padding color", padding_color, self.choices("window-padding-color", ["background", "extend", "extend-always"]))
        self.add_field("window-padding-color", padding_color, fallback="background", live=True)

    def build_profiles(self, page):
        left, right = self.split(page, 320, scroll=False)
        self.profile_list = self.list_pane(left, 0, pady=(12, 6))
        self.profile_list.bind("<<ListboxSelect>>", lambda event: self.profile_selected())
        buttons = ctk.CTkFrame(left, fg_color="transparent")
        buttons.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 12))
        for column, (text, command) in enumerate((
            ("Add", self.profile_add), ("Copy", self.profile_duplicate), ("Remove", self.profile_remove),
            ("\u25b2", lambda: self.profile_move(-1)), ("\u25bc", lambda: self.profile_move(1)),
        )):
            ctk.CTkButton(buttons, text=text, width=58 if column < 3 else 34, height=28, fg_color=HOVER, command=command).grid(
                row=0, column=column, padx=2
            )

        body = self.card(right, "Profile", "Noctty has no per-profile font or theme (those are global). Per profile it "
                                           "supports name, command, start folder, environment, order, hidden and default. "
                                           "Detected profiles (WSL, Git Bash, Visual Studio...) can be reordered and hidden.")
        self.profile_ref_var = ctk.StringVar()
        ctk.CTkLabel(body, textvariable=self.profile_ref_var, text_color=MUTED).grid(row=0, column=1, sticky="w")
        self.profile_name_entry = self.entry(body, 1, "Name", self.profile_name_var, "shown in the picker")
        self.profile_command_entry = ctk.CTkTextbox(body, height=84, wrap="word", fg_color=FIELD, border_width=1, border_color=BORDER)
        self.field_row(body, 2, "Command", self.profile_command_entry)
        self.profile_command_entry.bind("<KeyRelease>", lambda event: self.profile_form_changed())
        self.profile_cwd_entry = self.entry(body, 3, "Start folder", self.profile_cwd_var, "blank = home")
        self.profile_env_box = ctk.CTkTextbox(body, height=90, fg_color=FIELD, border_width=1, border_color=BORDER)
        self.field_row(body, 4, "Environment", self.profile_env_box, "KEY=VALUE per line")
        self.profile_env_box.bind("<KeyRelease>", lambda event: self.profile_form_changed())
        self.profile_default_switch = ctk.CTkSwitch(body, text="Default profile (new tabs and windows)", variable=self.profile_default_var)
        self.profile_default_switch.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 4))
        self.profile_hidden_switch = ctk.CTkSwitch(body, text="Hide from the picker", variable=self.profile_hidden_var)
        self.profile_hidden_switch.grid(row=6, column=0, columnspan=3, sticky="w", pady=4)
        for variable in (self.profile_name_var, self.profile_cwd_var, self.profile_default_var, self.profile_hidden_var):
            variable.trace_add("write", lambda *args: self.profile_form_changed())

    def build_all(self, page):
        left, right = self.split(page, 330, scroll=False)
        search = ctk.CTkEntry(left, placeholder_text="Search names and docs",
                              fg_color=FIELD, border_color=BORDER)
        search.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        self.search_box(search, self.all_search_var, self.refresh_all_keys)
        ctk.CTkSwitch(left, text="Only keys in my config", variable=self.all_only_set_var,
                      command=self.refresh_all_keys).grid(row=1, column=0, sticky="w", padx=14)
        self.all_list = self.list_pane(left, 2, font=("Consolas", 10))
        self.all_list.bind("<<ListboxSelect>>", lambda event: self.all_picked())

        body = self.card(right, "Setting", "The full list from `noctty +show-config --default --docs`. Saving here writes "
                                           "that one key right away (validated, then reloaded). Leave the value empty to go "
                                           "back to the default. Keys with several lines (keybind, palette, env...) take one "
                                           "value per line.", expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0)
        body.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(body, textvariable=self.all_title_var, font=("Consolas", 15, "bold"), anchor="w").grid(row=0, column=0, sticky="w")
        self.all_doc = ctk.CTkTextbox(body, height=120, wrap="word", fg_color=FIELD, border_width=1, border_color=BORDER,
                                      font=("Segoe UI", 11))
        self.all_doc.grid(row=1, column=0, sticky="nsew", pady=(6, 6))
        default = ctk.CTkLabel(body, textvariable=self.all_default_var, text_color=MUTED, anchor="w", justify="left", wraplength=560)
        default.grid(row=2, column=0, sticky="w")
        self.autowrap(default, body, 10)
        ctk.CTkLabel(body, text="Value in your config", anchor="w").grid(row=3, column=0, sticky="w", pady=(8, 2))
        self.all_value = ctk.CTkTextbox(body, height=100, wrap="none", fg_color=FIELD, border_width=1, border_color=BORDER,
                                        font=("Consolas", 12))
        self.all_value.grid(row=4, column=0, sticky="ew")
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.grid(row=5, column=0, sticky="e", pady=(8, 0))
        ctk.CTkButton(buttons, text="Reset to default", width=140, fg_color=HOVER, command=lambda: self.all_save(reset=True)).pack(
            side="left", padx=6)
        ctk.CTkButton(buttons, text="Save this setting", width=150, fg_color=GREEN, command=self.all_save).pack(side="left")

    def build_backups(self, page):
        left, right = self.split(page, 380, scroll=False)
        self.backup_list = self.list_pane(left, 0, font=("Segoe UI", 10), pady=(12, 6))
        self.backup_list.bind("<<ListboxSelect>>", lambda event: self.show_backup_details())
        buttons = ctk.CTkFrame(left, fg_color="transparent")
        buttons.grid(row=1, column=0, sticky="e", padx=12, pady=(0, 12))
        ctk.CTkButton(buttons, text="Refresh", width=90, fg_color=HOVER, command=self.refresh_backups).pack(side="left", padx=6)
        ctk.CTkButton(buttons, text="Restore selected", width=150, fg_color=RED, command=self.restore_backup).pack(side="left")

        body = self.card(right, "Recovery point", "Every save and restore keeps a copy of the previous config; nothing is "
                                                  "written when nothing changed. The newest backups are kept; live previews "
                                                  "only make one per session.", expand=True)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.backup_details = ctk.CTkTextbox(body, height=200, fg_color=FIELD, border_width=1, border_color=BORDER,
                                             font=("Consolas", 12))
        self.backup_details.grid(row=0, column=0, columnspan=3, sticky="nsew")

    # ------------------------------------------------------------ sync with the file on disk
    def sync_fields(self, force=False, force_keys=()):
        """Show the file as it is now. Fields with unsaved edits keep them unless forced."""
        self.model.reload()
        text = self.model.config.text
        self.synced_hash = self.model.config.loaded_hash
        self.file_sig = self.file_signature()
        disk = parse_config(text)
        self.loading = True
        try:
            for key, field in self.fields.items():
                if not force and key not in force_keys and field.dirty():
                    continue  # the draft wins; apply() checks whether the disk changed too
                field.disk = disk.get(key, [])
                target = field.disk or self.default_values(key)
                current = self.safe_get(field)
                if current is None or not same_values(current, target):
                    # only touch widgets whose value changed: every write makes a CTk widget redraw
                    field.set(target)
                try:
                    field.shown = field.get()
                except ValueError:
                    field.shown = list(field.disk)
            if force or "profiles" in force_keys or not self.profiles_dirty():
                self.load_profiles(self.selected_ref())
                self.profile_base_text = text
                self.profile_baseline = self.profile_snapshot()
        finally:
            self.loading = False
        self.refresh_fonts()
        self.update_preview_font()
        if self.palette_theme != self.theme_var.get().strip() and not self.palette_has_changes():
            self.load_palette()
        self.refresh_shader_list()
        if self.current_page == "all":
            self.all_picked(keep_draft=True)
        self.refresh_dirty_state()

    def file_signature(self):
        try:
            stat = self.config_path.stat()
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    def watch_file(self):
        """Pick up saves from Noctty Settings or a text editor without losing the draft."""
        self.after(1000, self.watch_file)
        if self.live_running or self.loading:
            return
        signature = self.file_signature()
        if signature == self.file_sig:
            return
        self.file_sig = signature
        try:
            if self.model.disk_hash() == self.synced_hash:
                return
            before = parse_config(self.model.config.text)
            self.sync_fields()
        except OSError:
            return  # mid-write by another program; the next tick sees the finished file
        after = parse_config(self.model.config.text)
        keys = sorted(key for key in set(before) | set(after) if not same_values(before.get(key, []), after.get(key, [])))
        kept = [key for key in keys if key in self.fields and self.fields[key].dirty()]
        message = "Loaded changes saved outside this editor: " + (", ".join(keys[:6]) or "formatting only")
        if kept:
            message += ". Your unsaved edits to " + ", ".join(kept) + " were kept; Apply asks which to use."
        self.status_var.set(message)

    def on_change(self, key):
        if self.loading or self.reverting or key not in self.fields:
            return
        if key == "theme" and not self.theme_var_changed():
            return
        if key == "font-family" or key == "font-size":
            self.update_preview_font()
        if key == "custom-shader":
            self.refresh_shader_list()
        if self.fields[key].live and self.live_var.get():
            self.schedule_live_apply()
        self.refresh_dirty_state()

    def pending_changes(self, live_only=False):
        changes, base = {}, {}
        for key, field in self.fields.items():
            if live_only and not field.live:
                continue
            if field.dirty():
                changes[key] = field.get()  # ValueError for half-typed numbers
                base[key] = list(field.disk)
        return changes, base

    def profiles_dirty(self):
        if not self.profile_items and not self.profile_baseline:
            return False
        return json.dumps(self.profile_snapshot(), sort_keys=True) != json.dumps(self.profile_baseline, sort_keys=True)

    def refresh_dirty_state(self):
        keys = [key for key, field in self.fields.items() if field.dirty()]
        if self.profiles_dirty():
            keys.append("profiles")
        if self.palette_has_changes():
            keys.append("palette")
        self.dirty_var.set(("\u25cf " + str(len(keys)) + " unsaved") if keys else "")
        return keys

    # ------------------------------------------------------------ live preview
    def schedule_live_apply(self):
        if self.live_job is not None:
            self.after_cancel(self.live_job)
        self.live_job = self.after(350, self.apply_live_settings)

    def apply_live_settings(self):
        self.live_job = None
        if not self.live_var.get():
            return
        if self.live_running:  # one write at a time; try again when it finishes
            self.live_job = self.after(200, self.apply_live_settings)
            return
        try:
            changes, base = self.pending_changes(live_only=True)
        except ValueError:
            return  # half-typed number: wait for a valid one
        if not changes:
            return
        # validate + write + reload spawn two noctty processes: keep them off the UI thread
        self.live_running = True
        self.live_result = None
        self.status_var.set("Previewing " + ", ".join(sorted(changes)) + "...")
        threading.Thread(target=self.live_worker, args=(changes, base, not self.live_backed_up), daemon=True).start()
        self.after(60, self.poll_live)

    def live_worker(self, changes, base, backup):
        try:
            self.live_result = (changes, self.model.apply(changes, reload=True, backup=backup, base=base), None)
        except (ConfigError, ValueError, OSError, subprocess.SubprocessError) as error:
            self.live_result = (changes, None, error)

    def poll_live(self):
        if not self.live_running:
            return
        if self.live_result is None:
            self.after(60, self.poll_live)
            return
        changes, result, error = self.live_result
        self.live_result = None
        self.live_running = False
        if isinstance(error, ConflictError):
            self.status_var.set("Live preview skipped: " + ", ".join(getattr(error, "keys", [])) +
                                " also changed outside this editor. Apply decides which value wins.")
            return
        if error:
            self.status_var.set("Live preview failed: " + str(error).splitlines()[0][:160])
            return
        if result["written"]:
            self.live_backed_up = self.live_backed_up or result["backup"] is not None
        self.mark_applied(changes)
        reloaded = result["reload"] is None or result["reload"].returncode == 0
        self.status_var.set("Previewing: " + ", ".join(sorted(changes)) if reloaded else "Saved, but Noctty did not reload")

    def mark_applied(self, changes):
        for key, values in changes.items():
            field = self.fields[key]
            if same_values(self.safe_get(field), values):  # the widget did not move on while the write ran
                field.shown = as_values(values)
        self.sync_fields()

    @staticmethod
    def safe_get(field):
        try:
            return field.get()
        except ValueError:
            return None

    def settle_live(self):
        """Wait for a background live write before anything else touches the config file."""
        if self.live_job is not None:
            self.after_cancel(self.live_job)
            self.live_job = None
        while self.live_running:
            self.update()  # runs poll_live, which ends the wait
            time.sleep(0.02)

    # ------------------------------------------------------------ apply
    def apply(self, reload=True):
        self.settle_live()
        try:
            changes, base = self.pending_changes()
            profile_state = self.profile_state() if self.profiles_dirty() else None
        except ValueError as error:
            messagebox.showerror("Noctty Config Editor", str(error))
            return False
        if not changes and not profile_state:
            self.status_var.set("Nothing to save" + ("; save palette edits as a new theme" if self.palette_has_changes() else ""))
            return True
        overwrite = False
        dropped = []
        while True:
            try:
                self.status_var.set("Validating and writing config...")
                self.update_idletasks()
                result = self.model.apply(changes, overwrite_external=overwrite, reload=reload, profile_state=profile_state,
                                          base=base, base_text=self.profile_base_text)
                break
            except ConflictError as error:
                keys = getattr(error, "keys", None)
                if not keys:
                    messagebox.showerror("Noctty Config Editor", str(error))
                    return False
                answer = messagebox.askyesnocancel(
                    "Changed in two places",
                    "These settings were also changed outside this editor (Noctty Settings or a text editor) "
                    "after it read them:\n\n    " + ", ".join(keys) +
                    "\n\nYes: use the values from this editor\nNo: keep the values on disk\nCancel: do nothing yet",
                )
                if answer is None:
                    self.status_var.set("Nothing saved")
                    return False
                if answer:
                    overwrite = True
                    continue
                for key in keys:
                    changes.pop(key, None)
                    base.pop(key, None)
                    if key == "profiles":
                        profile_state = None
                dropped = keys
                if not changes and not profile_state:
                    self.sync_fields(force_keys=dropped)
                    self.status_var.set("Kept the disk values of " + ", ".join(dropped))
                    return True
            except (ConfigError, ValueError, OSError) as error:
                self.status_var.set("Error")
                messagebox.showerror("Noctty Config Editor", str(error))
                return False
        if profile_state:
            self.profile_baseline = self.profile_snapshot()
        for key, values in changes.items():
            self.fields[key].shown = as_values(values)
        self.sync_fields(force_keys=dropped + (["profiles"] if profile_state else []))
        self.refresh_backups()
        if not result["written"]:
            self.status_var.set("Already up to date")
        elif reload and result["reload"].returncode != 0:
            self.status_var.set("Saved; Noctty reload failed")
            messagebox.showwarning("Saved without reload", "The config was saved, but Noctty did not reload it.\n"
                                                           "Open Noctty and press Ctrl+Shift+,.")
        else:
            self.status_var.set(("Applied: " if reload else "Saved: ") + ", ".join(result["changed_keys"]))
        return True

    def discard(self):
        self.settle_live()
        keys = self.refresh_dirty_state()
        if keys and not messagebox.askyesno("Discard changes", "Discard unsaved edits (" + ", ".join(keys) + ") and reload from disk?"):
            return
        try:
            self.palette_values = dict(self.palette_baseline)
            self.sync_fields(force=True)
            self.load_palette()
            self.status_var.set("Loaded config from disk")
        except OSError as error:
            messagebox.showerror("Discard", str(error))

    # ------------------------------------------------------------ fonts & previews
    def load_catalog(self):
        # `noctty +list-fonts` takes ~18 s on a cold cache: run it off the UI thread
        self.catalog = {}
        self.status_var.set("Loading fonts and themes...")
        threading.Thread(target=self.catalog_worker, daemon=True).start()
        self.after(150, self.poll_catalog)

    def catalog_worker(self):
        for name, load in (("themes", self.cli.list_themes), ("fonts", self.cli.list_fonts)):
            try:
                self.catalog[name] = load()
            except (ConfigError, OSError, subprocess.SubprocessError) as error:
                self.catalog[name + "_error"] = str(error) or type(error).__name__
            self.catalog[name + "_done"] = True

    def poll_catalog(self):
        if self.catalog.get("themes_done") and not self.themes and "themes" in self.catalog:
            self.themes = self.catalog["themes"]
            self.refresh_theme_list()
        if not self.catalog.get("fonts_done"):
            self.after(150, self.poll_catalog)
            return
        self.fonts = self.catalog.get("fonts", [])
        self.refresh_fonts()
        errors = [self.catalog[key] for key in ("fonts_error", "themes_error") if key in self.catalog]
        if errors:
            messagebox.showerror("Fonts and themes", "\n".join(errors))
        if self.status_var.get().startswith("Loading"):
            self.status_var.set("Ready")

    def font_values(self):
        primary = self.font_var.get().strip()
        fallbacks = [name.strip() for name in self.font_fallback_var.get().split(",") if name.strip()]
        return ([primary] if primary else []) + fallbacks

    def set_font_values(self, values):
        self.font_var.set(values[0] if values else "")
        self.font_fallback_var.set(", ".join(values[1:]))

    def refresh_fonts(self):
        search = self.font_search_var.get().strip().lower()
        fonts = [font for font in self.fonts if (not self.nerd_only_var.get() or is_nerd_font(font))]
        if search:
            fonts = [font for font in fonts if search in font.lower()]
        current = self.font_var.get()
        if current and current not in fonts and not search:
            fonts = [current] + fonts
        if fonts != getattr(self, "font_list_items", None):  # refilling resets the scroll position and costs time
            self.font_list_items = fonts
            self.font_list.delete(0, "end")
            self.font_list.insert("end", *fonts)
        index = fonts.index(current) if current in fonts else None
        selection = self.font_list.curselection()
        if (selection[0] if selection else None) != index:
            self.font_list.selection_clear(0, "end")
            if index is not None:
                self.font_list.selection_set(index)
                self.font_list.see(index)
        self.font_count_var.set((str(len(fonts)) + " fonts") if self.fonts else "loading fonts...")

    def font_picked(self):
        selection = self.font_list.curselection()
        if selection:
            self.font_var.set(self.font_list.get(selection[0]))

    def update_preview_font(self):
        try:
            size = max(8, min(26, int(self.font_size_var.get())))
        except ValueError:
            return
        font = (self.font_var.get() or "Consolas", size)
        if font != self.preview_font:
            self.preview_font = font
            for text in self.previews:
                text.configure(font=font)

    def render_previews(self):
        colors = self.palette_values
        for text in self.previews:
            text.configure(bg=colors["background"], fg=colors["foreground"], insertbackground=colors["cursor-color"],
                           selectbackground=colors["selection-background"], selectforeground=colors["selection-foreground"])
            for index in range(16):
                color = colors["palette-" + str(index)]
                text.tag_configure("c" + str(index), foreground=color)
                text.tag_configure("b" + str(index), background=color)

    def font_size_step(self, direction):
        self.font_size_var.set(str(step_number(self.font_size_var.get(), direction, 4, 200)))
        return "break"

    # ------------------------------------------------------------ theme & palette
    def theme_values(self):
        main = self.theme_var.get().strip()
        light = self.light_theme_var.get().strip()
        if self.follow_system_var.get() and light and main:
            return ["light:" + light + ",dark:" + main]
        return [main] if main else []

    def set_theme_values(self, values):
        dark, light = split_theme(values[-1] if values else "")
        self.theme_var.set(dark or light)
        self.light_theme_var.set(light if dark else "")
        self.follow_system_var.set(bool(light and dark))
        self.select_theme_in_list()

    def refresh_theme_list(self):
        search = self.theme_search_var.get().strip().lower()
        themes = [theme for theme in self.themes if search in theme.lower()] if search else list(self.themes)
        self.theme_list.delete(0, "end")
        self.theme_list.insert("end", *themes)
        self.theme_count_var.set(str(len(themes)) + " themes")
        self.select_theme_in_list()

    def picking_light_theme(self):
        return self.theme_target_var.get() != "Theme"

    def select_theme_in_list(self):
        values = self.theme_list.get(0, "end")
        current = (self.light_theme_var if self.picking_light_theme() else self.theme_var).get().strip()
        self.theme_list.selection_clear(0, "end")
        if current in values:
            index = values.index(current)
            self.theme_list.selection_set(index)
            self.theme_list.activate(index)
            self.theme_list.see(index)

    def selected_theme_in_list(self):
        selection = self.theme_list.curselection()
        return self.theme_list.get(selection[0]) if selection else None

    def theme_picked(self):
        name = self.selected_theme_in_list()
        if not name:
            return
        if self.picking_light_theme():
            if name != self.light_theme_var.get():
                self.light_theme_var.set(name)
            if not self.follow_system_var.get():
                self.follow_system_var.set(True)
        elif name != self.theme_var.get():
            self.theme_var.set(name)

    def theme_var_changed(self):
        """True when the change should go on to apply; asks first if palette edits would be lost."""
        name = self.theme_var.get().strip()
        if name == self.palette_theme:
            return True  # only the light-mode part changed
        if self.palette_has_changes() and not messagebox.askyesno("Unsaved palette", "Discard palette edits and switch themes?"):
            self.reverting = True
            self.theme_var.set(self.palette_theme or name)
            self.reverting = False
            self.select_theme_in_list()
            return False
        self.load_palette()
        return True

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

    def reset_palette(self):
        self.palette_values = dict(self.palette_baseline)
        self.update_palette_buttons()
        self.refresh_dirty_state()

    def palette_has_changes(self):
        return self.palette_values != self.palette_baseline

    def save_theme_as_new(self):
        self.settle_live()
        if not self.palette_source_path:
            messagebox.showerror("Save theme", "The current theme has no readable source file.")
            return
        try:
            slug = theme_slug(self.new_theme_var.get())
        except ValueError as error:
            messagebox.showerror("Save theme", str(error))
            return
        try:
            created_path, slug = save_new_theme(self.palette_source_path, self.palette_values, slug, self.config_path.parent / "themes")
        except (OSError, ValueError) as error:
            messagebox.showerror("Save theme", str(error))
            return
        self.palette_baseline = dict(self.palette_values)  # the edits now live in the new theme
        if slug not in self.themes:
            self.themes = sorted(self.themes + [slug], key=str.lower)
        self.theme_var.set(slug)  # applies through the normal path (live preview or the next Apply)
        self.refresh_theme_list()
        self.new_theme_var.set("")
        self.load_palette()
        self.status_var.set("Theme saved: " + str(created_path) + ("" if self.live_var.get() else "; press Apply to use it"))

    # ------------------------------------------------------------ shaders
    def shader_dir(self):
        return self.config_path.parent / "shaders"

    def shader_entry_name(self, value):
        """Display name of a custom-shader value: the file name for shaders in our folder, else the path."""
        path = Path(value)
        local = self.shader_dir() / path.name
        if path.parent.name.lower() == "shaders" and local.is_file():
            return path.name
        return value

    def chain_values(self):
        values = []
        for name in self.shader_chain:
            local = self.shader_dir() / name
            values.append(str(local) if local.is_file() else name)
        return values

    def set_chain_values(self, values):
        self.shader_chain = [self.shader_entry_name(value) for value in values]

    def shader_meta(self, name):
        """Description, animated flag and post-effect flag of a shader in our folder (cached until the file changes)."""
        path = self.shader_dir() / name
        try:
            stamp = path.stat().st_mtime_ns
            cached = self.shader_cache.get(name)
            if cached and cached[0] == stamp:
                return cached[1]
            text = read_text(path)
        except OSError:
            return {"description": "", "animated": False, "post": False, "missing": True}
        info = shader_info(text)
        info["post"] = Path(name).stem in POST_EFFECTS or re.search(
            r"post effect|chain it after", info["description"], re.IGNORECASE) is not None
        self.shader_cache[name] = (stamp, info)
        return info

    def is_post(self, name):
        return self.shader_meta(name)["post"]

    def chain_main(self):
        return next((name for name in self.shader_chain if not self.is_post(name)), None)

    def refresh_shader_list(self):
        """Show the chain: the scene selected in the list, post effects as switches, the focused shader on the right."""
        names = [path.name for path in list_shaders(self.config_path)]
        self.shader_names = names
        mains = [name for name in names if not self.is_post(name)]
        posts = [name for name in names if self.is_post(name)]
        self.shader_mains = [None] + mains
        labels = ["(no shader)"] + [name[:-5] for name in mains]
        if list(self.shader_list.get(0, "end")) != labels:
            self.shader_list.delete(0, "end")
            for label in labels:
                self.shader_list.insert("end", label)
        main = self.chain_main()
        self.shader_list.selection_clear(0, "end")
        if main in self.shader_mains:
            index = self.shader_mains.index(main)
            self.shader_list.selection_set(index)
            self.shader_list.activate(index)
            self.shader_list.see(index)

        if sorted(self.post_vars) != sorted(posts):
            for child in self.post_box.winfo_children():
                child.destroy()
            self.post_vars = {}
            for row, name in enumerate(posts):
                variable = ctk.BooleanVar(value=False)
                ctk.CTkSwitch(self.post_box, text=name[:-5], variable=variable,
                              command=lambda selected=name: self.post_toggled(selected)).grid(row=row, column=0, sticky="w", pady=2)
                self.post_vars[name] = variable
            if not posts:
                ctk.CTkLabel(self.post_box, text="none installed", text_color=MUTED).grid(row=0, column=0, sticky="w")
        for name, variable in self.post_vars.items():
            if variable.get() != (name in self.shader_chain):
                variable.set(name in self.shader_chain)

        scenes = [name for name in self.shader_chain if not self.is_post(name)]
        missing = [name for name in self.shader_chain if name not in names]
        if len(scenes) > 1 or missing:
            self.chain_note.configure(text="Your config runs " + " \u2192 ".join(Path(name).stem for name in self.shader_chain) +
                                      ". Picking a scene here keeps the post effects and replaces the rest.")
        else:
            self.chain_note.configure(text="")
        self.refresh_shader_focus()

    def refresh_shader_focus(self):
        active = [name for name in self.shader_chain if name in self.shader_names]
        if self.shader_focus not in active:
            self.shader_focus = active[0] if active else None
        if len(active) > 1:
            self.shader_focus_picker.configure(values=[name[:-5] for name in active])
            self.shader_focus_picker.set(self.shader_focus[:-5])
            self.shader_focus_picker.grid()
        else:
            self.shader_focus_picker.grid_remove()
        if self.shader_focus != self.shown_shader:  # rebuilding the tuner would drop a half-typed value
            self.show_shader(self.shader_focus)

    def shader_focus_changed(self, stem):
        self.shader_focus = stem + ".glsl"
        self.refresh_shader_focus()

    def queue_tune(self, name, text):
        """The tuner has many sliders and takes a while to build, so build it only while its tab is open."""
        self.tune_pending = (name, text)
        if self.shader_view_var.get() == "Settings":
            self.build_tune_controls(name, text)

    def show_shader(self, name):
        self.shown_shader = name
        if not name:
            self.shader_title.configure(text="No shader")
            self.shader_image.configure(image=None, text="Pick a scene or cursor effect on the left")
            self.shader_desc.configure(text="")
            self.queue_tune(None, "")
            return
        try:
            text = read_text(self.shader_dir() / name)
        except OSError as error:
            self.shader_desc.configure(text=str(error))
            return
        info = shader_info(text)
        kind = "post effect" if self.is_post(name) else "scene or cursor effect"
        badge = "animated: needs custom-shader-animation = true" if info["animated"] else "static: works with animation off"
        self.shader_title.configure(text=name[:-5])
        self.shader_desc.configure(text=(info["description"] or name) + "\n\n" + kind + "  \u00b7  " + badge)
        image = self.shader_thumbnail(Path(name).stem)
        self.shader_image.configure(image=image, text="" if image else "no preview image for " + Path(name).stem)
        self.queue_tune(name, text)

    def shader_thumbnail(self, stem):
        if stem in self.shader_images:
            return self.shader_images[stem]
        path = SCREENSHOTS / (stem + ".jpg")
        image = None
        if Image is not None and path.is_file():
            try:
                image = ctk.CTkImage(dark_image=Image.open(path), size=THUMB_SIZE)
            except OSError:
                image = None
        self.shader_images[stem] = image
        return image

    def set_chain(self, chain, message):
        chain = [name for name in chain if not self.is_post(name)] + [name for name in chain if self.is_post(name)]
        if chain == self.shader_chain:
            self.refresh_shader_list()
            return
        self.shader_chain = chain
        if any(self.shader_meta(name)["animated"] for name in chain) and self.shader_animation_var.get() == "false":
            self.shader_animation_var.set("true")
            message += "; animation turned on because the shader needs it"
        self.on_change("custom-shader")  # refreshes the list and starts the live preview
        self.status_var.set(message)

    def shader_main_picked(self):
        selection = self.shader_list.curselection()
        if not selection or selection[0] >= len(self.shader_mains):
            return
        main = self.shader_mains[selection[0]]
        self.shader_focus = main
        posts = [name for name in self.shader_chain if self.is_post(name)]
        self.set_chain(([main] if main else []) + posts, ("Shader: " + main[:-5]) if main else "No scene")

    def post_toggled(self, name):
        on = self.post_vars[name].get()
        if on:
            self.shader_focus = name
        chain = [entry for entry in self.shader_chain if entry != name] + ([name] if on else [])
        self.set_chain(chain, name[:-5] + (" on" if on else " off"))

    def shader_open(self):
        name = self.tune_shader
        if name:
            try:
                os.startfile(self.shader_dir() / name)
            except OSError as error:
                messagebox.showerror("Open shader", str(error))

    # ------------------------------------------------------------ shader tuning
    def build_tune_controls(self, name, text):
        self.tune_pending = None
        for child in self.tune_body.winfo_children():
            child.destroy()
        self.tune_shader = name
        self.tune_vars = {}
        # a fresh frame per shader, so its resize bindings go away with it
        body = ctk.CTkFrame(self.tune_body, fg_color="transparent")
        body.pack(fill="x")
        body.grid_columnconfigure(1, weight=1)
        constants = shader_constants(text) if name else []
        if not constants:
            message = "This shader has no tunable constants." if name else "Nothing to tune: no shader is active."
            ctk.CTkLabel(body, text=message, text_color=MUTED).grid(row=0, column=0, columnspan=2, sticky="w")
            return
        for index, constant in enumerate(constants):
            row = index * 2  # the comment goes on the line below, so narrow windows do not cut it off
            name_label = constant["name"].lower().replace("_", " ")
            ctk.CTkLabel(body, text=name_label, anchor="w", width=150).grid(row=row, column=0, sticky="w", pady=3)
            kind, value = constant["type"], constant["value"]
            if kind == "vec3":
                swatch = tkinter.Frame(body, width=60, height=24, bg=self.vec3_hex(value), highlightthickness=1,
                                       highlightbackground=BORDER, cursor="hand2")
                swatch.grid(row=row, column=1, sticky="w", pady=3)
                holder = {"value": tuple(value)}
                swatch.bind("<Button-1>", lambda event, n=constant["name"], s=swatch, h=holder: self.tune_pick_color(n, s, h))
                self.tune_vars[constant["name"]] = ("vec3", holder)
            else:
                variable = ctk.StringVar(value=str(value) if kind == "int" else fmt_number(value, 4))
                cell = ctk.CTkFrame(body, fg_color="transparent")
                cell.grid(row=row, column=1, sticky="ew", pady=3)
                cell.grid_columnconfigure(0, weight=1)
                if kind == "float":
                    magnitude = abs(value)
                    high = max(1.0, magnitude * 3.0)
                    low = -high if value < 0 else 0.0
                    slider_var = ctk.DoubleVar(value=value)
                    slider = ctk.CTkSlider(cell, from_=low, to=high, number_of_steps=300, variable=slider_var)
                    slider.grid(row=0, column=0, sticky="ew", padx=(0, 8))
                    slider_var.trace_add("write", lambda *args, v=variable, s=slider_var: (v.set(fmt_number(s.get(), 4)),
                                                                                           self.tune_changed()))
                entry = ctk.CTkEntry(cell, textvariable=variable, width=80, justify="center", fg_color=FIELD, border_color=BORDER)
                entry.grid(row=0, column=1)
                entry.bind("<Return>", lambda event: self.tune_apply())
                self.tune_vars[constant["name"]] = (kind, variable)
            if constant["comment"]:
                comment = ctk.CTkLabel(body, text=constant["comment"], text_color=MUTED, anchor="w", justify="left",
                                       font=("Segoe UI", 11), wraplength=400, height=16)
                comment.grid(row=row + 1, column=1, sticky="w", pady=(0, 4))
                self.autowrap(comment, body, 170)

    @staticmethod
    def vec3_hex(value):
        return "#" + "".join(format(max(0, min(255, round(part * 255))), "02X") for part in value)

    def tune_pick_color(self, name, swatch, holder):
        selected = colorchooser.askcolor(color=self.vec3_hex(holder["value"]), title=name)
        if not selected[0]:
            return
        holder["value"] = tuple(round(part / 255, 3) for part in selected[0])
        swatch.configure(bg=self.vec3_hex(holder["value"]))
        self.tune_changed()

    def tune_values(self):
        values = {}
        for name, (kind, holder) in self.tune_vars.items():
            if kind == "vec3":
                values[name] = holder["value"]
                continue
            raw = holder.get().strip()
            try:
                values[name] = int(raw) if kind == "int" else float(raw)
            except ValueError:
                raise ValueError(name + " must be a number.") from None
        return values

    def tune_changed(self):
        # live tuning only for an active shader, debounced: every write makes Noctty recompile it
        if self.live_var.get() and self.tune_shader in self.shader_chain:
            if self.tune_job is not None:
                self.after_cancel(self.tune_job)
            self.tune_job = self.after(500, lambda: self.tune_apply(quiet=True))

    def tune_apply(self, quiet=False):
        self.tune_job = None
        name = self.tune_shader
        if not name:
            return
        path = self.shader_dir() / name
        try:
            values = self.tune_values()
            source = read_text(path)
            updated = update_shader_constants(source, values)
            if updated == source:
                if not quiet:
                    self.status_var.set("Shader unchanged")
                return
            if name not in self.shader_backed_up:
                backup_dir = self.config_path.parent / "backups" / "shaders"
                backup_dir.mkdir(parents=True, exist_ok=True)
                atomic_write(backup_dir / (Path(name).stem + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".glsl"), source)
                self.shader_backed_up.add(name)
            atomic_write(path, updated)
        except (OSError, ValueError) as error:
            messagebox.showerror("Tune shader", str(error))
            return
        if name in self.shader_chain:
            threading.Thread(target=self.cli.reload, daemon=True).start()
            self.status_var.set("Shader updated and Noctty reloaded: " + name)
        else:
            self.status_var.set("Shader updated: " + name + " (not active, so nothing to reload)")

    def tune_restore(self):
        name = self.tune_shader
        source = PACK_SHADERS / name if name else None
        if not source or not source.is_file():
            messagebox.showinfo("Restore shader", "There is no packaged version of this shader next to the editor.")
            return
        if not messagebox.askyesno("Restore shader", "Replace the installed " + name + " with the pack version?"):
            return
        try:
            atomic_write(self.shader_dir() / name, read_text(source))
        except OSError as error:
            messagebox.showerror("Restore shader", str(error))
            return
        self.build_tune_controls(name, read_text(self.shader_dir() / name))
        if name in self.shader_chain:
            threading.Thread(target=self.cli.reload, daemon=True).start()
        self.status_var.set("Restored the pack version of " + name)

    def tune_save_copy(self):
        name = self.tune_shader
        if not name:
            return
        dialog = ctk.CTkInputDialog(text="Name of the new shader (no extension):", title="Save shader as copy")
        new = re.sub(r"[^A-Za-z0-9._-]+", "-", (dialog.get_input() or "").strip()).strip("-.")
        if not new:
            return
        target = self.shader_dir() / (new + ".glsl")
        if target.exists():
            messagebox.showerror("Save shader as copy", target.name + " already exists.")
            return
        try:
            text = update_shader_constants(read_text(self.shader_dir() / name), self.tune_values())
            atomic_write(target, text)
        except (OSError, ValueError) as error:
            messagebox.showerror("Save shader as copy", str(error))
            return
        self.refresh_shader_list()
        if messagebox.askyesno("Save shader as copy", "Saved " + target.name + ". Use it instead of " + name + "?"):
            self.shader_focus = target.name
            self.set_chain([target.name if entry == name else entry for entry in self.shader_chain] or [target.name],
                           "Shader: " + target.name)
        else:
            self.status_var.set("Saved " + target.name + "; pick it in the list to use it")

    # ------------------------------------------------------------ all settings
    def refresh_all_keys(self):
        search = self.all_search_var.get().strip().lower()
        present = parse_config(self.model.config.text)
        keys = list(self.schema) + sorted(key for key in present if key not in self.schema)
        if self.all_only_set_var.get():
            keys = [key for key in keys if key in present]
        if search:
            keys = [key for key in keys if search in key or search in self.doc(key).lower()]
        self.all_keys = keys
        self.all_list.delete(0, "end")
        for key in keys:
            self.all_list.insert("end", ("\u25cf " if key in present else "  ") + key)
        if self.all_selected not in keys and keys and not self.all_selected:
            self.all_selected = keys[0]
            self.all_list.selection_set(0)
            self.all_picked()
        elif self.all_selected in keys:
            index = keys.index(self.all_selected)
            self.all_list.selection_set(index)
            self.all_list.see(index)

    def all_picked(self, keep_draft=False):
        selection = self.all_list.curselection()
        if selection and selection[0] < len(self.all_keys):
            key = self.all_keys[selection[0]]
        else:
            key = self.all_selected
        if not key:
            return
        disk = parse_config(self.model.config.text).get(key, [])
        current = self.all_value.get("1.0", "end").strip("\n")
        if keep_draft and key == self.all_selected and current != "\n".join(self.all_disk):
            return  # the user is typing a new value; do not clobber it
        self.all_selected = key
        self.all_disk = disk
        self.all_title_var.set(key)
        self.all_doc.configure(state="normal")
        self.all_doc.delete("1.0", "end")
        self.all_doc.insert("1.0", self.doc(key) or "No documentation (not a key Noctty lists).")
        self.all_doc.configure(state="disabled")
        default = self.schema.get(key, {}).get("default", [])
        choices = doc_choices(self.doc(key))
        self.all_default_var.set("Default: " + (" | ".join(default[:6]) + (" ..." if len(default) > 6 else "") if default else "(empty)")
                                 + (("\nValues: " + ", ".join(choices)) if choices else "")
                                 + ("\nThis key can be set several times, one value per line." if key in REPEATABLE_KEYS or len(default) > 1 else ""))
        self.all_value.delete("1.0", "end")
        self.all_value.insert("1.0", "\n".join(disk))

    def all_save(self, reset=False):
        key = self.all_selected
        if not key:
            return
        lines = [] if reset else [line.strip() for line in self.all_value.get("1.0", "end").splitlines() if line.strip()]
        repeatable = key in REPEATABLE_KEYS or len(self.schema.get(key, {}).get("default", [])) > 1
        if len(lines) > 1 and not repeatable:
            messagebox.showerror("All settings", key + " takes one value; Noctty would only use the last line.")
            return
        if key in self.fields and self.fields[key].dirty():
            if not messagebox.askyesno("All settings", "You have an unsaved edit of " + key + " on another page. Replace it?"):
                return
        self.settle_live()
        overwrite = False
        while True:
            try:
                result = self.model.apply({key: lines or None}, base={key: self.all_disk}, overwrite_external=overwrite)
                break
            except ConflictError:
                if not messagebox.askyesno("All settings", key + " changed on disk after you opened it. Overwrite it?"):
                    self.sync_fields(force_keys=[key])
                    self.all_picked()
                    return
                overwrite = True
            except (ConfigError, OSError, ValueError) as error:
                messagebox.showerror("All settings", str(error))
                return
        self.sync_fields(force_keys=[key])
        self.refresh_all_keys()
        self.all_picked()
        if not result["written"]:
            self.status_var.set(key + " is already set like that")
        else:
            reloaded = result["reload"] is not None and result["reload"].returncode == 0
            self.status_var.set(("Reset " if reset else "Saved ") + key + ("" if reloaded else "; Noctty did not reload"))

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
        return self.profile_items[index] if index is not None and index < len(self.profile_items) else None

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
        hidden = [ref for ref in self.profile_loaded.get("hidden", []) if ref not in shown or ref in self.profile_hidden]
        hidden += [ref for ref in refs if ref in self.profile_hidden and ref not in hidden]
        default = self.profile_default
        if default.startswith("user:") and default not in shown:
            default = ""
        return {
            "profiles": copy.deepcopy(profiles),
            "order": self.profile_loaded.get("order", []) if refs == self.profile_initial_refs else refs,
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
        self.profile_loaded["hidden"] = [ref for ref in self.profile_loaded.get("hidden", []) if ref != item["ref"]]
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
            self.set_backup_text("No backups yet. Save a change to create one.")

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
        if not messagebox.askyesno("Restore backup", "Replace the whole config with this backup?\n"
                                                     "The current config is backed up first, so this can be undone."):
            return
        try:
            self.status_var.set("Validating and restoring backup...")
            self.model.restore(entry["path"])
            self.sync_fields(force=True)
            self.refresh_backups()
            self.status_var.set("Backup restored")
        except (ConfigError, OSError) as error:
            self.status_var.set("Error")
            messagebox.showerror("Restore backup", str(error))

    # ------------------------------------------------------------ misc
    def browse_background_image(self, variable):
        chosen = filedialog.askopenfilename(title="Background image", filetypes=[("PNG or JPEG", "*.png *.jpg *.jpeg")])
        if chosen:
            variable.set(str(Path(chosen)))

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
        keys = self.refresh_dirty_state()
        if keys and not messagebox.askyesno("Unsaved changes", "Close without saving " + ", ".join(keys) + "?"):
            return
        self.destroy()


def main():
    parser = argparse.ArgumentParser(description="Edit Noctty settings with live preview, shaders, profiles and backups.")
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
