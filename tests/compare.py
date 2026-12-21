#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///

"""Check that the long and short form of a .bib file define the same macros
and the same entries (with matching entry types and years)."""

import argparse
import re
import sys


def read(path):
    with open(path) as f:
        text = f.read()
    macros = set(re.findall(r"^@String\{(\w+)\s*=", text, re.M | re.I))
    entries = {}
    for m in re.finditer(r"^@(\w+)\{([^,\s]+),(.*?)^\}", text, re.M | re.S):
        typ, key, body = m.groups()
        year = re.search(r'^\s*year\s*=\s*"(\d+)"', body, re.M)
        entries[key] = (typ.lower(), year.group(1) if year else None)
    return macros, entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("long", help="long form, e.g., crossref.bib")
    parser.add_argument("short", help="short form, e.g., crossref-short.bib")
    args = parser.parse_args()

    long_macros, long_entries = read(args.long)
    short_macros, short_entries = read(args.short)

    errors = []
    for name, missing_in, keys in [
            ("macro", args.short, sorted(long_macros - short_macros)),
            ("macro", args.long, sorted(short_macros - long_macros)),
            ("entry", args.short, sorted(set(long_entries) - set(short_entries))),
            ("entry", args.long, sorted(set(short_entries) - set(long_entries)))]:
        for key in keys:
            errors.append(f"[{key}] {name} missing in {missing_in}")

    for key in sorted(set(long_entries) & set(short_entries)):
        (long_type, long_year), (short_type, short_year) = long_entries[key], short_entries[key]
        if long_type != short_type:
            errors.append(f"[{key}] entry types differ: {long_type} vs. {short_type}")
        if long_year != short_year:
            errors.append(f"[{key}] years differ: {long_year} vs. {short_year}")

    if errors:
        print("\n".join(errors))
        sys.exit(f"Found {len(errors)} errors.")


if __name__ == "__main__":
    main()
