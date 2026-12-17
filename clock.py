#!/usr/bin/env python3
"""Display a literary quotation for the current minute."""

import argparse
import colorsys
import ctypes
import ctypes.util
from datetime import datetime
import json
import logging
import math
import os
from pathlib import Path
import queue
import random
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from urllib.parse import urlencode
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
FONT_FILES = (
    ROOT / "fonts" / "LibreBaskerville-Regular.ttf",
    ROOT / "fonts" / "LibreBaskerville-Bold.ttf",
)
ICON_FONT_FILE = ROOT / "fonts" / "fa-solid-900.ttf"
LATITUDE = 33.44838
LONGITUDE = -112.07404
TEMP_UNIT = "fahrenheit"
WEATHER_CACHE_FILE = ROOT / "weather_cache.json"
WEATHER_REFRESH_MS = 45 * 60 * 1000
WEATHER_TIMEOUT_SECONDS = 5
COLOR_HOLD_MS = 3000
PICKER_WIDTH = 300
PICKER_HEIGHT = 96
HUE_HEIGHT = 24
BREAKS = re.compile(r"<br\s*/?\s*>", re.IGNORECASE)
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}\Z")
BACKGROUND = "#EFE9D8"
FOREGROUND = "#2B2623"
ACCENT = "#C23B6B"
MUTED = "#6E655F"
DEFAULT_COLORS = {
    "background": BACKGROUND,
    "foreground": FOREGROUND,
    "accent": ACCENT,
    "muted": MUTED,
}


def color_config_path():
    if sys.platform == "win32":
        config_home = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        value = os.environ.get("XDG_CONFIG_HOME")
        config_home = (
            Path(value) if value and Path(value).is_absolute()
            else Path.home() / ".config"
        )
    return config_home / "literature-clock" / "colors.json"


COLOR_CONFIG_FILE = color_config_path()
WEATHER_GLYPHS = {
    0: ("\uf185", "\uf186", "Clear"),
    1: ("\uf6c4", "\uf6c3", "Partly cloudy"),
    2: ("\uf6c4", "\uf6c3", "Partly cloudy"),
    3: ("\uf0c2", "\uf0c2", "Cloudy"),
    45: ("\uf75f", "\uf75f", "Fog"),
    48: ("\uf75f", "\uf75f", "Fog"),
    51: ("\uf73d", "\uf73d", "Drizzle"),
    53: ("\uf73d", "\uf73d", "Drizzle"),
    55: ("\uf73d", "\uf73d", "Drizzle"),
    56: ("\uf73d", "\uf73d", "Drizzle"),
    57: ("\uf73d", "\uf73d", "Drizzle"),
    61: ("\uf73d", "\uf73d", "Rain"),
    63: ("\uf73d", "\uf73d", "Rain"),
    65: ("\uf740", "\uf740", "Heavy rain"),
    66: ("\uf740", "\uf740", "Heavy rain"),
    67: ("\uf740", "\uf740", "Heavy rain"),
    71: ("\uf2dc", "\uf2dc", "Snow"),
    73: ("\uf2dc", "\uf2dc", "Snow"),
    75: ("\uf2dc", "\uf2dc", "Snow"),
    77: ("\uf2dc", "\uf2dc", "Snow"),
    80: ("\uf73d", "\uf73d", "Rain"),
    81: ("\uf73d", "\uf73d", "Rain"),
    82: ("\uf740", "\uf740", "Heavy rain"),
    85: ("\uf2dc", "\uf2dc", "Snow"),
    86: ("\uf2dc", "\uf2dc", "Snow"),
    95: ("\uf76c", "\uf76c", "Thunderstorm"),
    96: ("\uf76c", "\uf76c", "Thunderstorm"),
    99: ("\uf76c", "\uf76c", "Thunderstorm"),
}
WEATHER_FALLBACK_GLYPHS = {
    0: ("\u2600", "\u263e"),
    1: ("\u26c5", "\u2601"),
    2: ("\u26c5", "\u2601"),
    3: ("\u2601", "\u2601"),
    45: ("\u224b", "\u224b"),
    48: ("\u224b", "\u224b"),
    51: ("\u2614", "\u2614"),
    53: ("\u2614", "\u2614"),
    55: ("\u2614", "\u2614"),
    56: ("\u2614", "\u2614"),
    57: ("\u2614", "\u2614"),
    61: ("\u2614", "\u2614"),
    63: ("\u2614", "\u2614"),
    65: ("\u2614", "\u2614"),
    66: ("\u2614", "\u2614"),
    67: ("\u2614", "\u2614"),
    71: ("\u2744", "\u2744"),
    73: ("\u2744", "\u2744"),
    75: ("\u2744", "\u2744"),
    77: ("\u2744", "\u2744"),
    80: ("\u2614", "\u2614"),
    81: ("\u2614", "\u2614"),
    82: ("\u2614", "\u2614"),
    85: ("\u2744", "\u2744"),
    86: ("\u2744", "\u2744"),
    95: ("\u26a1", "\u26a1"),
    96: ("\u26a1", "\u26a1"),
    99: ("\u26a1", "\u26a1"),
}


