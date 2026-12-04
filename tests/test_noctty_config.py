import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from noctty_config import (
    BackupManager,
    ConflictError,
    cycle_choice,
    EditorModel,
    NocttyCLI,
    step_number,
    NocttyConfig,
    ValidationError,
    parse_theme_colors,
    read_text,
    resolve_theme_path,
    save_new_theme,
    theme_slug,
    update_theme_colors,
)


class FakeCLI:
    def __init__(self, valid=True, reload_code=0):
        self.valid = valid
        self.reload_code = reload_code
        self.validated = []

    def validate(self, path):
        self.validated.append(Path(path))
        return SimpleNamespace(returncode=0 if self.valid else 1, stdout="", stderr="bad config")

    def reload(self):
        return SimpleNamespace(returncode=self.reload_code, stdout="", stderr="")


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "config.ghostty"

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, text):
        self.path.write_bytes(text.encode("utf-8"))

    def test_patch_preserves_comments_repeated_keys_and_crlf(self):
        self.write("# keep\r\nfont-family = Old\r\nfont-family = Older\r\nkeybind = ctrl+t=new_tab\r\n")
        config = NocttyConfig(self.path)
        updated = config.updated({"font-family": "New Nerd Font"})
        self.assertIn("# keep\r\n", updated)
        self.assertIn("keybind = ctrl+t=new_tab\r\n", updated)
        self.assertNotIn("font-family = Old", updated)
        self.assertNotIn("font-family = Older", updated)
        self.assertEqual(updated.count("font-family = New Nerd Font"), 2)
        self.assertNotIn("\n", updated.replace("\r\n", ""))

    def test_patch_appends_missing_key(self):
        self.write("font-size = 14")
        config = NocttyConfig(self.path)
        updated = config.updated({"theme": "Dracula"})
        self.assertIn("font-size = 14\n", updated)
        self.assertIn("theme = Dracula\n", updated)

    def test_remove_key(self):
        self.write("theme = Dracula\nfont-size = 14\n")
        config = NocttyConfig(self.path)
        updated = config.updated({"theme": None})
        self.assertNotIn("theme =", updated)
        self.assertIn("font-size = 14", updated)

    def test_backup_retention(self):
        self.write("font-size = 14\n")
        manager = BackupManager(self.path, keep=2)
        for size in (14, 15, 16):
            manager.create("font-size = " + str(size) + "\n", ["font-size"])
        self.assertEqual(len(manager.list()), 2)
        self.assertEqual(read_text(manager.list()[0]["path"]), "font-size = 16\n")

    def test_invalid_candidate_does_not_replace_config(self):
        self.write("font-size = 14\n")
        model = EditorModel(self.path, FakeCLI(valid=False))
        with self.assertRaises(ValidationError):
            model.apply({"font-size": 18})
        self.assertEqual(read_text(self.path), "font-size = 14\n")
        self.assertEqual(model.backups.list(), [])

    def test_external_change_requires_resolution(self):
        self.write("font-size = 14\n")
        model = EditorModel(self.path, FakeCLI())
        self.write("font-size = 15\n")
        with self.assertRaises(ConflictError):
            model.apply({"font-size": 18})
        self.assertEqual(read_text(self.path), "font-size = 15\n")

    def test_apply_backs_up_and_reloads(self):
        self.write("# keep\nfont-size = 14\n")
        model = EditorModel(self.path, FakeCLI())
        result = model.apply({"font-size": 18})
        self.assertEqual(read_text(self.path), "# keep\nfont-size = 18\n")
        self.assertTrue(result["backup"].exists())
        self.assertEqual(result["reload"].returncode, 0)
        self.assertEqual(result["changed_keys"], ["font-size"])

    def test_apply_creates_missing_parent(self):
        nested = Path(self.temporary.name) / "nested" / "config.ghostty"
        model = EditorModel(nested, FakeCLI())
        model.apply({"font-size": 18}, reload=False)
        self.assertEqual(read_text(nested), "font-size = 18\n")

    def test_save_without_reload(self):
        self.write("font-size = 14\n")
        cli = FakeCLI()
        model = EditorModel(self.path, cli)
        result = model.apply({"font-size": 18}, reload=False)
        self.assertIsNone(result["reload"])
        self.assertEqual(read_text(self.path), "font-size = 18\n")

    def test_restore_creates_recovery_point(self):
        self.write("font-size = 14\n")
        model = EditorModel(self.path, FakeCLI())
        backup = model.backups.create("font-size = 12\n", ["font-size"])
        model.apply({"font-size": 18})
        result = model.restore(backup)
        self.assertEqual(read_text(self.path), "font-size = 12\n")
        self.assertTrue(result["backup"].exists())


