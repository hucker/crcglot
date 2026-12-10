"""Examples in docstrings and docs print what they say they print.

The Fable 2026-12-10 text review (Finding 15) found two failing doctests and
three documentation examples whose shown output was not what the code prints
(a ``LANGUAGES`` loop in the wrong order, a repr shown in hex that prints in
decimal, a table shown aligned that printed unaligned).  Nothing ran them.
These tests do: every docstring example in the package through ``doctest``,
and every ```` ```pycon ```` block in README.md and docs/.  An example meant
to be checked goes in a ``pycon`` block; a ``python`` block is illustration.
"""

from __future__ import annotations

import doctest
import importlib
import pkgutil
import re
from pathlib import Path

import pytest

import crcglot

_ROOT = Path(__file__).resolve().parents[1]

#: Every module in the package, the package itself included.
_MODULES = ["crcglot"] + [
    m.name for m in pkgutil.walk_packages(crcglot.__path__, "crcglot.")
]

#: README and docs/, minus the verification reports (written as reviewed,
#: never edited, so their quoted output is history, not a claim).
_PAGES = [_ROOT / "README.md"] + sorted(p for p in (_ROOT / "docs").glob("*.md"))

_PYCON = re.compile(r"^```pycon\n(.*?)^```", re.MULTILINE | re.DOTALL)


def _run(test: doctest.DocTest) -> tuple[int, str]:
    out: list[str] = []
    runner = doctest.DocTestRunner()
    runner.run(test, out=out.append)
    return runner.failures, "".join(out)


class TestDocstringExamples:
    """Every ``>>>`` example in a crcglot docstring runs and prints what it shows."""

    @pytest.mark.parametrize("module_name", _MODULES)
    def test_module_docstring_examples_pass(self, module_name):
        # Arrange
        module = importlib.import_module(module_name)
        tests = doctest.DocTestFinder().find(module)

        # Act
        failures = []
        for test in tests:
            failed, report = _run(test)
            if failed:
                failures.append(report)

        # Assert
        assert failures == [], f"{module_name} doctests failed:\n" + "\n".join(failures)


class TestPageExamples:
    """Every ```` ```pycon ```` block in README.md and docs/ prints what it shows."""

    def test_the_pages_carry_checked_examples(self):
        # Assert -- an empty set would let the next test pass vacuously.
        actual = sum(len(_PYCON.findall(p.read_text(encoding="utf-8"))) for p in _PAGES)
        assert actual >= 3, f"expected the pycon examples in docs/; found {actual}"

    @pytest.mark.parametrize("page", _PAGES, ids=lambda p: p.name)
    def test_pycon_blocks_print_what_the_page_shows(self, page):
        # Arrange
        blocks = _PYCON.findall(page.read_text(encoding="utf-8"))
        parser = doctest.DocTestParser()

        # Act
        failures = []
        for i, block in enumerate(blocks):
            test = parser.get_doctest(block, {}, f"{page.name}[{i}]", str(page), 0)
            failed, report = _run(test)
            if failed:
                failures.append(report)

        # Assert
        assert failures == [], f"{page.name} examples failed:\n" + "\n".join(failures)
