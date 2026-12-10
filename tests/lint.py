#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# dependencies = [
#     "biblib @ git+https://github.com/jendrikseipp/biblib.git@f01642d",
# ]
# ///

"""Run some checks on .bib database(s)."""

import argparse
import collections
import re
import sys
import unicodedata

import biblib.algo
import biblib.bib
import biblib.messages


# Fields that the BibTeX styles we use understand. BibTeX silently ignores all
# other fields (e.g., "editors" or "issue"). Keep in sync with fix.py.
ALLOWED_FIELDS = {
    "address", "author", "booktitle", "chapter", "crossref", "doi", "edition",
    "editor", "howpublished", "institution", "journal", "key", "month", "note",
    "number", "organization", "pages", "publisher", "school", "series", "title",
    "type", "url", "volume", "year",
}

# Fields that an entry inherits from its crossref and must therefore not set
# itself.
CROSSREF_FIELDS = [
    "address", "booktitle", "editor", "organization", "publisher", "series", "year",
]

# People who publish under a single name.
MONONYMS = {"Anbulagan", "Lindawati", "Mausam"}

# arXiv entries that use "corr" instead of "arxiv" in their bibkey for legacy
# reasons. Do not add new entries here.
LEGACY_CORR_KEYS = {"suda-corr2013", "xu-et-al-corr2011"}

# Fields whose values should use @String macros if they occur repeatedly.
MACRO_FIELDS = ["journal", "series", "publisher", "institution", "school"]
QUOTED_MACRO_FIELD = re.compile(
    r'^\s*(' + "|".join(MACRO_FIELDS) + r')\s*=\s*"((?:[^"{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)"',
    re.M | re.I)

ARXIV_HOWPUBLISHED = re.compile(
    r"arXiv:(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7}) \[[a-z-]+(?:\.[A-Za-z-]+)?\]")

# Spellings that bibkeys use for non-ASCII letters, in addition to the base
# letter (e.g., "mueller" and "muller" for M{\"u}ller).
TRANSLITERATIONS = {"ä": "ae", "ö": "oe", "ü": "ue", "å": "aa", "ø": "oe"}
BASE_LETTERS = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "ı": "i", "ȷ": "j"}


def read_raw_entries(path):
    """Map the bibkeys in the given file to the entry text."""
    with open(path) as f:
        text = f.read()
    return {
        m.group(1): m.group(0)
        for m in re.finditer(r"^@\w+\{([^,\s]+),.*?^\}", text, re.M | re.S)
    }


def read_macros(path):
    with open(path) as f:
        return dict(re.findall(r'^@String\{(\w+)\s*=\s*"(.*)"\}', f.read(), re.M | re.I))


def tex_to_text(tex):
    try:
        return biblib.algo.tex_to_unicode(tex)
    except biblib.messages.InputError:
        return tex.replace("{", "").replace("}", "")


def ascii_spellings(tex):
    """Return the lowercase ASCII spellings of a TeX string that bibkeys may use.

    Spaces, hyphens and other non-letters are dropped, so "van der Berg"
    becomes "vanderberg".
    """
    text = tex_to_text(tex).lower()
    spellings = set()
    for table in [TRANSLITERATIONS, {}]:
        spelling = "".join(table.get(c, BASE_LETTERS.get(c, c)) for c in text)
        spelling = unicodedata.normalize("NFKD", spelling).encode("ascii", "ignore").decode()
        spellings.add(re.sub(r"[^a-z0-9]", "", spelling))
    return spellings


def surname_spellings(name):
    """Return the spellings of a person's surname that bibkeys may use.

    Bibkeys may use the full surname with or without "von" part, or any part
    of a compound surname (e.g., "segovia" for "Segovia-Aguas").
    """
    spellings = ascii_spellings(name.last) | ascii_spellings(f"{name.von} {name.last}")
    for part in re.split(r"[\s-]+", tex_to_text(name.last)):
        spellings |= ascii_spellings(part)
    return {s for s in spellings if s}


def is_corporate(name):
    """Corporate authors are written in braces, e.g., "{Kimi Team}"."""
    return (not name.first and not name.von and name.last.startswith("{")
            and name.last.endswith("}"))


