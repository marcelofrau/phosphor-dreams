import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path


# Keys Ghostty/Noctty accept several times; every line counts, so they are edited as a list.
REPEATABLE_KEYS = {
    "font-family", "font-family-bold", "font-family-italic", "font-family-bold-italic",
    "font-feature", "font-variation", "font-variation-bold", "font-variation-italic",
    "font-variation-bold-italic", "font-codepoint-map", "custom-shader", "keybind", "palette", "env",
    "config-file", "link", "command-palette-entry", "clipboard-codepoint-map",
    "profile-order", "profile-hidden",
}

# Fallback defaults when `noctty +show-config --default` is unavailable: writing an absent key at its default is noise
OPTIONAL_DEFAULTS = {
    "cursor-click-to-move": "true",
    "background-image-opacity": "1",
    "background-image-fit": "contain",
    "background-image-position": "center",
    "background-image-repeat": "false",
    "minimum-contrast": "1",
    "font-thicken": "false",
    "font-thicken-strength": "255",
    "faint-opacity": "0.5",
    "alpha-blending": "linear-corrected",
    "window-vsync": "true",
    "window-padding-balance": "false",
    "window-padding-color": "background",
    "palette-generate": "false",
    "palette-harmonious": "false",
}

THEME_SPECIAL_COLORS = (
    "background",
    "foreground",
    "cursor-color",
    "cursor-text",
    "selection-background",
    "selection-foreground",
)

ANSI_COLOR_NAMES = (
    "Black",
    "Red",
    "Green",
    "Yellow",
    "Blue",
    "Purple",
    "Cyan",
    "White",
    "Bright Black",
    "Bright Red",
    "Bright Green",
    "Bright Yellow",
    "Bright Blue",
    "Bright Purple",
    "Bright Cyan",
    "Bright White",
)

THEME_DEFAULT_COLORS = {
    "background": "#000000",
    "foreground": "#FFFFFF",
    "cursor-color": "#FFFFFF",
    "cursor-text": "#000000",
    "selection-background": "#44475A",
    "selection-foreground": "#FFFFFF",
}

ANSI_DEFAULT_COLORS = (
    "#000000", "#CD0000", "#00CD00", "#CDCD00",
    "#0000EE", "#CD00CD", "#00CDCD", "#E5E5E5",
    "#7F7F7F", "#FF0000", "#00FF00", "#FFFF00",
    "#5C5CFF", "#FF00FF", "#00FFFF", "#FFFFFF",
)

ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


class ConfigError(Exception):
    pass


class ValidationError(ConfigError):
    pass


class ConflictError(ConfigError):
    pass


def read_text(path):
    return Path(path).read_bytes().decode("utf-8-sig")


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strip_ansi(text):
    return ANSI_ESCAPE.sub("", text)


def cycle_choice(values, current, direction):
    values = list(values)
    if not values:
        return current
    try:
        index = values.index(current)
    except ValueError:
        index = -1 if direction > 0 else 0
    return values[(index + direction) % len(values)]


def step_number(value, direction, minimum, maximum):
    try:
        current = int(value)
    except (TypeError, ValueError):
        current = minimum if direction > 0 else maximum
    return max(minimum, min(maximum, current + direction))


def normalize_hex(value, fallback="#000000"):
    value = str(value).strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", value):
        value = "#" + "".join(character * 2 for character in value[1:])
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        return value.upper()
    if re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        return "#" + value.upper()
    return fallback


def parse_theme_colors(text):
    colors = dict(THEME_DEFAULT_COLORS)
    for index, value in enumerate(ANSI_DEFAULT_COLORS):
        colors["palette-" + str(index)] = value

    for key in THEME_SPECIAL_COLORS:
        pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=\s*(.*?)\s*$", re.MULTILINE)
        matches = pattern.findall(text)
        if matches:
            colors[key] = normalize_hex(matches[-1], colors[key])

    pattern = re.compile(r"^\s*palette\s*=\s*(\d+)\s*=\s*(.*?)\s*$", re.MULTILINE)
    for index, value in pattern.findall(text):
        index = int(index)
        if 0 <= index <= 15:
            colors["palette-" + str(index)] = normalize_hex(value, colors["palette-" + str(index)])
    return colors