def load_palette(path=None):
    path = path or COLOR_CONFIG_FILE
    try:
        with path.open(encoding="utf-8") as source:
            colors = json.load(source)
    except FileNotFoundError:
        return DEFAULT_COLORS.copy()
    except (OSError, ValueError, TypeError) as error:
        logging.warning("Cannot load color settings from %s: %s", path, error)
        return DEFAULT_COLORS.copy()
    if not isinstance(colors, dict) or any(
        not isinstance(colors.get(name), str) or not HEX_COLOR.fullmatch(colors[name])
        for name in DEFAULT_COLORS
    ):
        logging.warning("Invalid color settings in %s; using the default palette", path)
        return DEFAULT_COLORS.copy()
    return {name: colors[name].upper() for name in DEFAULT_COLORS}


def save_palette(colors, path=None):
    path = path or COLOR_CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(colors, indent=2) + "\n", encoding="utf-8")


def _register_private_font(path):
    if sys.platform == "win32":
        add_font = ctypes.WinDLL("gdi32", use_last_error=True).AddFontResourceExW
        add_font.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p]
        add_font.restype = ctypes.c_int
        if not add_font(str(path), 0x10, None):
            raise OSError(f"Cannot load font: {path}")
    elif sys.platform.startswith("linux"):
        library = ctypes.util.find_library("fontconfig")
        if not library:
            raise OSError("Fontconfig library not found")
        fontconfig = ctypes.CDLL(library)
        fontconfig.FcConfigGetCurrent.argtypes = []
        fontconfig.FcConfigGetCurrent.restype = ctypes.c_void_p
        fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fontconfig.FcConfigAppFontAddFile.restype = ctypes.c_int
        config = fontconfig.FcConfigGetCurrent()
        if not config or not fontconfig.FcConfigAppFontAddFile(config, os.fsencode(path)):
            raise OSError(f"Cannot load font: {path}")
    else:
        raise OSError(f"Private font loading is not supported on {sys.platform}")


def weather_icon(weather_code, is_day):
    day_glyph, night_glyph, description = WEATHER_GLYPHS.get(
        weather_code, ("\uf72e", "\uf72e", "Wind")
    )
    return (day_glyph if is_day else night_glyph), description


def weather_fallback_icon(weather_code, is_day):
    day_glyph, night_glyph = WEATHER_FALLBACK_GLYPHS.get(
        weather_code, ("\u224b", "\u224b")
    )
    return day_glyph if is_day else night_glyph


def fetch_weather():
    parameters = urlencode({
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_min",
        "temperature_unit": TEMP_UNIT,
        "timezone": "auto",
    })
    with urlopen(
        f"https://api.open-meteo.com/v1/forecast?{parameters}",
        timeout=WEATHER_TIMEOUT_SECONDS,
    ) as response:
        payload = json.load(response)
    current = payload["current"]
    daily_minimums = payload["daily"]["temperature_2m_min"]
    if not isinstance(daily_minimums, list) or not daily_minimums:
        raise ValueError("Invalid daily weather response")
    temperature = current["temperature_2m"]
    weather_code = current["weather_code"]
    is_day = current["is_day"]
    low = daily_minimums[0]
    if (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not math.isfinite(temperature)
        or isinstance(low, bool)
        or not isinstance(low, (int, float))
        or not math.isfinite(low)
        or isinstance(weather_code, bool)
        or not isinstance(weather_code, int)
        or isinstance(is_day, bool)
        or not isinstance(is_day, int)
        or is_day not in (0, 1)
    ):
        raise ValueError("Invalid current weather response")
    return {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "temperature_unit": TEMP_UNIT,
        "temperature": temperature,
        "low": low,
        "weather_code": weather_code,
        "is_day": is_day,
    }