def depth0_backslashes(value):
    """Yield the positions of backslashes outside of braces."""
    depth = 0
    for pos, char in enumerate(value):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char == "\\" and depth == 0:
            yield pos


def normalize_title(title):
    return re.sub(r"[^a-z0-9]", "", tex_to_text(title).lower())


def venue(entry):
    for field in ["journal", "booktitle", "howpublished", "school", "institution", "publisher"]:
        if field in entry:
            return " ".join(entry[field].split()).lower()
    return ""


def is_arxiv_key(key):
    return bool(re.search(r"-(arxiv|corr)\d{4}", key))


def check_author_names(entry, print_error):
    """Catch broken name lists, e.g., "Fern and a Vi{\\'e}gas" for "Fernanda Vi{\\'e}gas"."""
    for field in ["author", "editor"]:
        if field not in entry:
            continue
        if any(pos == 0 or entry[field][pos - 1].isspace()
               for pos in depth0_backslashes(entry[field])):
            # BibTeX parses a word starting with an unbraced accent as a lowercase
            # "von" part, which breaks name formatting and sorting.
            print_error(f"wrap accent at the start of a name in braces (e.g., {{\\'A}}lvaro) in {field} field",
                        entry[field])
        for name in entry.authors(field):
            if name.is_others() or is_corporate(name):
                continue
            if not name.first and tex_to_text(name.last) not in MONONYMS:
                print_error(f"add first name, brace corporate author, or add mononym to MONONYMS in {field} field",
                            name.pretty())
            # Words in braces (e.g., {AMiT}) are spelled intentionally.
            unbraced = f"{name.first} {name.last}"
            while "{" in unbraced:
                unbraced = re.sub(r"\{[^{}]*\}", " ", unbraced)
            if re.search(r"\b[A-Z]{2}[a-z]", unbraced):
                print_error(f"fix capitalization of name in {field} field", name.pretty())


def check_bibkey_surnames(entry, print_error):
    """Check that the bibkey starts with the surname(s) of the author(s)."""
    if "author" not in entry or entry.typ == "proceedings":
        return
    names = [name for name in entry.authors() if not name.is_others()]
    if not names or is_corporate(names[0]):
        return
    key = entry.key.replace("-", "")
    first = surname_spellings(names[0])
    if not any(key.startswith(s) for s in first):
        print_error("bibkey must start with the surname of the first author", names[0].pretty())
    elif len(names) == 2 and "-et-al-" not in entry.key:
        second = surname_spellings(names[1])
        if not any(key.startswith(s1 + s2) for s1 in first for s2 in second):
            print_error("bibkey must start with the surnames of both authors", entry["author"])


def check_bibkey_venue(entry, print_error):
    """Books use <authors>-<year>, all other publications <authors>-<venue><year>."""
    if entry.typ == "proceedings":
        return
    if entry.typ == "book":
        if not re.search(r"-\d{4}[a-z]?$", entry.key):
            print_error("bibkey of book must end with -<year>", entry.key)
    elif not re.search(r"-[a-z]+\d{4}(?!\d)", entry.key):
        print_error("bibkey must contain -<venue><year>", entry.key)


def check_arxiv(entry, print_error):
    if is_arxiv_key(entry.key):
        if "-corr" in entry.key and entry.key not in LEGACY_CORR_KEYS:
            print_error("use arxiv instead of corr in bibkey", entry.key)
        if entry.typ != "misc":
            print_error("use @Misc for arXiv preprints", entry.typ)
        if not ARXIV_HOWPUBLISHED.fullmatch(entry.get("howpublished", "")):
            print_error("use howpublished = \"arXiv:<id> [<primary category>]\" without version suffix",
                        entry.get("howpublished"))
    elif entry.typ != "proceedings":
        for field in ["howpublished", "journal", "booktitle", "note"]:
            if "arxiv" in entry.get(field, "").lower():
                print_error("use arxiv in bibkey of arXiv preprint", entry[field])


def normalize_name(value):
    """Normalize a name in one of the MACRO_FIELDS for comparisons."""
    value = value.replace("\\&", "&").replace("{", "").replace("}", "")
    return re.sub(r"^the ", "", " ".join(value.split()).lower())


