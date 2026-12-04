import tempfile
import unittest
from pathlib import Path

from noctty_config import EditorModel, apply_profiles, parse_profile_lists, parse_profiles, read_text
from tests.test_noctty_config import FakeCLI

PROFILE_TEXT = (
    "# profiles\n"
    "default-profile = user:a\n"
    "profile-order = user:a\n"
    "profile-order = user:b\n"
    "profile-order = pwsh.exe\n"
    "profile-hidden = cmd.exe\n"
    "\n"
    'profile-command = a: pwsh.exe -NoLogo -Command "cd C:\\x"\n'
    "profile-name = a: Alpha\n"
    "profile-working-directory = a: %USERPROFILE%\n"
    "\n"
    "profile-command = b: wsl.exe -d Ubuntu\n"
    "profile-env = b: K=1\n"
    "font-size = 14\n"
)


def state(text, **changes):
    data = {"profiles": parse_profiles(text), **parse_profile_lists(text)}
    data.update(changes)
    return data


class ProfileTests(unittest.TestCase):
    def test_parse(self):
        profiles = parse_profiles(PROFILE_TEXT)
        self.assertEqual([p["id"] for p in profiles], ["a", "b"])
        self.assertEqual(profiles[0]["command"], 'pwsh.exe -NoLogo -Command "cd C:\\x"')
        self.assertEqual(profiles[0]["name"], "Alpha")
        self.assertEqual(profiles[1]["env"], ["K=1"])
        lists = parse_profile_lists(PROFILE_TEXT)
        self.assertEqual(lists["order"], ["user:a", "user:b", "pwsh.exe"])
        self.assertEqual((lists["hidden"], lists["default"]), (["cmd.exe"], "user:a"))

    def test_removal_line_drops_profile(self):
        self.assertEqual(parse_profiles("profile-command = a: cmd.exe\nprofile-command = a:\n"), [])

    def test_roundtrip_without_changes_is_identical(self):
        self.assertEqual(apply_profiles(PROFILE_TEXT, **state(PROFILE_TEXT)), PROFILE_TEXT)

    def test_edit_fields_in_place(self):
        data = state(PROFILE_TEXT)
        data["profiles"][0]["name"] = ""  # field removed
        data["profiles"][1]["name"] = "Bravo"  # field added after the profile's last line
        data["profiles"][1]["env"] = ["K=2", "L=3"]
        out = apply_profiles(PROFILE_TEXT, **data)
        self.assertNotIn("profile-name = a:", out)
        self.assertIn("profile-name = b: Bravo\n", out)
        self.assertEqual(parse_profiles(out)[1]["env"], ["K=2", "L=3"])
        self.assertTrue(out.endswith("font-size = 14\n"))

    def test_add_and_delete_profile(self):
        data = state(PROFILE_TEXT)
        data["profiles"] = [data["profiles"][1], {"id": "c", "command": "cmd.exe", "name": "C", "cwd": "", "env": []}]
        out = apply_profiles(PROFILE_TEXT, **data)
        self.assertEqual([p["id"] for p in parse_profiles(out)], ["b", "c"])
        self.assertNotIn("Alpha", out)
        self.assertIn("profile-name = c: C\n", out)

    def test_lists_rewritten_in_first_position(self):
        out = apply_profiles(PROFILE_TEXT, **state(PROFILE_TEXT, order=["pwsh.exe", "user:a"], hidden=[], default=""))
        self.assertLess(out.index("# profiles"), out.index("profile-order = pwsh.exe"))
        self.assertNotIn("profile-hidden", out)
        self.assertNotIn("default-profile", out)
        self.assertEqual(parse_profile_lists(out)["order"], ["pwsh.exe", "user:a"])

    def test_crlf_preserved(self):
        text = PROFILE_TEXT.replace("\n", "\r\n")
        data = state(text)
        data["profiles"][1]["name"] = "Bravo"
        out = apply_profiles(text, **data)
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_model_apply_reports_profiles_and_validates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.ghostty"
            path.write_bytes(PROFILE_TEXT.encode("utf-8"))
            cli = FakeCLI()
            result = EditorModel(path, cli).apply({}, profile_state=state(PROFILE_TEXT, default=""))
            self.assertIn("profiles", result["changed_keys"])
            self.assertNotIn("default-profile", read_text(path))
            self.assertEqual(len(cli.validated), 1)

    def test_live_apply_can_skip_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.ghostty"
            path.write_bytes(b"font-size = 14\n")
            model = EditorModel(path, FakeCLI())
            self.assertIsNone(model.apply({"font-size": 15}, backup=False)["backup"])
            self.assertEqual(model.backups.list(), [])


class OptionalKeyTests(unittest.TestCase):
    def test_default_valued_absent_key_is_not_written_but_present_one_is_updated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.ghostty"
            path.write_bytes(b"font-size = 14\nwindow-vsync = false\n")
            EditorModel(path, FakeCLI()).apply({
                "minimum-contrast": "1",  # absent + default: skipped
                "faint-opacity": "0.7",  # absent + not default: written
                "window-vsync": "true",  # present: updated even though it is the default
                "background-image": None,  # absent + None: nothing to remove
            })
            text = read_text(path)
            self.assertNotIn("minimum-contrast", text)
            self.assertIn("faint-opacity = 0.7", text)
            self.assertIn("window-vsync = true", text)
            self.assertNotIn("background-image", text)


if __name__ == "__main__":
    unittest.main()
