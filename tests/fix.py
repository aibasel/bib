#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///

"""Fix BibTeX entries."""

import argparse
import re


BIBTYPES = [
    "Article", "Book", "InCollection", "InProceedings", "MastersThesis",
    "Misc", "PhdThesis", "Proceedings", "TechReport", "Unpublished",
]

# Keep in sync with ALLOWED_FIELDS in lint.py.
FIELDS = [
    "address", "author", "booktitle", "chapter", "crossref", "doi", "edition",
    "editor", "howpublished", "institution", "journal", "key", "month", "note",
    "number", "organization", "pages", "publisher", "school", "series", "title",
    "type", "url", "volume", "year",
]


def collapse_spaces(line: str) -> str:
    if line.lstrip().startswith("%"):
        return line
    match = re.match(r"(\s*(?:\w+\s*=\s*)?)(.*)$", line)
    assert match  # The pattern matches every line.
    prefix, value = match.groups()
    return prefix + re.sub(r"(?<=\S) {2,}(?=\S)", " ", value)


def fix_bibtex(input_file: str, output_file: str):
    with open(input_file, "r") as f:
        content = f.read()

    errors = []
    inside_entry = False
    for i, line in enumerate(content.splitlines(), start=1):
        # Between entries, only comments and blank lines are allowed (BibTeX
        # silently ignores everything else, e.g., a stray closing brace).
        if inside_entry:
            inside_entry = line != "}"
        elif line.startswith("@"):
            inside_entry = True
        elif line.strip() and not line.startswith("%"):
            errors.append(f"[error] text outside of entries in line {i}: {line}")

        if re.search(r"TODO(?!\([^()]+\))", line):
            errors.append(f"[error] TODOs need the form \"TODO(John)\" (line {i}): {line}")

        try:
            line.encode('ascii')
        except UnicodeEncodeError:
            errors.append(f"[error] non-ASCII character in line {i}: {line}")

        if "\t" in line:
            errors.append(f"[error] tab character in line {i}: {line}")


    # Fix capitalization of BibTeX entry types.
    for typ in BIBTYPES:
        content = re.sub("@" + typ + "\\{", "@" + typ + "{", content, flags=re.IGNORECASE)

    # Fix whitespace.
    for field in FIELDS:
        content = re.sub(r"^\s*" + field + r"\s*=\s*(\S+)", f"  {field} = {' ' * (12 - len(field))}\\g<1>", content, flags=re.IGNORECASE | re.MULTILINE)

    # Collapse repeated spaces within field values (but not the indentation
    # and the alignment after "=").
    content = "\n".join(collapse_spaces(line) for line in content.split("\n"))

    for field in FIELDS:
        for line in re.findall(r"^\s*" + field + r"\s*=\s*\{.*?$", content, flags=re.IGNORECASE | re.MULTILINE):
            errors.append(f"[error] use quotation marks instead of curly braces: {line}")

    if errors:
        raise SystemExit("\n".join(errors))

    with open(output_file, "w") as f:
        f.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', help='Input BibTeX file')
    parser.add_argument('output', help='Output BibTeX file')

    args = parser.parse_args()
    fix_bibtex(args.input, args.output)