def quoted_macro_fields(raw_entry):
    """Yield (field, value) for all quoted values of fields that should use macros."""
    for match in QUOTED_MACRO_FIELD.finditer(raw_entry):
        yield match.group(1).lower(), match.group(2)


def check_macro_fields(raw_entry, macro_names, quoted_counts, print_error):
    """Names that have a macro must use it, so that the short form is used where
    appropriate. Names that appear in several entries need a macro."""
    for field, value in quoted_macro_fields(raw_entry):
        name = normalize_name(value)
        if name in macro_names:
            print_error(f"use {field} = {macro_names[name]} instead of quoted name", value)
        elif quoted_counts[name] >= 2:
            print_error(f"{field} used in {quoted_counts[name]} entries, add a macro for it to "
                        "abbrv.bib and abbrv-short.bib", value)


def check_crossref_usage(entry, proceedings, print_error):
    """Check an entry (with unresolved crossref) for missing or shadowed crossrefs."""
    if "crossref" in entry:
        for field in CROSSREF_FIELDS:
            if field in entry:
                print_error(f"remove {field} field, which the crossref provides", entry[field])
    elif entry.typ == "inproceedings":
        venue_part = entry.key.rsplit("-", 1)[-1]
        for candidate in [venue_part, re.sub(r"(?<=\d)[a-z]$", "", venue_part)]:
            if candidate in proceedings:
                print_error("use crossref for existing proceedings", candidate)
                break