def load_weather_cache():
    try:
        with WEATHER_CACHE_FILE.open(encoding="utf-8") as source:
            reading = json.load(source)
        if (
            not isinstance(reading, dict)
            or reading["latitude"] != LATITUDE
            or reading["longitude"] != LONGITUDE
            or reading["temperature_unit"] != TEMP_UNIT
            or isinstance(reading["temperature"], bool)
            or not isinstance(reading["temperature"], (int, float))
            or not math.isfinite(reading["temperature"])
            or (
                "low" in reading
                and (
                    isinstance(reading["low"], bool)
                    or not isinstance(reading["low"], (int, float))
                    or not math.isfinite(reading["low"])
                )
            )
            or isinstance(reading["weather_code"], bool)
            or not isinstance(reading["weather_code"], int)
            or isinstance(reading["is_day"], bool)
            or not isinstance(reading["is_day"], int)
            or reading["is_day"] not in (0, 1)
        ):
            return None
        return reading
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None


def load_fonts():
    for path in FONT_FILES:
        if not path.is_file():
            raise FileNotFoundError(f"Font file missing: {path}")
    for path in FONT_FILES:
        _register_private_font(path)
    if ICON_FONT_FILE.is_file():
        try:
            _register_private_font(ICON_FONT_FILE)
        except OSError as error:
            logging.warning("Could not register optional Font Awesome font: %s", error)


def clean_text(text):
    return BREAKS.sub("\n", text)


def fallback_quote(minute):
    return {
        "quote_first": "It is ",
        "quote_time_case": minute,
        "quote_last": ".",
        "title": "",
        "author": "",
    }


def load_quotes(minute, times_dir=ROOT / "times"):
    path = times_dir / f"{minute.replace(':', '_')}.json"
    try:
        with path.open(encoding="utf-8") as source:
            quotes = json.load(source)
    except FileNotFoundError:
        return [fallback_quote(minute)]
    except (OSError, json.JSONDecodeError, UnicodeError) as error:
        logging.error("Cannot load %s: %s", path, error)
        return [fallback_quote(minute)]
    required = ("quote_first", "quote_time_case", "quote_last", "title", "author")
    if not isinstance(quotes, list) or any(
        not isinstance(quote, dict)
        or any(not isinstance(quote.get(key), str) for key in required)
        for quote in quotes
    ):
        logging.error("Invalid quote data in %s", path)
        return [fallback_quote(minute)]
    return quotes or [fallback_quote(minute)]


