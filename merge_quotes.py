#!/usr/bin/env python3
"""Merge pipe-delimited literature quotes into the minute files."""

import argparse
import csv
import json
import logging
import os
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parent
BREAKS = re.compile(r"<br\s*/?\s*>", re.IGNORECASE)
TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z")
HEADER = ["time", "phrase", "quote", "title", "author"]


def quote_key(quote):
    text = quote["quote_first"] + quote["quote_time_case"] + quote["quote_last"]
    return quote["title"].strip().casefold(), " ".join(BREAKS.sub(" ", text).split())


def read_quotes(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as source:
        quotes = json.load(source)
    if not isinstance(quotes, list):
        raise ValueError(f"{path}: expected a JSON array")
    for quote in quotes:
        if not isinstance(quote, dict) or not all(
            isinstance(quote.get(key), str)
            for key in ("quote_first", "quote_time_case", "quote_last", "title")
        ):
            raise ValueError(f"{path}: invalid quote entry")
    return quotes


def write_quotes(path, quotes):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, newline="\n"
        ) as output:
            temporary = Path(output.name)
            json.dump(quotes, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def merge(csv_path, times_dir, keep_unmatched=False):
    if not times_dir.is_dir():
        raise ValueError(f"Quote directory does not exist: {times_dir}")

    slots = [f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in range(60)]
    paths = {slot: times_dir / f"{slot.replace(':', '_')}.json" for slot in slots}
    quotes = {slot: read_quotes(path) for slot, path in paths.items()}
    keys = {slot: {quote_key(quote) for quote in entries} for slot, entries in quotes.items()}
    changed = set()
    added = duplicates = unmatched = invalid = 0

    with csv_path.open(encoding="utf-8-sig", errors="replace", newline="") as source:
        reader = csv.reader(source, delimiter="|", strict=True)
        for row in reader:
            line = reader.line_num
            if [field.strip().lower() for field in row] == HEADER:
                continue
            if len(row) != 5:
                logging.warning("Line %d: expected 5 fields, got %d", line, len(row))
                invalid += 1
                continue
            slot, phrase, full_quote, title, author = row
            slot = slot.strip()
            if not TIME.fullmatch(slot):
                logging.warning("Line %d: invalid time %r", line, slot)
                invalid += 1
                continue
            match = re.search(re.escape(phrase), full_quote, re.IGNORECASE) if phrase else None
            if match is None:
                logging.warning("Line %d (%s): time phrase not found", line, slot)
                unmatched += 1
                if not keep_unmatched:
                    continue
                first, time_case, last = full_quote, "", ""
            else:
                first = full_quote[:match.start()]
                time_case = match.group()
                last = full_quote[match.end():]
            quote = {
                "time": slot,
                "quote_first": first,
                "quote_time_case": time_case,
                "quote_last": last,
                "title": title.strip(),
                "author": author.strip(),
                "sfw": "yes",
            }
            key = quote_key(quote)
            if key in keys[slot]:
                duplicates += 1
                continue
            quotes[slot].append(quote)
            keys[slot].add(key)
            changed.add(slot)
            added += 1

    for slot in sorted(changed):
        write_quotes(paths[slot], quotes[slot])
    empty = [slot for slot in slots if not quotes[slot]]
    print(f"Added: {added}; duplicates skipped: {duplicates}; unmatched: {unmatched}; invalid: {invalid}")
    print(f"Empty slots ({len(empty)} of 1440): {', '.join(empty) if empty else 'none'}")
    return added, duplicates, unmatched, invalid, empty


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path, default=ROOT / "extra_quotes.csv")
    parser.add_argument("--times-dir", type=Path, default=ROOT / "times")
    parser.add_argument("--keep-unmatched", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    try:
        _, _, _, invalid, _ = merge(args.csv, args.times_dir, args.keep_unmatched)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    return 1 if invalid else 0


if __name__ == "__main__":
    raise SystemExit(main())
