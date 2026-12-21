#!/usr/bin/env python3
"""Replace BibTeX keys that were renamed in the bib repo during 2026.

Walks all .tex files below the given directories (default: the current
directory) and replaces every old key that appears as an item of a braced key
list, e.g. in \\cite{a, old-key} or \\citet[p.~3]{old-key}.

Usage:
    update-keys.py [-n] [DIR ...]

    -n, --dry-run   Only report what would change.
"""

import argparse
import os
import re
import sys

RENAMES = {
    # 67934de Fix venue of Ontañón's combinatorial bandit paper.
    "ontanon-aaai2013": "ontanon-aiide2013",
    # 190df9d Fix entry types of book chapters, proceedings papers and a journal article.
    "papadimitriou-1985": "papadimitriou-eatcs1985",
    # 5656d19 Fix entries flagged by the DBLP check.
    "joergensen-et-al-icaart2025": "le-et-al-icaart2025",
    # fc0a9c3 Fix entries flagged by the new lint checks.
    "apt-et-al-1988": "apt-et-al-fddlp1988",
    "beasly-1985": "beasley-1985",
    "bron-kerbosch-1973": "bron-kerbosch-cacm1973",
    "chao-et-al-socs2023": "lei-et-al-socs2023",
    "damaris-et-al-ijcai2019": "bento-et-al-ijcai2019",
    "ddv-2015": "ddv-misc2015",
    "de-ghellinck-1960": "de-ghellinck-ccero1960",
    "freark-nfm2021": "vanderberg-nfm2021",
    "haussler-warmuth-1993": "haussler-warmuth-fka1993",
    "holte-hernadvolygi-aaai1999": "holte-hernadvolgyi-aaai1999",
    "hosteteler-et-al-aaai2014": "hostetler-et-al-aaai2014",
    "huffman-1952": "huffman-ire1952",
    "koehler-treinen-1995": "koehler-treinen-emtl1995",
    "korf-aij-1990": "korf-aij1990",
    "lai-robbins-1985": "lai-robbins-aam1985",
    "lavalle-hutchinson-1998": "lavalle-hutchinson-tra1998",
    "little-thiebaux-icaps2007": "little-thiebaux-icaps2007wsipc",
    "mccarthy-1963": "mccarthy-misc1963",
    "reiter2001": "reiter-2001",
    "rey-et-al-fss2015symposia": "reyes-et-al-fss2015symposia",
    "smallwood-sondik-or-1973": "smallwood-sondik-or1973",
    "wolpert-neuralcomputing1996": "wolpert-neco1996",
    "younes-littman-2004": "younes-littman-tr2004",
    "zu-et-al-ijcai2005": "xu-et-al-ijcai2005",
    # fc0a9c3: removed duplicates and a misattributed entry.
    "howe-dahlmann-jair2002": "howe-dahlman-jair2002",
    "xie-et-al-aaai2014a": "xie-et-al-aaai2014",
    "martin-geffner-aij1977": "martelli-aij1977",
    # 71a2bd3 Replace arXiv entries by their archival versions.
    "drexler-et-al-arxiv2026": "drexler-et-al-aamas2027",
    "feldman-domshlak-corr2012": "feldman-domshlak-jair2014",
    "green-et-al-arxiv2021": "green-et-al-qic2021",
    "huang-et-al-arxiv2022": "huang-et-al-icml2022",
    "kaminski-schaub-arxiv2021": "kaminski-schaub-tplp2023",
    "katz-et-al-arxiv2024": "katz-et-al-icaps2024",
    "odonnell-2021": "odonnell-2014",
    "ramesh-et-al-arxiv2021": "ramesh-et-al-icml2021",
    "shakerinava-et-al-arxiv2022": "shakerinava-et-al-neurips2022",
    # 0768f6c Remove arXiv entries that have archival versions.
    "christen-et-al-arxiv2025": "christen-et-al-icaps2025",
    "dold-et-al-arxiv2025": "dold-et-al-icaps2025",
    "drexler-et-al-arxiv2021": "drexler-et-al-kr2021",
    "frances-et-al-arxiv2021": "frances-et-al-aaai2021",
    "ma-et-al-corr2018": "ma-et-al-aaai2020",
    "pereira-et-al-arxiv2026": "pereira-et-al-neurips2026",
    "silver-et-al-corr2017": "silver-et-al-science2018",
    "speck-et-al-arxiv2020": "speck-et-al-icaps2021",
    "valmeekam-et-al-arxiv2023": "valmeekam-et-al-neurips2023",
    # Distinguish the two AAAI 2027 papers.
    "drexler-et-al-aaai2027": "drexler-et-al-aaai2027a",
    # 489598c Add and use proceedings ... ipcl2011.
    "fawcett-et-al-ipc2011b": "fawcett-et-al-ipcl2011",
    "gerevini-et-al-ipc2011": "gerevini-et-al-ipcl2011",
    "vallati-et-al-ipc2011": "vallati-et-al-ipcl2011",
    # bd08f4e Drop superseded correa-et-al-arxiv2025.
    "correa-et-al-arxiv2025": "correa-et-al-neurips2025",
    # f19a817 Remove temporary entry dagstuhl25231-2025.
    "dagstuhl25231-2025": "bjorner-et-al-dagstuhl2025",
}

# A key counts as cited if it is an item of a braced, comma-separated list
# like {a, b}. Whitespace and %-comments may surround the items.
GAP = rb"(?:\s|%[^\n]*\n)*"
BEFORE = rb"([{,]" + GAP + rb")"
AFTER = rb"(?=" + GAP + rb"[,}])"


def key_regex(keys):
    alternatives = b"|".join(
        re.escape(k.encode()) for k in sorted(keys, key=len, reverse=True)
    )
    return re.compile(BEFORE + b"(" + alternatives + b")" + AFTER)


RENAME_RE = key_regex(RENAMES)


def tex_files(roots):
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in sorted(filenames):
                if name.endswith(".tex"):
                    yield os.path.join(dirpath, name)


def line_number(content, pos):
    return content.count(b"\n", 0, pos) + 1


def process(path, dry_run):
    with open(path, "rb") as f:
        content = f.read()

    changes = []

    def replace(match):
        old = match.group(2).decode()
        new = RENAMES[old]
        changes.append((line_number(content, match.start(2)), old, new))
        return match.group(1) + new.encode()

    new_content = RENAME_RE.sub(replace, content)

    for line, old, new in changes:
        print(f"{path}:{line}: {old} -> {new}")

    if changes and not dry_run:
        with open(path, "wb") as f:
            f.write(new_content)
    return len(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("dirs", nargs="*", default=["."], metavar="DIR")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="only report what would change")
    args = parser.parse_args()

    files = changed = replacements = 0
    for path in tex_files(args.dirs):
        files += 1
        n = process(path, args.dry_run)
        if n:
            changed += 1
            replacements += n

    verb = "would change" if args.dry_run else "changed"
    print(f"{files} .tex files scanned, {verb} {replacements} keys in "
          f"{changed} files.", file=sys.stderr)


if __name__ == "__main__":
    main()