def update_theme_colors(text, colors):
    newline = "\r\n" if "\r\n" in text else "\n"

    def set_line(source, prefix, value):
        pattern = re.compile(
            r"^(\s*" + re.escape(prefix) + r"\s*=\s*)([^\r\n]*)(\r\n|\n|\r|$)",
            re.MULTILINE,
        )

        def replace(match):
            return match.group(1) + value + (match.group(3) or newline)

        source, count = pattern.subn(replace, source)
        if count == 0:
            if source and not source.endswith(("\n", "\r")):
                source += newline
            source += prefix + " = " + value + newline
        return source

    for key, value in colors.items():
        if key in THEME_SPECIAL_COLORS:
            text = set_line(text, key, normalize_hex(value, THEME_DEFAULT_COLORS[key]))
            continue
        if key.startswith("palette-"):
            index = int(key.split("-", 1)[1])
            if 0 <= index <= 15:
                pattern = re.compile(
                    r"^(\s*palette\s*=\s*" + str(index) + r"\s*=\s*)([^\r\n]*)(\r\n|\n|\r|$)",
                    re.MULTILINE,
                )

                def replace_palette(match):
                    return match.group(1) + normalize_hex(value, ANSI_DEFAULT_COLORS[index]) + (match.group(3) or newline)

                text, count = pattern.subn(replace_palette, text)
                if count == 0:
                    if text and not text.endswith(("\n", "\r")):
                        text += newline
                    text += "palette = " + str(index) + "=" + normalize_hex(value, ANSI_DEFAULT_COLORS[index]) + newline
            continue
        raise ValueError("Unknown theme color key: " + key)
    return text


def theme_slug(name):
    name = str(name).strip()
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise ValueError("Theme name must not be empty or contain path separators.")
    slug = re.sub(r"[^A-Za-z0-9+._-]+", "-", name)
    slug = re.sub(r"-+", "-", slug).strip("-._")
    if not slug:
        raise ValueError("Theme name has no valid characters.")
    if len(slug) > 64:
        raise ValueError("Theme name must be at most 64 characters.")
    return slug


