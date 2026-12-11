"""Examples in docstrings and docs print what they say they print.

The Fable 2026-12-10 text review (Finding 15) found two failing doctests and
three documentation examples whose shown output was not what the code prints
(a ``LANGUAGES`` loop in the wrong order, a repr shown in hex that prints in
decimal, a table shown aligned that printed unaligned).  Nothing ran them.
These tests do: every docstring example in the package through ``doctest``,
and every ```` ```pycon ```` block in README.md and docs/.  An example meant
to be checked goes in a ``pycon`` block; a ``python`` block is illustration.

Finding 16 of the same review found docstring cross-references that led
nowhere (``crcglot.detect.detect``) or to a private name
(``crcglot._c.c_crc_many``, with public ``generic_crc_many`` beside it);
those are checked here too.
"""

from __future__ import annotations

import dataclasses
import doctest
import importlib
import inspect
import pkgutil
import re
from pathlib import Path

import pytest

import crcglot

_ROOT = Path(__file__).resolve().parents[1]

#: Every module in the package, the package itself included.  The MCP
#: server's modules import the optional ``mcp`` extra, so they carry the
#: ``mcp`` marker (see conftest's ``--no-mcp``).
_MODULES = [
    pytest.param(name, id=name, marks=pytest.mark.mcp)
    if name.startswith("crcglot.mcp.")
    else pytest.param(name, id=name)
    for name in ["crcglot"]
    + [m.name for m in pkgutil.walk_packages(crcglot.__path__, "crcglot.")]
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


#: A Sphinx role pointing into the package: :func:`crcglot.x`, :class:`~crcglot.y.Z`.
_ROLE_REF = re.compile(
    r":(?:func|class|meth|attr|data|mod|exc):`~?(crcglot(?:\.\w+)+)`"
)

#: A member of a private module (``crcglot._c.c_crc_many``) or a role naming a
#: private module.  A bare module name (``crcglot._c`` in ``backend``) is fine.
_PRIVATE_REF = re.compile(r"crcglot\._\w+\.\w+|:\w+:`~?crcglot\._\w+`")


def _resolves(path: str) -> bool:
    obj: object = crcglot
    for part in path.split(".")[1:]:
        if hasattr(obj, part):
            obj = getattr(obj, part)
        elif isinstance(obj, type) and dataclasses.is_dataclass(obj):
            # A dataclass field with no default is not a class attribute.
            return part in {f.name for f in dataclasses.fields(obj)}
        elif inspect.ismodule(obj):
            try:
                obj = importlib.import_module(f"{obj.__name__}.{part}")
            except ImportError:
                return False
        else:
            return False
    return True


def _public_docstrings() -> list[tuple[str, str]]:
    out = []
    for name in crcglot.__all__:
        obj = getattr(crcglot, name)
        out.append((name, inspect.getdoc(obj) or ""))
        if inspect.isclass(obj):
            for member, value in vars(obj).items():
                if not member.startswith("_"):
                    out.append((f"{name}.{member}", inspect.getdoc(value) or ""))
    return out


class TestDocstringCrossReferences:
    """Docstring cross-references lead somewhere a caller may go."""

    @pytest.mark.parametrize(
        "into_mcp",
        [
            pytest.param(False, id="core"),
            # Resolving crcglot.mcp.server imports the mcp extra.
            pytest.param(True, id="mcp-server", marks=pytest.mark.mcp),
        ],
    )
    def test_every_role_reference_resolves(self, into_mcp):
        # Arrange
        sources = sorted((_ROOT / "src" / "crcglot").rglob("*.py"))

        # Act
        dead = [
            f"{path.relative_to(_ROOT)}:{line_no}: {match.group(1)}"
            for path in sources
            for line_no, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            )
            for match in _ROLE_REF.finditer(line)
            if match.group(1).startswith("crcglot.mcp.") == into_mcp
            and not _resolves(match.group(1))
        ]

        # Assert
        assert dead == [], "cross-references that resolve to nothing:\n" + "\n".join(
            dead
        )

    def test_public_docstrings_point_at_public_names(self):
        # Act
        private = [
            f"{name}: {match.group(0)}"
            for name, doc in _public_docstrings()
            for match in _PRIVATE_REF.finditer(doc)
        ]

        # Assert
        assert private == [], (
            "public docstrings sending callers to private names:\n" + "\n".join(private)
        )


class TestImportSurfaceClaim:
    """docs/api.md's account of the import surface names what the root lacks.

    Regression for Finding 17 of the Fable 2026-12-10 text review: docs/api.md
    said ``from crcglot import ...`` covers everything, while the docs used
    ``COMMENT_STYLES``, ``ProvInfo``, ``build_prov`` and
    ``comment_styles_for_language``, none of them importable from the root.
    Every ``crcglot.comments`` name the docs use but the root lacks must be
    listed in the paragraph that describes the root.
    """

    def test_names_outside_the_root_are_listed_with_the_claim(self):
        # Arrange
        import crcglot.comments

        docs = "".join(p.read_text(encoding="utf-8") for p in _PAGES)
        intro = (_ROOT / "docs" / "api.md").read_text(encoding="utf-8").split("\n\n")[1]
        outside = [
            name
            for name in crcglot.comments.__all__
            if name not in crcglot.__all__ and f"`{name}" in docs
        ]

        # Act
        unlisted = [name for name in outside if f"`{name}`" not in intro]

        # Assert
        assert outside != [], "expected docs to use some crcglot.comments names"
        assert unlisted == [], (
            f"docs/api.md's import-surface paragraph omits {unlisted}, which "
            f"the docs use and the root does not export"
        )