class LiteratureClock:
    def __init__(self, root, fullscreen=False, times_dir=ROOT / "times"):
        self.root = root
        self.times_dir = times_dir
        self.minute = None
        self.quotes = []
        self.index = 0
        self.tap_times = []
        self.colors = load_palette()
        self.press_after_id = None
        self.long_press_active = False
        self.palette_window = None
        self.palette_status = None
        self.palette_entries = {}
        self.palette_swatches = {}
        self.palette_selected_color = None
        self.palette_hue = 0.0
        self.palette_saturation = 0.0
        self.palette_value = 1.0
        self.updating_from_picker = False
        root.title("Literature Clock")
        x = max(0, (root.winfo_screenwidth() - 1024) // 2)
        y = max(0, (root.winfo_screenheight() - 600) // 2)
        root.geometry(f"1024x600+{x}+{y}")
        root.resizable(False, False)
        root.configure(bg=self.colors["background"], cursor="none" if fullscreen else "")
        if fullscreen:
            root.overrideredirect(True)
            root.after_idle(root.focus_force)

        families = {family.casefold(): family for family in tkfont.families(root)}
        if "libre baskerville" not in families:
            logging.warning("Libre Baskerville is unavailable; using Georgia instead")
        quote_family = families.get("libre baskerville", "Georgia")
        self.body_font = tkfont.Font(root=root, family=quote_family, size=26)
        self.highlight_font = tkfont.Font(root=root, family=quote_family, size=30, weight="bold")
        footer_family = next(
            (families[name.casefold()] for name in ("Segoe UI", "DejaVu Sans", "Helvetica")
             if name.casefold() in families),
            tkfont.nametofont("TkDefaultFont", root=root).actual("family"),
        )
        self.footer_font = tkfont.Font(root=root, family=footer_family, size=13)
        self.text = tk.Text(
            root, wrap="word", bg=self.colors["background"], fg=self.colors["foreground"],
            font=self.body_font,
            borderwidth=0, highlightthickness=0, padx=0, pady=0,
            spacing2=13, spacing3=18,
            insertwidth=0, takefocus=False, cursor="none" if fullscreen else "arrow",
        )
        self.text.tag_configure(
            "time", foreground=self.colors["accent"], font=self.highlight_font
        )
        self.text.place(x=48, y=48, width=928, height=440)
        self.footer = tk.Label(
            root, bg=self.colors["background"], fg=self.colors["muted"],
            font=self.footer_font, anchor="w",
            justify="left", wraplength=928,
        )
        self.footer.place(x=48, y=505, width=928, height=65)
        self.weather_results = queue.Queue()
        self.weather_icon_font = None
        self.weather_widget = tk.Frame(
            root, bg=self.colors["background"], borderwidth=0, takefocus=False
        )
        icon_families = {family.casefold(): family for family in tkfont.families(root)}
        icon_family = icon_families.get("font awesome 6 free solid")
        if icon_family:
            self.weather_icon_font = tkfont.Font(root=root, family=icon_family, size=21)
        else:
            logging.warning("Font Awesome is unavailable; weather will use Unicode symbols")
        self.weather_fallback_font = tkfont.Font(root=root, family=footer_family, size=21)
        self.weather_temperature_font = tkfont.Font(root=root, family=quote_family, size=20)
        self.weather_icon_label = tk.Label(
            self.weather_widget, bg=self.colors["background"], fg=self.colors["muted"],
            font=self.weather_fallback_font, borderwidth=0,
        )
        self.weather_icon_label.pack(side="left", padx=(0, 7))
        self.weather_temperature_label = tk.Label(
            self.weather_widget, bg=self.colors["background"], fg=self.colors["muted"],
            font=self.weather_temperature_font, borderwidth=0,
        )
        self.weather_temperature_label.pack(side="left")
        self.weather_low_label = tk.Label(
            self.weather_widget, bg=self.colors["background"], fg=self.colors["muted"],
            font=self.weather_temperature_font, borderwidth=0,
        )
        self.weather_widget.place_forget()
        root.bind_all("<ButtonPress-1>", self.begin_press)
        root.bind_all("<ButtonRelease-1>", self.end_press)
        root.bind("<space>", self.next_quote)
        root.bind("<Escape>", self.close)
        root.bind("<KeyPress-q>", self.close)
        root.bind("<KeyPress-Q>", self.close)
        self.tick()

    def start_weather(self):
        cached = load_weather_cache()
        if cached:
            self.update_weather(cached)
        self.fetch_weather_in_background()
        self.root.after(250, self.poll_weather_results)
        self.root.after(WEATHER_REFRESH_MS, self.refresh_weather)

    def fetch_weather_in_background(self):
        def fetch():
            try:
                reading = fetch_weather()
                try:
                    WEATHER_CACHE_FILE.write_text(
                        json.dumps(reading), encoding="utf-8"
                    )
                except OSError:
                    pass
                self.weather_results.put(reading)
            except (OSError, ValueError, KeyError, TypeError, OverflowError):
                pass

        threading.Thread(target=fetch, name="weather-fetch", daemon=True).start()

    def poll_weather_results(self):
        try:
            while True:
                self.update_weather(self.weather_results.get_nowait())
        except queue.Empty:
            pass
        self.root.after(250, self.poll_weather_results)

    def refresh_weather(self):
        self.fetch_weather_in_background()
        self.root.after(WEATHER_REFRESH_MS, self.refresh_weather)

    def update_weather(self, reading):
        glyph, _description = weather_icon(reading["weather_code"], reading["is_day"])
        if self.weather_icon_font:
            self.weather_icon_label.configure(text=glyph, font=self.weather_icon_font)
        else:
            self.weather_icon_label.configure(
                text=weather_fallback_icon(reading["weather_code"], reading["is_day"]),
                font=self.weather_fallback_font,
            )
        self.weather_temperature_label.configure(
            text=f"{round(reading['temperature'])}\N{DEGREE SIGN}"
        )
        low = reading.get("low")
        if low is None:
            self.weather_low_label.pack_forget()
        else:
            self.weather_low_label.configure(text=f"| {round(low)}\N{DEGREE SIGN}")
            self.weather_low_label.pack(side="left", padx=(10, 0))
        self.root.update_idletasks()
        footer_width = max(1, 928 - self.weather_widget.winfo_reqwidth() - 16)
        self.footer.configure(wraplength=footer_width)
        self.footer.place_configure(width=footer_width)
        self.root.update_idletasks()
        footer_text_bottom = self.footer.winfo_y() + (
            self.footer.winfo_height() + self.footer.winfo_reqheight()
        ) // 2
        self.weather_widget.place(
            relx=1.0, rely=1.0, anchor="se", x=-48,
            y=footer_text_bottom - self.root.winfo_height(),
        )

    def begin_press(self, event=None):
        if self.palette_window and self.palette_window.winfo_exists():
            return
        self.long_press_active = False
        self.press_after_id = self.root.after(COLOR_HOLD_MS, self.on_long_press)

    def on_long_press(self):
        self.press_after_id = None
        self.long_press_active = True
        self.open_palette_editor()

    def end_press(self, event=None):
        if self.long_press_active:
            self.long_press_active = False
            return
        if self.press_after_id is not None:
            self.root.after_cancel(self.press_after_id)
            self.press_after_id = None
            self.handle_tap(event)

    def open_palette_editor(self):
        if self.palette_window and self.palette_window.winfo_exists():
            self.palette_window.lift()
            return
        window = tk.Frame(
            self.root, bg=self.colors["background"], borderwidth=2, relief="ridge",
        )
        self.palette_window = window
        window.bind("<Escape>", self.close_palette_editor)
        window.bind("<KeyPress-q>", lambda _event: "break")
        window.bind("<KeyPress-Q>", lambda _event: "break")
        window.bind("<space>", lambda _event: "break")

        tk.Label(
            window,
            text="Choose an item, then tap a color. Changes preview immediately.",
            bg=self.colors["background"], fg=self.colors["foreground"],
            font=self.footer_font, wraplength=480, justify="left",
        ).pack(fill="x", padx=16, pady=(16, 10))
        self.palette_status = tk.Label(
            window, text="", bg=self.colors["background"], fg=self.colors["muted"],
            font=self.footer_font, anchor="w",
        )
        self.palette_status.pack(fill="x", padx=16, pady=(0, 8))
        self.palette_entries = {}
        self.palette_swatches = {}
        for key, label in (
            ("background", "Paper background"),
            ("foreground", "Quote text"),
            ("accent", "Time highlight"),
            ("muted", "Metadata and weather"),
        ):
            row = tk.Frame(window, bg=self.colors["background"])
            row.pack(fill="x", padx=16, pady=4)
            tk.Label(
                row, text=label, width=20, anchor="w",
                bg=self.colors["background"], fg=self.colors["foreground"],
                font=self.footer_font,
            ).pack(side="left")
            value = tk.StringVar(master=window, value=self.colors[key])
            entry = tk.Entry(
                row, textvariable=value, width=10, font=self.footer_font,
                bg=self.colors["background"], fg=self.colors["foreground"],
                insertbackground=self.colors["foreground"],
            )
            entry.pack(side="left", padx=(0, 8))
            entry.bind(
                "<FocusOut>",
                lambda _event, name=key, variable=value: self.validate_palette_entry(
                    name, variable
                ),
            )
            value.trace_add(
                "write",
                lambda *_args, name=key, variable=value: self.preview_palette_entry(
                    name, variable
                ),
            )
            swatch = tk.Label(row, text="   ", bg=self.colors[key], relief="sunken")
            swatch.pack(side="left", padx=(0, 8))
            self.palette_entries[key] = value
            self.palette_swatches[key] = swatch
            tk.Button(
                row, text="Adjust", font=self.footer_font,
                command=lambda name=key: self.select_palette_color(name),
            ).pack(side="left")

        picker = tk.LabelFrame(
            window, text="Live color picker", bg=self.colors["background"],
            fg=self.colors["foreground"], font=self.footer_font,
        )
        picker.pack(fill="x", padx=16, pady=(10, 0))
        self.palette_picker_title = tk.Label(
            picker, text="", bg=self.colors["background"],
            fg=self.colors["foreground"], font=self.footer_font,
        )
        self.palette_picker_title.pack(anchor="w", padx=8, pady=(6, 0))
        self.color_canvas = tk.Canvas(
            picker, width=PICKER_WIDTH, height=PICKER_HEIGHT,
            highlightthickness=0, cursor="crosshair",
        )
        self.color_canvas.pack(padx=8, pady=(4, 4))
        self.color_image = tk.PhotoImage(width=PICKER_WIDTH, height=PICKER_HEIGHT)
        self.color_canvas.create_image(0, 0, image=self.color_image, anchor="nw")
        for event in ("<Button-1>", "<B1-Motion>"):
            self.color_canvas.bind(event, self.pick_saturation_value)

        self.hue_canvas = tk.Canvas(
            picker, width=PICKER_WIDTH, height=HUE_HEIGHT,
            highlightthickness=0, cursor="crosshair",
        )
        self.hue_canvas.pack(padx=8, pady=(0, 8))
        self.hue_image = tk.PhotoImage(width=PICKER_WIDTH, height=HUE_HEIGHT)
        hue_row = "{" + " ".join(
            self.hsv_hex(x / (PICKER_WIDTH - 1), 1, 1)
            for x in range(PICKER_WIDTH)
        ) + "}"
        self.hue_image.put(" ".join([hue_row] * HUE_HEIGHT))
        self.hue_canvas.create_image(0, 0, image=self.hue_image, anchor="nw")
        for event in ("<Button-1>", "<B1-Motion>"):
            self.hue_canvas.bind(event, self.pick_hue)

        actions = tk.Frame(window, bg=self.colors["background"])
        actions.pack(fill="x", padx=16, pady=(12, 16))
        tk.Button(
            actions, text="Restore defaults", font=self.footer_font,
            command=self.restore_palette_defaults,
        ).pack(side="left")
        tk.Button(
            actions, text="Done", font=self.footer_font,
            command=self.close_palette_editor,
        ).pack(side="right")
        window.place(relx=0.5, rely=0.5, anchor="center")
        window.lift()
        window.focus_force()
        self.select_palette_color("background")

    def select_palette_color(self, name):
        self.palette_selected_color = name
        self.palette_picker_title.configure(
            text=f"Adjust {name.replace('_', ' ')}: choose hue below, then shade above"
        )
        value = self.colors[name].lstrip("#")
        rgb = tuple(int(value[index:index + 2], 16) / 255 for index in (0, 2, 4))
        self.palette_hue, self.palette_saturation, self.palette_value = colorsys.rgb_to_hsv(*rgb)
        self.draw_palette_picker()

    @staticmethod
    def hsv_hex(hue, saturation, value):
        return "#{:02X}{:02X}{:02X}".format(
            *(round(component * 255) for component in colorsys.hsv_to_rgb(hue, saturation, value))
        )

    def draw_palette_picker(self):
        rows = []
        for y in range(PICKER_HEIGHT):
            value = 1 - y / (PICKER_HEIGHT - 1)
            rows.append("{" + " ".join(
                self.hsv_hex(self.palette_hue, x / (PICKER_WIDTH - 1), value)
                for x in range(PICKER_WIDTH)
            ) + "}")
        self.color_image.put(" ".join(rows))
        self.draw_palette_markers()

    def draw_palette_markers(self):
        self.color_canvas.delete("marker")
        x = self.palette_saturation * (PICKER_WIDTH - 1)
        y = (1 - self.palette_value) * (PICKER_HEIGHT - 1)
        for radius, color in ((6, "black"), (4, "white")):
            self.color_canvas.create_oval(
                x - radius, y - radius, x + radius, y + radius,
                outline=color, tags="marker",
            )
        self.hue_canvas.delete("marker")
        x = self.palette_hue * (PICKER_WIDTH - 1)
        self.hue_canvas.create_rectangle(
            x - 2, 0, x + 2, HUE_HEIGHT - 1, outline="white", width=2, tags="marker"
        )

    def pick_hue(self, event):
        self.palette_hue = max(0, min(PICKER_WIDTH - 1, event.x)) / (PICKER_WIDTH - 1)
        self.draw_palette_picker()
        self.apply_picker_color()

    def pick_saturation_value(self, event):
        self.palette_saturation = max(0, min(PICKER_WIDTH - 1, event.x)) / (PICKER_WIDTH - 1)
        self.palette_value = 1 - max(0, min(PICKER_HEIGHT - 1, event.y)) / (PICKER_HEIGHT - 1)
        self.draw_palette_markers()
        self.apply_picker_color()

    def apply_picker_color(self):
        value = self.hsv_hex(self.palette_hue, self.palette_saturation, self.palette_value)
        self.updating_from_picker = True
        try:
            self.palette_entries[self.palette_selected_color].set(value)
        finally:
            self.updating_from_picker = False

    def preview_palette_entry(self, name, variable):
        value = variable.get()
        if HEX_COLOR.fullmatch(value):
            self.apply_palette_color(name, value)
            if name == self.palette_selected_color and not self.updating_from_picker:
                self.select_palette_color(name)

    def validate_palette_entry(self, name, variable):
        if not HEX_COLOR.fullmatch(variable.get()):
            variable.set(self.colors[name])

    def apply_palette_color(self, name, value):
        if name not in DEFAULT_COLORS or not HEX_COLOR.fullmatch(value):
            raise ValueError("Colors must be six-digit hexadecimal values")
        self.colors[name] = value.upper()
        background = self.colors["background"]
        muted = self.colors["muted"]
        self.root.configure(bg=background)
        self.text.configure(bg=background, fg=self.colors["foreground"])
        self.text.tag_configure("time", foreground=self.colors["accent"])
        self.footer.configure(bg=background, fg=muted)
        self.weather_widget.configure(bg=background)
        for label in (
            self.weather_icon_label,
            self.weather_temperature_label,
            self.weather_low_label,
        ):
            label.configure(bg=background, fg=muted)
        swatch = self.palette_swatches.get(name)
        if swatch:
            swatch.configure(bg=self.colors[name])
        try:
            save_palette(self.colors)
        except OSError as error:
            logging.error("Could not save color settings: %s", error)
            if self.palette_status and self.palette_status.winfo_exists():
                self.palette_status.configure(text="Preview active, but settings could not be saved.")
        else:
            if self.palette_status and self.palette_status.winfo_exists():
                self.palette_status.configure(text="Color saved.")

    def restore_palette_defaults(self):
        for name, value in DEFAULT_COLORS.items():
            self.palette_entries[name].set(value)
        self.palette_status.configure(text="Default palette restored.")

    def close_palette_editor(self):
        if self.palette_window and self.palette_window.winfo_exists():
            self.palette_window.destroy()
        self.palette_window = None
        self.palette_status = None
        self.palette_entries = {}
        self.palette_swatches = {}
        self.palette_selected_color = None
        self.color_image = None
        self.hue_image = None
        self.updating_from_picker = False
        return "break"

    def tick(self):
        now = datetime.now()
        minute = now.strftime("%H:%M")
        if minute != self.minute:
            self.minute = minute
            self.quotes = load_quotes(minute, self.times_dir)
            self.index = random.randrange(len(self.quotes))
            self.render()
        now = datetime.now()
        delay = (
            50 if now.strftime("%H:%M") != self.minute
            else 60000 - (now.second * 1000 + now.microsecond // 1000) + 50
        )
        self.root.after(delay, self.tick)

    def close(self, event=None):
        self.root.destroy()

    def handle_tap(self, event):
        now = time.monotonic()
        self.tap_times = [tap for tap in self.tap_times if now - tap <= 1.2]
        self.tap_times.append(now)
        if len(self.tap_times) == 3:
            self.close()
        else:
            self.next_quote()

    def next_quote(self, event=None):
        self.index = (self.index + 1) % len(self.quotes)
        self.render()

    def render(self):
        quote = self.quotes[self.index]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", clean_text(quote["quote_first"]))
        self.text.insert("end", clean_text(quote["quote_time_case"]), "time")
        self.text.insert("end", clean_text(quote["quote_last"]))
        self.text.configure(state="disabled")
        self.root.update_idletasks()
        for size in range(28, 0, -1):
            self.body_font.configure(size=max(1, size - 2))
            self.highlight_font.configure(size=size + 2)
            self.root.update_idletasks()
            height = self.text.count("1.0", "end", "update", "ypixels")
            if height is not None and height <= self.text.winfo_height():
                break
        else:
            logging.warning("Quote is too long to fit on screen at the minimum font size")
        title, author = quote["title"], quote["author"]
        self.footer.configure(text="  \u2022  ".join(part for part in (title, author) if part))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--fullscreen", dest="fullscreen", action="store_true", default=True)
    display.add_argument("--windowed", dest="fullscreen", action="store_false")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    try:
        load_fonts()
    except OSError as error:
        parser.exit(1, f"Error loading Libre Baskerville: {error}\n")
    root = tk.Tk()
    app = LiteratureClock(root, fullscreen=args.fullscreen)
    app.start_weather()
    root.mainloop()


if __name__ == "__main__":
    main()