def resolve_theme_path(name, config_path, noctty_command):
    name = str(name).strip()
    direct = Path(name)
    if direct.is_absolute():
        if direct.is_file():
            return direct
        raise FileNotFoundError("Theme file not found: " + str(direct))

    config_path = Path(config_path)
    command = Path(noctty_command)
    candidates = [
        config_path.parent / "themes" / name,
        config_path.parent / "themes" / (name + ".ghostty"),
        command.parent / "share" / "ghostty" / "themes" / name,
        Path.home() / ".config" / "ghostty" / "themes" / name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("Theme file not found: " + name)


def save_new_theme(source_path, colors, name, themes_dir):
    slug = theme_slug(name)
    themes_dir = Path(themes_dir)
    themes_dir.mkdir(parents=True, exist_ok=True)
    target = themes_dir / slug
    if target.exists() or Path(str(target) + ".ghostty").exists():
        raise FileExistsError("Theme already exists: " + slug)
    candidate = update_theme_colors(read_text(source_path), colors)
    atomic_write(target, candidate)
    return target, slug


def detect_newline(text):
    # majority wins: one stray CRLF in an LF file must not turn every rewritten line into CRLF
    return "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"


_PROFILE_LINE = re.compile(
    r"^\s*(profile-(?:command|name|working-directory|env))\s*=\s*([^:\r\n]*?)\s*:\s?([^\r\n]*?)\s*(\r\n|\n|\r)?$"
)
PROFILE_FIELDS = (
    ("command", "profile-command"),
    ("name", "profile-name"),
    ("cwd", "profile-working-directory"),
)


def _profile_line(line):
    """(key, id, rest) for a `profile-* = id: rest` line, else None."""
    match = _PROFILE_LINE.match(line)
    return (match.group(1), match.group(2), match.group(3)) if match else None


def parse_profiles(text):
    """User-defined profiles in definition order: id, command, name, cwd, env (list)."""
    profiles = {}
    for line in text.splitlines():
        parsed = _profile_line(line)
        if not parsed:
            continue
        key, pid, rest = parsed
        if key == "profile-command":
            if not rest:  # `profile-command = id:` removes the profile
                profiles.pop(pid, None)
            else:
                profiles.setdefault(pid, {"id": pid, "command": "", "name": "", "cwd": "", "env": []})["command"] = rest
        elif pid in profiles:
            if key == "profile-env":
                profiles[pid]["env"].append(rest)
            elif key == "profile-name":
                profiles[pid]["name"] = rest
            else:
                profiles[pid]["cwd"] = rest
    return list(profiles.values())


def parse_profile_lists(text):
    """Values of the repeated profile-order / profile-hidden keys and default-profile."""
    def values(key):
        found = re.findall(r"^\s*" + re.escape(key) + r"\s*=\s*(.*?)\s*$", text, re.MULTILINE)
        return [value for value in found if value]

    default = values("default-profile")
    return {"order": values("profile-order"), "hidden": values("profile-hidden"), "default": default[-1] if default else ""}


def _set_repeated(lines, key, values, newline):
    """Put `values` as `key = value` lines at the first existing spot of `key`; drop the other lines."""
    pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    found = [index for index, line in enumerate(lines) if pattern.match(line)]
    new_lines = [key + " = " + value + newline for value in values]
    if not found:
        if new_lines and lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        lines.extend(new_lines)
        return
    for index in reversed(found[1:]):
        del lines[index]
    lines[found[0]:found[0] + 1] = new_lines


def _profile_indexes(lines, pid, key=None):
    return [
        index for index, line in enumerate(lines)
        if (parsed := _profile_line(line)) and parsed[1] == pid and (key is None or parsed[0] == key)
    ]


def apply_profiles(text, profiles, order, hidden, default):
    """Rewrite profile-* lines in place; unrelated lines, comments and spacing stay untouched."""
    newline = detect_newline(text)
    lines = text.splitlines(keepends=True)
    old_ids = [profile["id"] for profile in parse_profiles(text)]
    new_ids = [profile["id"] for profile in profiles]

    for pid in old_ids:
        if pid not in new_ids:
            for index in reversed(_profile_indexes(lines, pid)):
                del lines[index]

    for profile in profiles:
        pid = profile["id"]
        if pid not in old_ids:
            continue
        fields = [(PROFILE_FIELDS[0][1], [profile["command"]])]
        fields += [(key, [profile[name]] if profile[name] else []) for name, key in PROFILE_FIELDS[1:]]
        fields.append(("profile-env", list(profile["env"])))
        for key, values in fields:
            existing = _profile_indexes(lines, pid, key)
            new_lines = [key + " = " + pid + ": " + value + newline for value in values]
            if existing:
                for index in reversed(existing[1:]):
                    del lines[index]
                lines[existing[0]:existing[0] + 1] = new_lines
            elif new_lines:
                last = _profile_indexes(lines, pid)[-1]
                lines[last + 1:last + 1] = new_lines

    added = [profile for profile in profiles if profile["id"] not in old_ids]
    if added:
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        lines.append(newline)
        for profile in added:
            pid = profile["id"]
            lines.append("profile-command = " + pid + ": " + profile["command"] + newline)
            for name, key in PROFILE_FIELDS[1:]:
                if profile[name]:
                    lines.append(key + " = " + pid + ": " + profile[name] + newline)
            lines.extend("profile-env = " + pid + ": " + value + newline for value in profile["env"])

    _set_repeated(lines, "profile-order", order, newline)
    _set_repeated(lines, "profile-hidden", hidden, newline)
    _set_repeated(lines, "default-profile", [default] if default else [], newline)
    return "".join(lines)


def list_shaders(config_path):
    shaders = Path(config_path).parent / "shaders"
    return sorted(path for path in shaders.glob("*.glsl")) if shaders.is_dir() else []


_SHADER_CONST = re.compile(
    r"^(?P<head>const\s+(?P<type>float|int|vec3)\s+(?P<name>[A-Z][A-Z0-9_]*)\s*=\s*)"
    r"(?P<value>vec3\s*\([^;]*\)|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
    r"(?P<tail>\s*;[ \t]*(?://[ \t]?(?P<comment>[^\r\n]*))?)$",
    re.MULTILINE,
)


def shader_info(text):
    """Description (leading // comment block) and whether the shader animates by itself."""
    lines = []
    for line in text.splitlines():
        if not line.startswith("//"):
            break
        lines.append(line[2:].strip())
    description = " ".join(line for line in lines if line)
    animated = "custom-shader-animation = true" in description or re.search(r"\biTime\b", text) is not None
    return {"description": description, "animated": animated}


def shader_constants(text):
    """Top-level `const float|int|vec3 NAME = literal; // comment` lines, in file order (not the ones inside functions)."""
    constants = []
    for match in _SHADER_CONST.finditer(text):
        value = match.group("value")
        if match.group("type") == "vec3":
            parts = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", value[value.index("("):])
            if len(parts) == 1:
                parts *= 3
            if len(parts) != 3:
                continue
            value = tuple(float(part) for part in parts)
        elif match.group("type") == "int":
            if not re.fullmatch(r"[-+]?\d+", value):
                continue
            value = int(value)
        else:
            value = float(value)
        constants.append({"name": match.group("name"), "type": match.group("type"), "value": value,
                          "comment": (match.group("comment") or "").strip()})
    return constants


def glsl_float(value):
    text = format(float(value), ".4f").rstrip("0")
    return text + "0" if text.endswith(".") else text


def update_shader_constants(text, values):
    """Rewrite the literal of each named constant; everything else (comments, spacing, code) stays."""
    def replace(match):
        name = match.group("name")
        if name not in values:
            return match.group(0)
        kind, value = match.group("type"), values[name]
        if kind == "vec3":
            literal = "vec3(" + ", ".join(glsl_float(part) for part in value) + ")"
        elif kind == "int":
            literal = str(int(value))
        else:
            literal = glsl_float(value)
        return match.group("head") + literal + match.group("tail")

    return _SHADER_CONST.sub(replace, text)


_KEY_LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9-]*)\s*=\s*(.*?)\s*$")


