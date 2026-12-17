#!/usr/bin/env python3
"""Install and start Literature Clock for the current Raspberry Pi desktop user."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
DISPLAY_VARIABLES = (
    "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
    "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
)


def run(*command):
    subprocess.run(command, check=True)


def config_home():
    value = os.environ.get("XDG_CONFIG_HOME")
    return Path(value) if value and Path(value).is_absolute() else Path.home() / ".config"


def systemd_argument(value):
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("The project path cannot contain control characters")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def desktop_argument(value):
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("The project path cannot contain control characters")
    value = value.replace("%", "%%")
    for char in ("\\", '"', "$", "`"):
        value = value.replace(char, "\\" + char)
    return '"' + value.replace("\\", "\\\\") + '"'


def service_content():
    template = (ROOT / "litclock.service").read_text(encoding="utf-8")
    old = "ExecStart=/usr/bin/python3 /home/pi/book_clock/clock.py --fullscreen"
    if template.count(old) != 1:
        raise ValueError("Unexpected litclock.service template; cannot set application path")
    return template.replace(old, f"ExecStart=/usr/bin/python3 {systemd_argument(str(ROOT / 'clock.py'))} --fullscreen")


def desktop_content():
    script = desktop_argument(str(ROOT / "setup_pi.py"))
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Literature Clock\n"
        f"Exec=/usr/bin/python3 {script} --session-start\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def launcher_content():
    script = desktop_argument(str(ROOT / "setup_pi.py"))
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Literature Clock\n"
        "Comment=Start the Literature Clock\n"
        f"Exec=/usr/bin/python3 {script} --session-start\n"
        "Icon=preferences-system-time\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
    )


def install_icon_font(source, destination):
    if not source.is_file():
        print(
            f"Font Awesome file not found at {source}; weather icons will use text labels.",
            flush=True,
        )
        return False
    if destination.is_symlink():
        raise RuntimeError(f"Refusing to overwrite symbolic link: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    run("fc-cache", "-f", str(destination.parent))
    print(f"Installed Font Awesome for this user: {destination}", flush=True)
    return True


def start_session(restart=False):
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("No graphical display found; log in to the desktop before starting the clock")
    variables = [name for name in DISPLAY_VARIABLES if os.environ.get(name)]
    run("systemctl", "--user", "import-environment", *variables)
    state = subprocess.run(
        [
            "systemctl", "--user", "show", "--property=ActiveState", "--value",
            "litclock.service",
        ],
        check=True, text=True, capture_output=True,
    ).stdout.strip()
    if state == "failed":
        run("systemctl", "--user", "reset-failed", "litclock.service")
    run("systemctl", "--user", "restart" if restart else "start", "litclock.service")


def ask(prompt):
    return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")


def configure_display_settings():
    if not shutil.which("raspi-config"):
        print(
            "raspi-config was not found. Configure desktop auto-login and disable "
            "screen blanking manually."
        )
        return
    if ask("Open raspi-config to configure desktop auto-login and disable screen blanking?"):
        print("Use System Options for desktop auto-login and Display Options for screen blanking.", flush=True)
        run("sudo", "raspi-config")
    if ask("Confirm desktop auto-login is enabled and screen blanking is disabled?"):
        print("Display settings confirmed.")
    else:
        print(
            "Display settings not confirmed. Configure them in raspi-config before "
            "relying on automatic startup."
        )


def install():
    if sys.platform != "linux" or not shutil.which("apt-get"):
        raise RuntimeError("This installer requires Raspberry Pi OS or another Debian-based Linux desktop")
    if os.geteuid() == 0:
        raise RuntimeError("Run as your normal desktop user, not root or sudo")
    if not shutil.which("sudo") or not shutil.which("systemctl") or not shutil.which("loginctl"):
        raise RuntimeError("sudo, systemctl, and loginctl are required")
    import pwd
    for path in (ROOT / "clock.py", ROOT / "litclock.service",
                 ROOT / "fonts" / "LibreBaskerville-Regular.ttf",
                 ROOT / "fonts" / "LibreBaskerville-Bold.ttf", ROOT / "times"):
        if not path.exists():
            raise RuntimeError(f"Required project file or directory is missing: {path}")

    unit_text = service_content()
    desktop_text = desktop_content()
    launcher_text = launcher_content()
    config = config_home()
    unit = config / "systemd" / "user" / "litclock.service"
    desktop = config / "autostart" / "litclock.desktop"
    launcher = Path.home() / "Desktop" / "litclock.desktop"
    icon_font = ROOT / "fonts" / "fa-solid-900.ttf"
    installed_icon_font = Path.home() / ".local" / "share" / "fonts" / icon_font.name
    files_to_create = [unit, desktop, launcher]
    if icon_font.is_file():
        files_to_create.append(installed_icon_font)
    else:
        print(f"Font Awesome file not found at {icon_font}; weather icons will use text labels.")
    for path in files_to_create:
        if path.is_symlink():
            raise RuntimeError(f"Refusing to overwrite symbolic link: {path}")
    print(f"This will install Python/Tk and Fontconfig and configure startup for {pwd.getpwuid(os.getuid()).pw_name}.")
    print(
        "These files will be created or replaced:\n"
        + "\n".join(f"  {path}" for path in files_to_create),
        flush=True,
    )
    if not ask("Continue?"):
        print("Setup cancelled.")
        return

    run("sudo", "apt-get", "update")
    run("sudo", "apt-get", "install", "-y", "python3", "python3-tk", "fontconfig", "libfontconfig1")
    if icon_font.is_file():
        install_icon_font(icon_font, installed_icon_font)
    run("/usr/bin/python3", "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); import tkinter; import clock; clock.load_fonts()",
        str(ROOT))
    subprocess.run(["systemctl", "--user", "show-environment"], check=True, stdout=subprocess.DEVNULL)
    run("sudo", "loginctl", "enable-linger", pwd.getpwuid(os.getuid()).pw_name)
    unit.parent.mkdir(parents=True, exist_ok=True)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    launcher.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text(unit_text, encoding="utf-8")
    desktop.write_text(desktop_text, encoding="utf-8")
    launcher.write_text(launcher_text, encoding="utf-8")
    launcher.chmod(0o755)
    run("systemctl", "--user", "daemon-reload")
    enabled = subprocess.run(
        ["systemctl", "--user", "is-enabled", "litclock.service"],
        text=True, capture_output=True,
    )
    if enabled.returncode == 0:
        run("systemctl", "--user", "disable", "litclock.service")
    elif enabled.returncode not in (1, 4):
        raise RuntimeError(f"Could not check the existing service: {enabled.stderr.strip()}")

    configure_display_settings()
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        start_session(restart=True)
        print("Clock started. Triple-tap, Escape, or Q closes it.")
    else:
        print("No desktop display detected. The clock will start when this user logs in to the desktop.")
    print("Desktop autostart is enabled; the service restarts on failure, not after a normal exit.")
    print("Verify the desktop startup before enabling read-only overlay protection in raspi-config.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-start", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.session_start:
            start_session()
        else:
            install()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Setup failed: {error}\n")


if __name__ == "__main__":
    main()