class ThemeTests(unittest.TestCase):
    def test_parse_theme_colors(self):
        text = (
            "# theme\r\n"
            "background = #112233\r\n"
            "foreground = abcdef\r\n"
            "cursor-color = #C4206F\r\n"
            "palette = 0=#010101\r\n"
            "palette = 15 = #F0F0F0\r\n"
        )
        colors = parse_theme_colors(text)
        self.assertEqual(colors["background"], "#112233")
        self.assertEqual(colors["foreground"], "#ABCDEF")
        self.assertEqual(colors["cursor-color"], "#C4206F")
        self.assertEqual(colors["palette-0"], "#010101")
        self.assertEqual(colors["palette-15"], "#F0F0F0")

    def test_update_theme_colors_preserves_unrelated_lines(self):
        text = "# keep\r\nfont-size = 14\r\nbackground = #000000\r\npalette = 3=#333333\r\n"
        updated = update_theme_colors(text, {"background": "#AABBCC", "palette-3": "#123456"})
        self.assertIn("# keep\r\n", updated)
        self.assertIn("font-size = 14\r\n", updated)
        self.assertIn("background = #AABBCC\r\n", updated)
        self.assertIn("palette = 3=#123456\r\n", updated)
        self.assertNotIn("\n", updated.replace("\r\n", ""))

    def test_theme_slug_rejects_path_separators(self):
        self.assertEqual(theme_slug("My New Theme"), "My-New-Theme")
        self.assertEqual(theme_slug("Dracula+"), "Dracula+")
        with self.assertRaises(ValueError):
            theme_slug("../bad")
        with self.assertRaises(ValueError):
            theme_slug("///")

    def test_save_new_theme_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_bytes(b"background = #000000\npalette = 0=#111111\n")
            themes = root / "themes"
            colors = parse_theme_colors(read_text(source))
            colors["background"] = "#AABBCC"
            path, slug = save_new_theme(source, colors, "My Theme", themes)
            self.assertEqual(slug, "My-Theme")
            self.assertEqual(path, themes / "My-Theme")
            self.assertEqual(read_text(source), "background = #000000\npalette = 0=#111111\n")
            with self.assertRaises(FileExistsError):
                save_new_theme(source, colors, "My Theme", themes)

    def test_save_new_theme_detects_dotted_ghostty_collision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_bytes(b"background = #000000\n")
            themes = root / "themes"
            themes.mkdir()
            (themes / "My.Theme.ghostty").write_bytes(b"background = #111111\n")
            with self.assertRaises(FileExistsError):
                save_new_theme(source, parse_theme_colors(read_text(source)), "My.Theme", themes)

    def test_resolve_theme_path_checks_user_then_bundled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "noctty" / "config.ghostty"
            command = root / "noctty-install" / "noctty.com"
            bundled = command.parent / "share" / "ghostty" / "themes" / "Dracula"
            bundled.parent.mkdir(parents=True)
            bundled.write_text("background = #000000\n", encoding="utf-8")
            self.assertEqual(resolve_theme_path("Dracula", config, command), bundled)
            user = config.parent / "themes" / "Dracula"
            user.parent.mkdir(parents=True)
            user.write_text("background = #111111\n", encoding="utf-8")
            self.assertEqual(resolve_theme_path("Dracula", config, command), user)


class NumberStepTests(unittest.TestCase):
    def test_increments_and_clamps(self):
        self.assertEqual(step_number("14", 1, 6, 72), 15)
        self.assertEqual(step_number("72", 1, 6, 72), 72)
        self.assertEqual(step_number("6", -1, 6, 72), 6)

    def test_invalid_value_uses_direction(self):
        self.assertEqual(step_number("bad", 1, 6, 72), 7)
        self.assertEqual(step_number("bad", -1, 6, 72), 71)


class ChoiceTests(unittest.TestCase):
    def test_forward_wraps_to_first(self):
        self.assertEqual(cycle_choice(["A", "B", "C"], "C", 1), "A")

    def test_backward_wraps_to_last(self):
        self.assertEqual(cycle_choice(["A", "B", "C"], "A", -1), "C")

    def test_unknown_current_uses_direction(self):
        self.assertEqual(cycle_choice(["A", "B"], "missing", 1), "A")
        self.assertEqual(cycle_choice(["A", "B"], "missing", -1), "B")


class CliParsingTests(unittest.TestCase):
    def test_font_parser_uses_family_lines(self):
        cli = NocttyCLI("noctty")
        result = SimpleNamespace(
            returncode=0,
            stdout="\x1b[31mFantasqueSansM Nerd Font\x1b[0m\n  FantasqueSansM Nerd Font\n\nJetBrainsMono Nerd Font Mono\n  JetBrainsMono Nerd Font Mono Bold\n",
            stderr="",
        )
        with patch.object(cli, "run", return_value=result):
            self.assertEqual(cli.list_fonts(), ["FantasqueSansM Nerd Font", "JetBrainsMono Nerd Font Mono"])

    def test_validate_uses_equals_form_for_config_file(self):
        cli = NocttyCLI("noctty")
        result = SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.object(cli, "run", return_value=result) as run:
            cli.validate(r"C:\temp\config.ghostty")
            run.assert_called_once_with(["+validate-config", "--config-file=C:\\temp\\config.ghostty"])

    def test_theme_parser_removes_source_suffix(self):
        cli = NocttyCLI("noctty")
        result = SimpleNamespace(returncode=0, stdout="wt-cobalt-neon (user)\nDracula (resources)\n", stderr="")
        with patch.object(cli, "run", return_value=result):
            self.assertEqual(cli.list_themes(), ["wt-cobalt-neon", "Dracula"])


if __name__ == "__main__":
    unittest.main()