def main():
    arg_parser = argparse.ArgumentParser(description=__doc__)
    arg_parser.add_argument("bib", nargs="+", help=".bib file(s) to process")
    args = arg_parser.parse_args()

    raw_entries = {}
    macros = {}
    for path in args.bib:
        raw_entries.update(read_raw_entries(path))
        macros.update(read_macros(path))

    try:
        db = biblib.bib.Parser().parse([open(path) for path in args.bib], log_fp=sys.stderr).get_entries()
    except biblib.messages.InputError:
        sys.exit(1)

    unresolved = {key: entry.copy() for key, entry in db.items()}
    proceedings = {entry["crossref"] for entry in db.values() if "crossref" in entry}
    proceedings |= {key for key, entry in db.items() if entry.typ == "proceedings"}
    positions = {key: index for index, key in enumerate(db)}

    # Resolving crossrefs deletes the "crossref" field, so we duplicate it for the tests.
    for entry in db.values():
        crossref = entry.get("crossref")
        if crossref:
            part_match = re.match(r"(.*\d+)part\d+$", crossref)
            if part_match:
                crossref = part_match.group(1)
            entry["crossref-for-tests"] = crossref

    db = biblib.bib.resolve_crossrefs(db, min_crossrefs=999)

    titles = collections.defaultdict(list)
    for entry in db.values():
        if entry.typ != "proceedings" and "title" in entry:
            titles[normalize_title(entry["title"])].append(entry)

    macro_names = {}
    for macro, expansion in macros.items():
        macro_names[normalize_name(macro)] = macro
        macro_names[normalize_name(expansion)] = macro
    quoted_counts = collections.Counter(
        normalize_name(value) for raw_entry in raw_entries.values() for _, value in quoted_macro_fields(raw_entry))

    num_errors = 0
    for entry in db.values():

        def print_error(msg, field):
            nonlocal num_errors
            print(f"[{entry.key}] {msg}: {field}")
            num_errors += 1

        raw_entry = raw_entries.get(entry.key, "")

        for field in sorted(set(unresolved[entry.key]) - ALLOWED_FIELDS):
            print_error("unknown field (BibTeX ignores it)", field)

        check_author_names(entry, print_error)
        check_bibkey_surnames(entry, print_error)
        if entry.key not in proceedings:
            check_bibkey_venue(entry, print_error)
        check_arxiv(entry, print_error)
        check_macro_fields(raw_entry, macro_names, quoted_counts, print_error)
        check_crossref_usage(unresolved[entry.key], proceedings, print_error)

        # Duplicates: entries with the same title, year and venue, and arXiv
        # entries for which an archival version exists.
        if entry.typ != "proceedings" and "title" in entry:
            for other in titles[normalize_title(entry["title"])]:
                if other is entry:
                    continue
                if is_arxiv_key(entry.key) and not is_arxiv_key(other.key):
                    print_error("remove arXiv entry, the archival version exists", other.key)
                elif (other.get("year") == entry.get("year") and venue(other) == venue(entry)
                      and positions[other.key] < positions[entry.key]):
                    print_error("duplicate entry", other.key)

        if "author" in entry:
            if len(entry.authors()) >= 3 and "-et-al-" not in entry.key:
                print_error("use -et-al- in bibkey if there are three or more authors", entry["author"])
            elif len(entry.authors()) < 3 and "-et-al-" in entry.key and " and others" not in entry["author"]:
                print_error("use all surnames in bibkey (instead of -et-al-) for papers with 1-2 authors", entry["author"])

        crossref = entry.get("crossref-for-tests")
        if crossref and not re.match(fr"\S*{crossref}[a-z]?", entry.key):
            print_error("crossref does not match bibkey", crossref)

        # Theses must use a bibkey of the form surname-{bsc,msc,phd}YEAR (the
        # surname may consist of multiple hyphen-separated parts). The German
        # degree markers diplomarbeit/studienarbeit/habilitation are also allowed.
        markers = "bsc|msc|phd|diplomarbeit|studienarbeit|habilitation"
        is_thesis = entry.typ in ("mastersthesis", "phdthesis")
        if (is_thesis or re.search(fr"-({markers})", entry.key, re.IGNORECASE)) and not re.fullmatch(fr"[a-z]+(?:-[a-z]+)*-({markers})\d{{4}}", entry.key):
            print_error("thesis bibkey must have the form surname-{bsc,msc,phd}YEAR", entry.key)

        # Proceedings repeat their title in the booktitle field (which citing
        # entries inherit), so the two must not diverge.
        if entry.typ == "proceedings" and "title" in entry and "booktitle" in entry:
            if " ".join(entry["title"].split()) != " ".join(entry["booktitle"].split()):
                print_error("title and booktitle of proceedings differ", entry["booktitle"])

        # Years mentioned in the venue name must match the year field.
        for field in ["title", "booktitle"] if entry.typ == "proceedings" else ["booktitle"]:
            for year in re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", entry.get(field, "")):
                if year != entry.get("year"):
                    print_error(f"year {year} in {field} does not match year field", entry.get("year"))

        if "doi" in entry and not re.fullmatch(r"10\.\d+(?:\.\d+)*/\S+", entry["doi"]):
            print_error(r"use a plain DOI (10.<prefix>/<suffix>) without a URL, doi: prefix, or \url{...}", entry["doi"])

        if entry.typ == "misc":
            howpublished = entry.get("howpublished", "")
            if not howpublished.strip():
                print_error("add a nonempty howpublished field", howpublished)
            if "url" in entry:
                print_error("remove url field and use howpublished instead", entry["url"])

        if entry.typ != "proceedings":
            if ("author" in entry and "," in entry["author"] and
                not any(x in entry["author"] for x in ["Jr.", "II", "III", "IV"])):
                print_error("remove commas from author field", entry["author"])

            year_in_key = re.search(r"(?<!\d)\d{4}(?!\d)", entry.key)
            if not year_in_key:
                print_error("add four-digit year to bibkey", entry.key)
            elif "year" not in entry:
                print_error("add year field", entry.key)
            elif int(year_in_key.group()) != int(entry["year"]):
                print_error("year in bibkey does not match year field", entry['year'])

            pages = entry.get("pages")
            if pages and "-" in pages and not "--" in pages:
                print_error("replace hyphen in pages field with double hyphen", entry["pages"])

            # Match sequences with at least one uppercase letter after the first position that are not enclosed in curly braces:
            # - (?<!\{) and (?!\}) are negative lookbehind and lookahead assertions to ensure that the match is not enclosed in curly braces
            # - \b asserts a word boundary
            # - [a-zA-Z0-9]+ matches one or more alphanumeric characters
            # - [A-Z] matches an uppercase letter
            # - \S* matches zero or more non-whitespace characters
            if re.search(r"(?<!\{)\b[a-zA-Z0-9]+[A-Z]\S*\b(?!\})", entry.get("title", "")):
                print_error("escape (partially) uppercase word in title field with curly braces", entry["title"])

    if num_errors:
        sys.exit(f"Found {num_errors} errors.")


if __name__ == "__main__":
    main()
