import contextlib
import io
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import setup_pi


class SetupTests(unittest.TestCase):
    def test_service_and_desktop_encode_checkout_path(self):
        project = Path('project with spaces') / 'test%$'
        with mock.patch.object(setup_pi, "ROOT", project):
            with mock.patch.object(Path, "read_text", return_value=(
                "[Service]\nExecStart=/usr/bin/python3 /home/pi/book_clock/clock.py --fullscreen\n"
            )):
                unit = setup_pi.service_content()
            desktop = setup_pi.desktop_content()
            launcher = setup_pi.launcher_content()
        self.assertIn('test%%$$', unit)
        self.assertIn('test%%\\\\$', desktop)
        self.assertIn('--session-start', desktop)
        self.assertIn('test%%\\\\$', launcher)
        self.assertIn('Icon=preferences-system-time', launcher)
        self.assertNotIn('X-GNOME-Autostart-enabled', launcher)
        with self.assertRaises(ValueError):
            setup_pi.systemd_argument("bad\npath")

    def test_start_requires_display_and_imports_available_variables(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(setup_pi, "run") as run:
            with self.assertRaises(RuntimeError):
                setup_pi.start_session()
            run.assert_not_called()
        environment = {"DISPLAY": ":0", "XAUTHORITY": "/tmp/auth"}
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch.object(setup_pi, "run") as run, \
             mock.patch.object(
                 setup_pi.subprocess, "run", return_value=SimpleNamespace(stdout="inactive")
             ) as show:
            setup_pi.start_session(restart=True)
            self.assertEqual(run.call_args_list, [
                mock.call("systemctl", "--user", "import-environment", "DISPLAY", "XAUTHORITY"),
                mock.call("systemctl", "--user", "restart", "litclock.service"),
            ])
            show.assert_called_once_with(
                [
                    "systemctl", "--user", "show", "--property=ActiveState", "--value",
                    "litclock.service",
                ],
                check=True, text=True, capture_output=True,
            )

    def test_start_session_resets_failure_only_when_service_failed(self):
        environment = {"DISPLAY": ":0"}
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch.object(setup_pi, "run") as run, \
             mock.patch.object(
                 setup_pi.subprocess, "run", return_value=SimpleNamespace(stdout="failed")
             ):
            setup_pi.start_session()
        self.assertEqual(run.call_args_list, [
            mock.call("systemctl", "--user", "import-environment", "DISPLAY"),
            mock.call("systemctl", "--user", "reset-failed", "litclock.service"),
            mock.call("systemctl", "--user", "start", "litclock.service"),
        ])

    def test_display_settings_prompt_confirms_configuration_after_raspi_config(self):
        output = io.StringIO()
        with mock.patch.object(setup_pi.shutil, "which", return_value="raspi-config"), \
             mock.patch.object(setup_pi, "ask", side_effect=[True, True]) as ask, \
             mock.patch.object(setup_pi, "run") as run, \
             contextlib.redirect_stdout(output):
            setup_pi.configure_display_settings()
        self.assertEqual(ask.call_count, 2)
        run.assert_called_once_with("sudo", "raspi-config")
        self.assertIn("Display settings confirmed.", output.getvalue())

    def test_display_settings_warn_when_user_does_not_confirm(self):
        output = io.StringIO()
        with mock.patch.object(setup_pi.shutil, "which", return_value="raspi-config"), \
             mock.patch.object(setup_pi, "ask", side_effect=[False, False]), \
             mock.patch.object(setup_pi, "run"), \
             contextlib.redirect_stdout(output):
            setup_pi.configure_display_settings()
        self.assertIn("Display settings not confirmed.", output.getvalue())

    def test_install_writes_startup_files_and_does_not_start_without_display(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "checkout"
            root.mkdir()
            (root / "fonts").mkdir()
            (root / "times").mkdir()
            (root / "clock.py").touch()
            (root / "fonts" / "LibreBaskerville-Regular.ttf").touch()
            (root / "fonts" / "LibreBaskerville-Bold.ttf").touch()
            (root / "fonts" / "fa-solid-900.ttf").write_bytes(b"font data")
            (root / "litclock.service").write_text(
                "[Service]\nExecStart=/usr/bin/python3 /home/pi/book_clock/clock.py --fullscreen\n",
                encoding="utf-8",
            )
            config = Path(directory) / "config"
            result = SimpleNamespace(returncode=1, stderr="")
            fake_pwd = SimpleNamespace(getpwuid=lambda uid: SimpleNamespace(pw_name="clockuser"))
            with mock.patch.object(setup_pi, "ROOT", root), \
                 mock.patch.object(setup_pi.sys, "platform", "linux"), \
                 mock.patch.dict("sys.modules", {"pwd": fake_pwd}), \
                 mock.patch.object(setup_pi.os, "geteuid", return_value=1000, create=True), \
                 mock.patch.object(setup_pi.os, "getuid", return_value=1000, create=True), \
                 mock.patch.object(setup_pi.shutil, "which", side_effect=lambda command: None if command == "raspi-config" else command), \
                 mock.patch.object(setup_pi, "config_home", return_value=config), \
                 mock.patch.object(setup_pi.Path, "home", return_value=Path(directory)), \
                 mock.patch.object(setup_pi, "ask", return_value=True), \
                 mock.patch.object(setup_pi, "run") as run, \
                 mock.patch.object(setup_pi.subprocess, "run", return_value=result), \
                 mock.patch.dict(os.environ, {}, clear=True), \
                 contextlib.redirect_stdout(io.StringIO()):
                setup_pi.install()
            unit = (config / "systemd" / "user" / "litclock.service").read_text(encoding="utf-8")
            desktop = (config / "autostart" / "litclock.desktop").read_text(encoding="utf-8")
            launcher_path = Path(directory) / "Desktop" / "litclock.desktop"
            launcher = launcher_path.read_text(encoding="utf-8")
            installed_icon_font = (
                Path(directory) / ".local" / "share" / "fonts" / "fa-solid-900.ttf"
            )
            self.assertIn(setup_pi.systemd_argument(str(root / "clock.py")), unit)
            self.assertIn(setup_pi.desktop_argument(str(root / "setup_pi.py")), desktop)
            self.assertIn(setup_pi.desktop_argument(str(root / "setup_pi.py")), launcher)
            self.assertIn("--session-start", launcher)
            self.assertTrue(launcher_path.exists())
            self.assertEqual(installed_icon_font.read_bytes(), b"font data")
            self.assertIn(
                mock.call("fc-cache", "-f", str(installed_icon_font.parent)),
                run.call_args_list,
            )
            self.assertIn(mock.call("sudo", "loginctl", "enable-linger", "clockuser"), run.call_args_list)
            self.assertFalse(any("start" in call.args for call in run.call_args_list))


if __name__ == "__main__":
    unittest.main()
