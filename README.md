# Literature Clock

A Python desktop clock that tells time through literary quotations. Instead of
showing numerals, it displays a passage associated with the current minute and
highlights the words that mark the time.

Designed for a quiet, always-on 1024 × 600 display, the clock pairs a
borderless Tkinter interface with bundled typography, an optional live weather
widget, and a Raspberry Pi installer.

## Features

- **Time-aware quotations:** loads passages from the matching minute across
  1,440 minute-specific JSON files and rotates through alternatives on click,
  touch, or Space.
- **Reading-focused display:** fixed 1024 × 600 layout, e-reader-inspired
  palette, Libre Baskerville typography, and automatic text sizing for long
  passages.
- **Touch customization:** hold the display for three seconds to open a
  four-color editor with a visual color picker and optional hex fields. Changes
  preview immediately and are saved for the next launch.
- **Optional weather:** current temperature, daily low, and condition icon
  from Open-Meteo. Fetches run in a background thread, refresh every 45
  minutes, and use a local cache when offline.
- **Raspberry Pi startup:** installer configures a user-level systemd service,
  desktop autostart, and a clickable desktop launcher.
- **Quote maintenance:** CSV importer validates, matches, and deduplicates
  additional passages before updating the minute-specific JSON files.

## Run the clock

Requires Python 3 and Tkinter. On Raspberry Pi OS or Debian-based Linux:

```sh
sudo apt install python3 python3-tk fontconfig libfontconfig1
python3 clock.py
```

The default window is borderless and sized to 1024 × 600. Use `--windowed` to
show normal window decorations.

| Action | Result |
| --- | --- |
| Click, tap, or press Space | Show another quote for this minute |
| Hold the display for 3 seconds | Open the color editor |
| Triple-tap quickly | Exit the clock |
| Press Escape or Q | Exit the clock |

The clock uses the computer's local time. No third-party Python packages are
required.

In the color editor, select **Adjust** beside an item, choose a hue from the
rainbow strip, then tap or drag in the color area to choose its shade. Hex
fields are available for precise colors; **Restore defaults** resets the palette.

## Weather configuration

The widget defaults to Phoenix, Arizona. Edit `LATITUDE`, `LONGITUDE`, and
`TEMP_UNIT` near the top of `clock.py` to change the location or use Celsius.
Weather comes from [Open-Meteo](https://open-meteo.com/) and requires no API
key. Network failures are handled without blocking the clock: the last
successful reading is cached in the ignored `weather_cache.json` file; if no
cache exists yet, the widget stays hidden until a fetch succeeds.

Font Awesome Free Solid 6.7.2 supplies the condition icons. The Raspberry Pi
installer copies it to the current user's font directory and refreshes the
Fontconfig cache. To install or refresh it manually:

```sh
mkdir -p ~/.local/share/fonts
cp fonts/fa-solid-900.ttf ~/.local/share/fonts/
fc-cache -f
```

If Font Awesome is unavailable, the widget uses Unicode weather symbols,
including a sun symbol for clear daytime conditions.

## Raspberry Pi installation

On Raspberry Pi OS with a desktop, run the installer as the desktop user—not
with `sudo`:

```sh
python3 setup_pi.py
```

The installer asks before making changes, installs Python/Tk and Fontconfig,
and configures startup for the current checkout. It requires an internet
connection, `sudo`, and a Debian-based system with systemd. It creates:

- A user-level `litclock.service` that starts with the graphical desktop and
  restarts if the application fails.
- A desktop autostart entry.
- `~/Desktop/litclock.desktop`, an executable launcher for starting the clock
  again after closing it.
- The bundled Font Awesome font in `~/.local/share/fonts`, with the font cache
  refreshed so the weather icon is available to Tkinter.

The installer starts the clock immediately when run from a desktop session.
Otherwise, it starts at the next desktop login. Re-run it if you move the
checkout so the service and launcher point to the new location. The installer
can also open `raspi-config` to help configure desktop auto-login and disable
screen blanking, then asks you to confirm both settings before continuing.

To start the service again from a terminal in the graphical session:

```sh
python3 setup_pi.py --session-start
```

For diagnostics:

```sh
systemctl --user status litclock.service
journalctl --user -u litclock.service
```

Verify desktop startup before enabling Raspberry Pi OS's read-only overlay
filesystem. Changes made while the overlay is active may not persist.

## Add quotations

Import additional quotes from a UTF-8, pipe-delimited CSV:

```sh
python3 merge_quotes.py [extra_quotes.csv]
```

Each row contains a time, the matching time phrase, the full passage, book
title, and author:

```text
HH:MM|time phrase|full quote|title|author
```

The importer matches the time phrase without regard to case, reports
unmatched or invalid rows, and skips duplicates based on normalized quote
text and title. Standard CSV quoting allows a field to contain a pipe. Use
`--keep-unmatched` to import passages even when the time phrase is absent, or
`--times-dir` to select a different quote directory. Updated JSON files are
written atomically. Back up `times/` before importing if you may need to roll
back.

## Project layout

```text
clock.py             Tkinter application and weather widget
merge_quotes.py      Quote CSV importer
setup_pi.py          Raspberry Pi installation and launcher setup
litclock.service     User systemd service template
times/               Minute-specific quote JSON files
fonts/               Libre Baskerville and Font Awesome font files
tests/               Unit and Tkinter behavior tests
```

Run the test suite with:

```sh
python -m unittest discover -s tests -v
```

Tests cover quote parsing and importing, clock controls and layout, weather
response/cache handling, and Raspberry Pi setup files.

## Font licenses

Libre Baskerville is from [Google Fonts](https://github.com/google/fonts/tree/658d6674d14c20ddb6ccc70288f902f04c2bbdc4/ofl/librebaskerville)
and is licensed under the [SIL Open Font License 1.1](fonts/OFL.txt).
Font Awesome Free Solid is licensed under the SIL Open Font License 1.1; see
[`fonts/FONT-AWESOME-LICENSE.txt`](fonts/FONT-AWESOME-LICENSE.txt).