def unquote(value):
    value = value.strip()
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == '"' else value


def parse_config(text):
    """{key: [values]} in file order. An empty value resets the key, as Noctty does."""
    values = {}
    for line in text.splitlines():
        match = _KEY_LINE.match(line)
        if not match:
            continue
        key, value = match.group(1), unquote(match.group(2))
        if value == "":
            values[key] = []
        elif key in REPEATABLE_KEYS or key.startswith("profile-"):
            values.setdefault(key, []).append(value)
        else:
            values[key] = [value]
    return values


def as_values(value):
    """Normalise an update value: None or [] removes the key, a scalar is one line, a list is several."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


def _normal(value):
    value = unquote(str(value))
    try:
        return repr(float(value)) if value.strip().lower() not in ("nan", "inf", "-inf", "infinity") else value
    except ValueError:
        return value.lower() if value.lower() in ("true", "false") else value


def same_values(a, b):
    """Equal as Noctty reads them: `1`, `1.0` and `"1"` are the same value."""
    a, b = as_values(a), as_values(b)
    return len(a) == len(b) and all(_normal(x) == _normal(y) for x, y in zip(a, b))


def set_values(text, key, values):
    """Put `values` where `key` first appears, drop its other lines, or append when absent. [] removes it."""
    newline = detect_newline(text)
    lines = text.splitlines(keepends=True)
    _set_repeated(lines, key, as_values(values), newline)
    return "".join(lines)


def parse_schema(text):
    """`noctty +show-config --default --docs` -> {key: {"default": [values], "doc": text}} in docs order."""
    schema = {}
    doc = []
    in_values = False
    for line in text.splitlines():
        if line.startswith("#"):
            if in_values:
                doc, in_values = [], False
            doc.append(line[2:] if line.startswith("# ") else line[1:])
            continue
        match = _KEY_LINE.match(line)
        if match:
            entry = schema.setdefault(match.group(1), {"default": [], "doc": "\n".join(doc).strip()})
            if match.group(2):
                entry["default"].append(unquote(match.group(2)))
            in_values = True
        elif not line.strip():
            doc, in_values = [], False
    return schema


class NocttyConfig:
    def __init__(self, path):
        self.path = Path(path)
        self.text = ""
        self.newline = "\n"
        self.loaded_hash = ""
        self.load()

    def load(self):
        if self.path.exists():
            data = self.path.read_bytes()
            self.text = data.decode("utf-8-sig")
            self.loaded_hash = hashlib.sha256(data).hexdigest()
        else:
            self.text = ""
            self.loaded_hash = ""
        self.newline = detect_newline(self.text)
        return self.text

    def values(self, key):
        return parse_config(self.text).get(key, [])

    def get(self, key, default=""):
        values = self.values(key)
        return values[-1] if values else default

    def profiles(self):
        return parse_profiles(self.text)

    def profile_lists(self):
        return parse_profile_lists(self.text)

    def updated(self, updates, profile_state=None, defaults=None):
        return merge_updates(self.text, updates, profile_state, defaults)[0]


def merge_updates(text, updates, profile_state=None, defaults=None):
    """Apply `updates` onto `text`, touching only keys whose value really changes. Returns (text, changed keys)."""
    defaults = defaults or {}
    current = parse_config(text)
    changed = []
    for key, value in updates.items():
        values = as_values(value)
        present = current.get(key)
        if present is None:
            if not values:
                continue  # nothing to remove
            default = defaults.get(key, as_values(OPTIONAL_DEFAULTS[key]) if key in OPTIONAL_DEFAULTS else None)
            if default is not None and same_values(values, default):
                continue  # absent and at its default: writing it is noise
        elif same_values(present, values):
            continue
        text = set_values(text, key, values)
        changed.append(key)
    if profile_state:
        profiled = apply_profiles(text, **profile_state)
        if profiled != text:
            text = profiled
            changed.append("profiles")
    return text, changed


def _profile_summary(text):
    return json.dumps({"profiles": parse_profiles(text), **parse_profile_lists(text)}, sort_keys=True)


class NocttyCLI:
    def __init__(self, command):
        self.command = str(command)

    def run(self, arguments, timeout=20):
        return subprocess.run(
            [self.command, *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    @staticmethod
    def output(result):
        return (result.stdout or "") + (result.stderr or "")

    def list_fonts(self):
        result = self.run(["+list-fonts"], timeout=120)
        if result.returncode != 0:
            raise ConfigError(self.output(result).strip())
        families = []
        for line in strip_ansi(result.stdout).splitlines():
            if not line.strip() or line[0].isspace():
                continue
            family = line.strip()
            if family not in families:
                families.append(family)
        return families

    def list_themes(self):
        result = self.run(["+list-themes"])
        if result.returncode != 0:
            raise ConfigError(self.output(result).strip())
        themes = []
        for line in strip_ansi(result.stdout).splitlines():
            name = line.strip()
            name = re.sub(r" \((?:user|resources)\)$", "", name)
            if name and name not in themes:
                themes.append(name)
        return themes

    def schema(self):
        result = self.run(["+show-config", "--default", "--docs"])
        if result.returncode != 0:
            raise ConfigError(self.output(result).strip())
        return parse_schema(strip_ansi(result.stdout))

    def validate(self, config_path):
        return self.run(["+validate-config", "--config-file=" + str(config_path)])

    def reload(self):
        return self.run(["+perform-action", "reload_config"])

    def list_windows(self):
        return self.run(["+list-windows"])


class BackupManager:
    def __init__(self, config_path, keep=20):
        self.config_path = Path(config_path)
        self.directory = self.config_path.parent / "backups" / "config-editor"
        self.keep = keep

    def create(self, text, changed_keys):
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        config_path = self.directory / ("config-" + stamp + ".ghostty")
        metadata_path = config_path.with_suffix(".json")
        metadata = {
            "created": datetime.now().astimezone().isoformat(),
            "changed_keys": list(changed_keys),
            "source_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
        atomic_write(config_path, text)
        atomic_write(metadata_path, json.dumps(metadata, indent=2) + "\n")
        self.prune()
        return config_path

    def list(self):
        if not self.directory.exists():
            return []
        entries = []
        for path in self.directory.glob("config-*.ghostty"):
            metadata_path = path.with_suffix(".json")
            metadata = {}
            if metadata_path.exists():
                try:
                    metadata = json.loads(read_text(metadata_path))
                except (OSError, ValueError):
                    metadata = {}
            entries.append({
                "path": path,
                "name": path.name,
                "created": metadata.get("created", datetime.fromtimestamp(path.stat().st_mtime).isoformat()),
                "changed_keys": metadata.get("changed_keys", []),
            })
        return sorted(entries, key=lambda entry: entry["path"].stat().st_mtime, reverse=True)

    def read(self, path):
        return read_text(path)

    def prune(self):
        entries = self.list()
        for entry in entries[self.keep:]:
            entry["path"].unlink(missing_ok=True)
            entry["path"].with_suffix(".json").unlink(missing_ok=True)


class EditorModel:
    """Edits the config file in place, merging with changes made meanwhile by Noctty Settings or a text editor.

    The GUI passes the values it started from (`base`). A key the GUI changed that also changed on disk is a
    conflict; every other disk change is kept, because the new text is always built from the file as it is now.
    """

    def __init__(self, config_path, cli, keep=20):
        self.config = NocttyConfig(config_path)
        self.cli = cli
        self.backups = BackupManager(config_path, keep=keep)
        self.defaults = {}

    def reload(self):
        self.config.load()

    def disk_hash(self):
        return file_hash(self.config.path) if self.config.path.exists() else ""

    def external_changed(self):
        return self.disk_hash() != self.config.loaded_hash

    def conflicts(self, updates, base=None, profile_state=None, base_text=None):
        """Keys changed both here (relative to `base`) and on disk since the editor read them."""
        disk_text = read_text(self.config.path) if self.config.path.exists() else ""
        loaded = parse_config(self.config.text if base_text is None else base_text)
        disk = parse_config(disk_text)
        base = base if base is not None else {}
        keys = []
        for key, value in updates.items():
            start = base[key] if key in base else loaded.get(key, [])
            now = disk.get(key, [])
            if not same_values(now, start) and not same_values(now, value):
                keys.append(key)
        if profile_state and _profile_summary(disk_text) != _profile_summary(self.config.text if base_text is None else base_text):
            if apply_profiles(disk_text, **profile_state) != disk_text:
                keys.append("profiles")
        return keys

    def validate_text(self, text):
        self.config.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            prefix="noctty-config-candidate-",
            suffix=".ghostty",
            dir=str(self.config.path.parent),
        )
        os.close(descriptor)
        temporary = Path(temporary)
        try:
            atomic_write(temporary, text)
            result = self.cli.validate(temporary)
            if result.returncode != 0:
                output = NocttyCLI.output(result).strip()
                raise ValidationError(output or "Noctty rejected the candidate configuration.")
            return result
        finally:
            temporary.unlink(missing_ok=True)

    def write_candidate(self, text, changed_keys, expected_hash, backup=True):
        self.validate_text(text)
        if self.disk_hash() != expected_hash:  # someone wrote while noctty validated: merge again
            raise _Retry()
        current_text = read_text(self.config.path) if self.config.path.exists() else ""
        backup = self.backups.create(current_text, changed_keys) if current_text and backup else None
        atomic_write(self.config.path, text)
        self.config.load()
        return backup

    def apply(self, updates, overwrite_external=False, reload=True, profile_state=None, backup=True, base=None, base_text=None):
        """Merge `updates` ({key: value, list or None}) into the file on disk; write only what changes."""
        for _attempt in range(3):
            if not overwrite_external:
                conflicts = self.conflicts(updates, base, profile_state, base_text)
                if conflicts:
                    error = ConflictError("Changed on disk and in this editor: " + ", ".join(conflicts))
                    error.keys = conflicts
                    raise error
            expected_hash = self.disk_hash()
            disk_text = read_text(self.config.path) if self.config.path.exists() else ""
            candidate, changed_keys = merge_updates(disk_text, updates, profile_state, self.defaults)
            if candidate == disk_text:
                self.config.load()
                return {"backup": None, "reload": None, "changed_keys": [], "written": False}
            try:
                written_backup = self.write_candidate(candidate, changed_keys, expected_hash, backup)
            except _Retry:
                continue
            reload_result = self.cli.reload() if reload else None
            return {"backup": written_backup, "reload": reload_result, "changed_keys": changed_keys, "written": True}
        raise ConflictError("The config file keeps changing; try again.")

    def restore(self, backup_path):
        candidate = self.backups.read(backup_path)
        old, new = parse_config(self.config.text), parse_config(candidate)
        changed_keys = sorted(key for key in set(old) | set(new) if not same_values(old.get(key, []), new.get(key, [])))
        self.validate_text(candidate)
        current_text = read_text(self.config.path) if self.config.path.exists() else ""
        backup = self.backups.create(current_text, changed_keys) if current_text else None
        atomic_write(self.config.path, candidate)
        self.config.load()
        reload_result = self.cli.reload()
        return {"backup": backup, "reload": reload_result, "changed_keys": changed_keys}


class _Retry(Exception):
    pass
