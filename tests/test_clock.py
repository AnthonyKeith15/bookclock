import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest import mock

import clock
import merge_quotes


def quote(first, time, last, title="Title", author="Author"):
    return {
        "quote_first": first,
        "quote_time_case": time,
        "quote_last": last,
        "title": title,
        "author": author,
        "sfw": "yes",
    }


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.times = self.root / "times"
        self.times.mkdir()
        self.csv = self.root / "extra_quotes.csv"

    def run_merge(self, data, keep=False):
        self.csv.write_text(data, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            return merge_quotes.merge(self.csv, self.times, keep)

    def test_merge_split_deduplicate_and_report(self):
        original = quote("Before<br/>", "MIDNIGHT", " after", "  Book ")
        (self.times / "00_00.json").write_text(json.dumps([original]), encoding="utf-8")
        result = self.run_merge(
            "time|phrase|quote|title|author\n"
            "00:00|midnight|Before   MIDNIGHT after|book|Someone\n"
            "00:00|NOON|A Noon arrives| New book | Writer \n"
            "00:01|NOON|A Noon arrives| New book | Writer \n"
            "25:00|noon|At noon|Book|Writer\n"
            "00:02|absent|No reference|Book|Writer\n"
        )
        self.assertEqual(result[:4], (2, 1, 1, 1))
        self.assertEqual(len(result[4]), 1438)
        entries = json.loads((self.times / "00_00.json").read_text(encoding="utf-8"))
        self.assertEqual(entries[1], {
            "time": "00:00", "quote_first": "A ", "quote_time_case": "Noon",
            "quote_last": " arrives", "title": "New book", "author": "Writer", "sfw": "yes",
        })
        self.assertFalse((self.times / "00_02.json").exists())

    def test_unmatched_and_quoted_pipe(self):
        data = '03:00|missing|"The | whole quote"|Name|Author\n'
        self.assertEqual(self.run_merge(data, keep=True)[:4], (1, 0, 1, 0))
        entry = json.loads((self.times / "03_00.json").read_text(encoding="utf-8"))[0]
        self.assertEqual((entry["quote_first"], entry["quote_time_case"], entry["quote_last"]),
                         ("The | whole quote", "", ""))
        self.assertEqual(self.run_merge(data, keep=True)[:4], (0, 1, 1, 0))

    def test_invalid_utf8_is_replaced(self):
        self.csv.write_bytes(b"04:00|four|At four \xff|Book|Author\n")
        with contextlib.redirect_stdout(io.StringIO()):
            result = merge_quotes.merge(self.csv, self.times)
        self.assertEqual(result[:4], (1, 0, 0, 0))
        entry = json.loads((self.times / "04_00.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(entry["quote_last"], " \ufffd")

    def test_corrupt_existing_file_prevents_import(self):
        (self.times / "23_59.json").write_text("not json", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            self.run_merge("00:00|midnight|At midnight|Book|Author\n")
        self.assertFalse((self.times / "00_00.json").exists())


class ClockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        clock.load_fonts()

    def test_font_files_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.ttf"
            with mock.patch.object(clock, "FONT_FILES", (missing,)):
                with self.assertRaises(FileNotFoundError):
                    clock.load_fonts()

    def test_optional_weather_icon_font_can_be_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing-fa-solid-900.ttf"
            with mock.patch.object(clock, "ICON_FONT_FILE", missing):
                clock.load_fonts()

    def test_weather_glyphs_match_wmo_codes(self):
        self.assertEqual(clock.weather_icon(0, 1), ("\uf185", "Clear"))
        self.assertEqual(clock.weather_icon(0, 0), ("\uf186", "Clear"))
        self.assertEqual(clock.weather_fallback_icon(0, 1), "\u2600")
        self.assertEqual(clock.weather_fallback_icon(0, 0), "\u263e")
        self.assertEqual(clock.weather_icon(2, 1), ("\uf6c4", "Partly cloudy"))
        self.assertEqual(clock.weather_icon(2, 0), ("\uf6c3", "Partly cloudy"))
        expected = {
            3: "\uf0c2", 45: "\uf75f", 48: "\uf75f", 51: "\uf73d",
            53: "\uf73d", 55: "\uf73d", 56: "\uf73d", 57: "\uf73d",
            61: "\uf73d", 63: "\uf73d", 65: "\uf740", 66: "\uf740",
            67: "\uf740", 71: "\uf2dc", 73: "\uf2dc", 75: "\uf2dc",
            77: "\uf2dc", 80: "\uf73d", 81: "\uf73d", 82: "\uf740",
            85: "\uf2dc", 86: "\uf2dc", 95: "\uf76c", 96: "\uf76c",
            99: "\uf76c", 999: "\uf72e",
        }
        for code, glyph in expected.items():
            with self.subTest(code=code):
                self.assertEqual(clock.weather_icon(code, 1)[0], glyph)

    def test_fetch_weather_uses_open_meteo_and_validates_response(self):
        response = io.BytesIO(
            b'{"current":{"temperature_2m":72.4,"weather_code":2,"is_day":1},'
            b'"daily":{"temperature_2m_min":[54.2]}}'
        )
        response.__enter__ = lambda: response
        response.__exit__ = lambda *args: None
        with mock.patch.object(clock, "urlopen", return_value=response) as open_url:
            reading = clock.fetch_weather()
        self.assertEqual(reading["temperature"], 72.4)
        self.assertEqual(reading["low"], 54.2)
        self.assertEqual(reading["weather_code"], 2)
        self.assertEqual(reading["is_day"], 1)
        args, kwargs = open_url.call_args
        params = parse_qs(urlsplit(args[0]).query)
        self.assertEqual(urlsplit(args[0]).netloc, "api.open-meteo.com")
        self.assertEqual(params["current"], ["temperature_2m,weather_code,is_day"])
        self.assertEqual(params["daily"], ["temperature_2m_min"])
        self.assertEqual(params["temperature_unit"], ["fahrenheit"])
        self.assertEqual(params["latitude"], [str(clock.LATITUDE)])
        self.assertEqual(kwargs["timeout"], 5)
        invalid = io.BytesIO(
            b'{"current":{"temperature_2m":null,"weather_code":0,"is_day":1},'
            b'"daily":{"temperature_2m_min":[54.2]}}'
        )
        invalid.__enter__ = lambda: invalid
        invalid.__exit__ = lambda *args: None
        with mock.patch.object(clock, "urlopen", return_value=invalid):
            with self.assertRaises(ValueError):
                clock.fetch_weather()

    def test_weather_cache_matches_location_and_unit(self):
        reading = {
            "latitude": clock.LATITUDE,
            "longitude": clock.LONGITUDE,
            "temperature_unit": clock.TEMP_UNIT,
            "temperature": 72.0,
            "weather_code": 0,
            "is_day": 1,
        }
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "weather_cache.json"
            with mock.patch.object(clock, "WEATHER_CACHE_FILE", cache):
                cache.write_text(json.dumps(reading), encoding="utf-8")
                self.assertEqual(clock.load_weather_cache(), reading)
                reading["is_day"] = True
                cache.write_text(json.dumps(reading), encoding="utf-8")
                self.assertIsNone(clock.load_weather_cache())
                cache.write_text("invalid json", encoding="utf-8")
                self.assertIsNone(clock.load_weather_cache())

    def test_weather_fetch_updates_tk_from_background_queue(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        reading = {
            "latitude": clock.LATITUDE,
            "longitude": clock.LONGITUDE,
            "temperature_unit": clock.TEMP_UNIT,
            "temperature": 72.4,
            "low": 54.0,
            "weather_code": 3,
            "is_day": 1,
        }
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(clock, "load_weather_cache", return_value=None), \
             mock.patch.object(clock, "fetch_weather", return_value=reading), \
             mock.patch.object(clock, "WEATHER_CACHE_FILE", Path(directory) / "weather_cache.json"):
            app = clock.LiteratureClock(root)
            app.start_weather()
            deadline = clock.time.monotonic() + 2
            while not app.weather_widget.winfo_ismapped() and clock.time.monotonic() < deadline:
                root.update()
                clock.time.sleep(0.01)
            self.assertTrue(app.weather_widget.winfo_ismapped())
            self.assertEqual(app.weather_icon_label.cget("text"), "\uf0c2")

    def test_cleanup_and_fallbacks(self):
        self.assertEqual(clock.clean_text("a<BR>b<br/>c<br />d"), "a\nb\nc\nd")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            self.assertEqual(clock.load_quotes("01:23", path), [clock.fallback_quote("01:23")])
            (path / "01_23.json").write_text("[]", encoding="utf-8")
            self.assertEqual(clock.load_quotes("01:23", path), [clock.fallback_quote("01:23")])
            (path / "01_23.json").write_text("broken", encoding="utf-8")
            with self.assertLogs(level="ERROR"):
                self.assertEqual(clock.load_quotes("01:23", path), [clock.fallback_quote("01:23")])

    def test_borderless_window_is_fixed_size_and_exit_keys_close(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        clock.LiteratureClock(root, fullscreen=True)
        root.update()
        self.assertTrue(root.overrideredirect())
        self.assertEqual((root.winfo_width(), root.winfo_height()), (1024, 600))
        self.assertEqual(root.cget("cursor"), "none")
        for key in ("Escape", "q", "Q"):
            with self.subTest(key=key), mock.patch.object(root, "destroy") as destroy:
                root.event_generate(f"<KeyPress-{key}>")
                destroy.assert_called_once_with()

    def test_display_cycle_font_fit_and_minute_refresh(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        first = datetime(2026, 1, 1, 12, 0, 30, 500000)
        second = datetime(2026, 1, 1, 12, 1, 0, 50000)
        entries = [
            quote("Before<br />", "Noon", " after"),
            quote("Long passage " * 65, "Noon", " after", "Book", "Writer"),
        ]
        with mock.patch.object(clock, "datetime") as current, \
             mock.patch.object(clock, "load_quotes", return_value=entries) as load, \
             mock.patch.object(clock.random, "randrange", return_value=0), \
             mock.patch.object(root, "after") as after, \
             mock.patch.object(root, "after_cancel"):
            current.now.return_value = first
            app = clock.LiteratureClock(root)
            root.update()
            self.assertEqual(app.body_font.actual("family"), "Libre Baskerville")
            self.assertEqual(app.highlight_font.actual("family"), "Libre Baskerville")
            self.assertEqual(app.highlight_font.actual("weight"), "bold")
            self.assertEqual(app.weather_icon_font.actual("family"), "Font Awesome 6 Free Solid")
            self.assertEqual(app.weather_icon_font.cget("size"), 21)
            self.assertEqual(app.weather_temperature_font.cget("size"), 20)
            self.assertEqual(app.weather_fallback_font.cget("size"), 21)
            self.assertEqual(after.call_args.args[0], 29550)
            self.assertEqual(app.text.get("1.0", "end-1c"), "Before\nNoon after")
            self.assertEqual((app.text.cget("spacing2"), app.text.cget("spacing3")), (13, 18))
            self.assertEqual(app.weather_widget.place_info(), {})
            app.update_weather({
                "temperature": 72.4, "low": 54.2, "weather_code": 0, "is_day": 1,
            })
            root.update_idletasks()
            self.assertEqual(app.weather_icon_label.cget("text"), "\uf185")
            self.assertEqual(app.weather_temperature_label.cget("text"), "72\u00b0")
            self.assertEqual(app.weather_low_label.cget("text"), "| 54\u00b0")
            self.assertEqual(
                app.weather_low_label.cget("font"), str(app.weather_temperature_font)
            )
            self.assertEqual(float(app.weather_widget.place_info()["relx"]), 1.0)
            self.assertEqual(float(app.weather_widget.place_info()["rely"]), 1.0)
            self.assertEqual(app.weather_widget.place_info()["anchor"], "se")
            self.assertEqual(
                app.weather_widget.winfo_x() + app.weather_widget.winfo_width(),
                app.text.winfo_x() + app.text.winfo_width(),
            )
            footer_text_bottom = app.footer.winfo_y() + (
                app.footer.winfo_height() + app.footer.winfo_reqheight()
            ) // 2
            self.assertEqual(
                app.weather_widget.winfo_y() + app.weather_widget.winfo_height(),
                footer_text_bottom,
            )
            self.assertLess(
                app.footer.winfo_x() + app.footer.winfo_width(),
                app.weather_widget.winfo_x(),
            )
            app.weather_icon_font = None
            app.update_weather({
                "temperature": 72.4, "low": 54.2, "weather_code": 3, "is_day": 1,
            })
            self.assertEqual(app.weather_icon_label.cget("text"), "\u2601")
            self.assertEqual(
                app.weather_icon_label.cget("font"), str(app.weather_fallback_font)
            )
            self.assertEqual(app.footer_font.cget("size"), 13)
            self.assertEqual(app.footer_font.cget("slant"), "roman")
            self.assertLessEqual(app.footer.winfo_y() + app.footer.winfo_height(), 600)
            self.assertEqual(tuple(map(str, app.text.tag_ranges("time"))), ("2.0", "2.4"))
            self.assertEqual(app.body_font.cget("size"), 26)
            self.assertEqual(app.highlight_font.cget("size"), 30)
            self.assertEqual([widget.cget("text") for widget in root.winfo_children()
                              if isinstance(widget, tk.Label)], ["Title  \u2022  Author"])
            root.event_generate("<ButtonPress-1>", x=10, y=10)
            root.event_generate("<ButtonRelease-1>", x=10, y=10)
            root.update()
            self.assertEqual(app.index, 1)
            self.assertEqual(app.footer.cget("text"), "Book  \u2022  Writer")
            self.assertLess(app.body_font.cget("size"), 28)
            self.assertEqual(app.highlight_font.cget("size"), app.body_font.cget("size") + 4)
            self.assertLessEqual(
                app.text.count("1.0", "end", "update", "ypixels"), app.text.winfo_height()
            )
            app.tick()
            self.assertEqual(load.call_count, 1)
            current.now.return_value = second
            app.tick()
            self.assertEqual(load.call_count, 2)
            self.assertEqual(app.index, 0)
            self.assertEqual(app.footer.cget("text"), "Title  \u2022  Author")
            current.now.side_effect = [second, datetime(2026, 1, 1, 12, 2, 0)]
            app.tick()
            self.assertEqual(after.call_args.args[0], 50)
            root.focus_force()
            root.event_generate("<KeyPress-space>")
            self.assertEqual(app.index, 1)

    def test_taps_cycle_and_three_quick_taps_exit(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        entries = [quote("One ", "noon", "."), quote("Two ", "noon", ".")]
        with mock.patch.object(clock, "load_quotes", return_value=entries), \
             mock.patch.object(clock.random, "randrange", return_value=0), \
             mock.patch.object(clock.time, "monotonic") as now:
            app = clock.LiteratureClock(root)
            root.update()
            now.return_value = 10
            app.text.event_generate("<ButtonPress-1>", x=10, y=10)
            app.text.event_generate("<ButtonRelease-1>", x=10, y=10)
            self.assertEqual(app.index, 1)
            now.return_value = 12
            root.event_generate("<ButtonPress-1>", x=10, y=10)
            root.event_generate("<ButtonRelease-1>", x=10, y=10)
            self.assertEqual(app.index, 0)
            now.return_value = 12.4
            app.footer.event_generate("<ButtonPress-1>", x=10, y=10)
            app.footer.event_generate("<ButtonRelease-1>", x=10, y=10)
            self.assertEqual(app.index, 1)
            now.return_value = 12.8
            with mock.patch.object(root, "destroy") as destroy:
                root.event_generate("<ButtonPress-1>", x=10, y=10)
                root.event_generate("<ButtonRelease-1>", x=10, y=10)
                destroy.assert_called_once_with()

    def test_long_press_opens_palette_without_cycling_quote(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        with mock.patch.object(clock, "load_quotes", return_value=[
            quote("One ", "noon", "."), quote("Two ", "noon", "."),
        ]), mock.patch.object(clock.random, "randrange", return_value=0):
            app = clock.LiteratureClock(root)
            root.update()
            with mock.patch.object(root, "after", return_value="hold-timer") as after, \
                 mock.patch.object(root, "after_cancel") as after_cancel, \
                 mock.patch.object(app, "open_palette_editor") as open_editor:
                app.begin_press()
                after.assert_called_once_with(clock.COLOR_HOLD_MS, app.on_long_press)
                app.on_long_press()
                app.end_press()
                open_editor.assert_called_once_with()
                after_cancel.assert_not_called()
                self.assertEqual(app.index, 0)

    def test_palette_editor_previews_and_persists_all_colors(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(clock, "COLOR_CONFIG_FILE", Path(directory) / "colors.json"), \
             mock.patch.object(clock, "load_quotes", return_value=[quote("A ", "noon", ".")]):
            app = clock.LiteratureClock(root)
            root.update()
            app.open_palette_editor()
            root.update()
            dialog = app.palette_window
            self.assertIs(dialog.master, root)
            self.assertEqual(dialog.place_info()["anchor"], "center")
            self.assertEqual(set(app.palette_entries), set(clock.DEFAULT_COLORS))
            app.select_palette_color("accent")
            app.hue_canvas.event_generate("<ButtonPress-1>", x=0, y=10)
            app.hue_canvas.event_generate("<ButtonRelease-1>", x=0, y=10)
            app.color_canvas.event_generate(
                "<ButtonPress-1>", x=clock.PICKER_WIDTH - 1, y=0
            )
            app.color_canvas.event_generate(
                "<ButtonRelease-1>", x=clock.PICKER_WIDTH - 1, y=0
            )
            root.update_idletasks()
            self.assertEqual(app.text.tag_cget("time", "foreground"), "#FF0000")
            self.assertEqual(app.palette_entries["accent"].get(), "#FF0000")
            app.color_canvas.event_generate("<ButtonPress-1>", x=0, y=0)
            app.color_canvas.event_generate("<ButtonRelease-1>", x=0, y=0)
            self.assertEqual(app.colors["accent"], "#FFFFFF")
            app.color_canvas.event_generate(
                "<ButtonPress-1>", x=0, y=clock.PICKER_HEIGHT - 1
            )
            app.color_canvas.event_generate(
                "<ButtonRelease-1>", x=0, y=clock.PICKER_HEIGHT - 1
            )
            self.assertEqual(app.colors["accent"], "#000000")
            app.palette_entries["accent"].set("#ABCDEF")
            self.assertEqual(app.text.tag_cget("time", "foreground"), "#ABCDEF")
            self.assertLessEqual(dialog.winfo_height(), 600)
            self.assertLessEqual(dialog.winfo_width(), 1024)
            app.apply_palette_color("background", "#FFFFFF")
            app.apply_palette_color("foreground", "#112233")
            app.apply_palette_color("muted", "#445566")
            self.assertEqual(root.cget("bg"), "#FFFFFF")
            self.assertEqual(app.text.cget("bg"), "#FFFFFF")
            self.assertEqual(app.text.cget("fg"), "#112233")
            self.assertEqual(app.footer.cget("fg"), "#445566")
            self.assertEqual(app.weather_temperature_label.cget("fg"), "#445566")
            self.assertEqual(clock.load_palette(), {
                "background": "#FFFFFF",
                "foreground": "#112233",
                "accent": "#ABCDEF",
                "muted": "#445566",
            })
            app.restore_palette_defaults()
            self.assertEqual(clock.load_palette(), clock.DEFAULT_COLORS)
            app.close_palette_editor()
            root.update_idletasks()
            self.assertFalse(dialog.winfo_exists())

    def test_many_paragraphs_fit_with_requested_spacing(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No Tk display: {error}")
        self.addCleanup(root.destroy)
        passage = quote(("A long line of verse about the evening<br/>" * 15), "midnight", ".")
        with mock.patch.object(clock, "load_quotes", return_value=[passage]):
            app = clock.LiteratureClock(root)
            root.update()
            self.assertLessEqual(
                app.text.count("1.0", "end", "update", "ypixels"), app.text.winfo_height()
            )
            self.assertEqual((app.text.cget("spacing2"), app.text.cget("spacing3")), (13, 18))


if __name__ == "__main__":
    unittest.main()
