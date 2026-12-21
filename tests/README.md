# Installing dependencies

The Python scripts (`sort.py`, `fix.py`, `lint.py`, `compare.py`) declare their
dependencies inline ([PEP 723](https://peps.python.org/pep-0723/)) and
run themselves with [uv](https://docs.astral.sh/uv/). Install uv once:

    curl -LsSf https://astral.sh/uv/install.sh | sh

uv then creates an isolated environment and fetches the required
packages automatically the first time a script runs.

The paper-compilation checks in `run-tests.sh` additionally require a
LaTeX installation (`pdflatex` and `bibtex`).


# Running tests

    ./run-tests.sh

Each script can also be run on its own, e.g.:

    ./lint.py ../abbrv.bib ../literatur.bib ../crossref.bib
    ./compare.py ../crossref.bib ../crossref-short.bib

`fixtures/lint-errors.bib` contains entries that `lint.py` must flag (and a few
that it must accept). When you add a check to `lint.py`, add a matching entry
there and regenerate the expected output with

    ./lint.py fixtures/lint-errors.bib > fixtures/lint-errors.expected
