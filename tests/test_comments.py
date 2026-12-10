"""Tests for the pluggable comment-style system (``crcglot.comments``).

These are *structural* tests over the generated text: they assert that the
``plain`` style emits the documentation a reference-implementation consumer
needs (a file header with a copy-paste streaming example, the per-function
doc blocks, the special-consideration notes) and -- critically -- that the
emitted comments are *syntactically* well formed (balanced ``/* */`` for the
block-comment languages).  Whether the documented code actually *compiles*
is covered by the per-language execution suites; here we only guard the
comment layer those suites would not specifically diagnose.
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import pytest

from crcglot import ALGORITHMS, LANGUAGES, compute, generate_files
from crcglot._helpers import _func_name, crc_function_names
from crcglot.comments import (
    COMMENT_STYLES,
    comment_style_for,
    comment_styles_for_language,
    languages_for_style,
    style_info,
    styles_for_language,
)

# Languages whose ``plain`` comment is a ``/* ... */`` block (the only ones
# where a stray ``*/`` in a description or example would break compilation).
_BLOCK_COMMENT_LANGS = ("c",)


def _names(lang: str, name: str = "crc32") -> dict[str, str]:
    """The five emitted function names under ``lang``'s default convention.

    Lets the header/identifier assertions stay correct as each language's
    idiomatic naming default differs (snake / camel / pascal).  C# is the
    exception: it wraps each algorithm in its own class, so its methods are
    role-only (``Compute`` / ``Init`` / ...) -- the class, not the method,
    carries the algorithm name.
    """
    naming = LANGUAGES[lang].default_naming
    if lang == "csharp":
        from crcglot.lang.csharp import _cs_method_names

        return _cs_method_names(naming)
    return crc_function_names(_func_name(name), naming)


def _source(lang: str, name: str = "crc32", variant: str = "bitwise") -> str:
    """Generate ``name`` for ``lang`` and return one flat source string.

    C returns a ``(header, source)`` pair; everything else a single string.
    Joining the pair keeps the per-language assertions uniform.
    """
    out = LANGUAGES[lang].generator(name, variant=variant)
    assert out is not None, f"{lang}: generator returned None for {name!r}"
    return "\n".join(out) if isinstance(out, tuple) else out


# ── registry / validation ────────────────────────────────────────────────


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_plain_valid_for_every_language(lang: str) -> None:
    """``plain`` resolves for every target (it is the universal style)."""
    # Act
    style = comment_style_for(lang, "plain")

    # Assert
    actual = style.language
    assert actual == lang, f"{lang}: comment_style_for set language={actual!r}"


def test_unknown_style_raises() -> None:
    """An unregistered style name is rejected as 'unknown'."""
    # Act / Assert
    with pytest.raises(ValueError, match="unknown comment style"):
        comment_style_for("rust", "doesnotexist")


def test_style_not_valid_for_language_raises() -> None:
    """A real style applied to the wrong language explains where it applies."""
    # Act / Assert -- rustdoc is a Rust-only style, so Go must be rejected.
    with pytest.raises(ValueError, match="not valid for language 'go'"):
        comment_style_for("go", "rustdoc")


def test_every_registered_style_resolves_on_its_language() -> None:
    """All eight styles are implemented and resolve on a language they target."""
    # Arrange -- each style mapped to one language it is registered for.
    style_lang = {
        "plain": "c",
        "doxygen": "c",
        "google": "python",
        "numpy": "python",
        "rest": "python",
        "rustdoc": "rust",
        "godoc": "go",
        "javadoc": "java",
        "jsdoc": "typescript",
        "docfx": "csharp",
    }

    # Assert -- the map covers exactly the registry, and each pair resolves.
    actual_styles = set(style_lang)
    expected_styles = set(COMMENT_STYLES)
    assert actual_styles == expected_styles, "test map must cover every style"
    for style, lang in style_lang.items():
        resolved = comment_style_for(lang, style).language
        assert resolved == lang, f"{style} must resolve for {lang}"


def test_generator_propagates_invalid_style() -> None:
    """The (lang, style) check fires through the generator entry point too."""
    # Act / Assert -- the CLI/MCP rely on this ValueError to return rc 2
    # (docfx is C#-only, so requesting it for C must be rejected).
    with pytest.raises(ValueError, match="not valid for language 'c'"):
        LANGUAGES["c"].generator("crc32", comment_style="docfx")


# ── self-describing styles + the compatibility query API ─────────────────


def test_styles_are_self_describing() -> None:
    """Every style declares its own name + non-empty languages.

    This is the single source of truth the matrix is derived from, so the
    invariant must hold: a style's ``name`` matches its registry key and its
    ``languages`` are a subset of the known targets.
    """
    # Arrange
    known_langs = set(LANGUAGES)

    # Act / Assert -- resolve each style on one of its languages and inspect.
    for style in COMMENT_STYLES:
        langs = languages_for_style(style)
        assert langs, f"{style} must declare at least one language"
        assert langs <= known_langs, f"{style} targets unknown languages: {langs}"
        instance = comment_style_for(next(iter(langs)), style)
        assert instance.name == style, (
            f"style {style!r} resolved to a class whose name is {instance.name!r}"
        )


def test_styles_for_language_is_derived_not_hardcoded() -> None:
    """styles_for_language returns exactly the styles whose languages include it."""
    # Act
    py = styles_for_language("python")
    c = styles_for_language("c")
    go = styles_for_language("go")

    # Assert -- plain is universal; doc-tool styles land only where declared.
    assert py == ("plain", "google", "numpy", "rest"), f"python styles: {py}"
    assert "doxygen" in c and "docfx" not in c, f"c styles: {c}"
    assert "doxygen" not in go and "godoc" in go, f"go styles: {go}"
    for lang in LANGUAGES:
        assert "plain" in styles_for_language(lang), f"plain missing for {lang}"


def test_query_api_round_trips_with_resolution() -> None:
    """styles_for_language and comment_style_for agree on every (lang,style)."""
    # Act / Assert -- a style is listed for a language iff it resolves there.
    for lang in LANGUAGES:
        listed = set(styles_for_language(lang))
        for style in COMMENT_STYLES:
            if style in listed:
                assert comment_style_for(lang, style).language == lang, (
                    f"{style} listed for {lang} but failed to resolve"
                )
            else:
                with pytest.raises(ValueError, match="not valid for language"):
                    comment_style_for(lang, style)


def test_languages_for_style_unknown_raises() -> None:
    """An unknown style name is a KeyError from languages_for_style."""
    # Act / Assert
    with pytest.raises(KeyError, match="valid: "):
        languages_for_style("nope")


def test_style_info_carries_machine_and_human_names() -> None:
    """style_info exposes name (machine) + label/description (human) for UIs."""
    # Act
    info = style_info("google")

    # Assert -- distinct machine vs human names, plus a description + languages.
    assert info.name == "google", "machine-readable name"
    assert info.label == "Google", "human-readable label"
    assert info.description, "must carry a one-line description"
    assert "python" in info.languages, "must report where it applies"


def test_every_style_has_label_and_description() -> None:
    """No style may ship without a UI label + description (dropdown needs both)."""
    # Act / Assert
    for style in COMMENT_STYLES:
        info = style_info(style)
        assert info.label, f"{style} is missing a label"
        assert info.description, f"{style} is missing a description"


def test_comment_styles_for_language_is_ui_ready() -> None:
    """comment_styles_for_language returns dropdown-ready records in order."""
    # Act
    c = comment_styles_for_language("c")
    py = comment_styles_for_language("python")

    # Assert -- names match the lightweight query, and each record is complete.
    assert [s.name for s in c] == list(styles_for_language("c")), "c order/names"
    assert [s.name for s in py] == ["plain", "google", "numpy", "rest"], "py names"
    for s in c + py:
        assert s.name and s.label and s.description, f"incomplete record: {s}"


# Doxygen natively parses the /** @brief */ syntax for these brace languages.
_DOXYGEN_LANGS = ("c", "csharp", "java")


@pytest.mark.parametrize("lang", _DOXYGEN_LANGS)
def test_doxygen_emits_tagged_docs(lang: str) -> None:
    """The doxygen style renders @brief/@param/@return -- no generator change.

    Demonstrates the seam: the SAME generator, a different style argument,
    yields Doxygen markup.  The generator passes structured DocBlocks; the
    style decides the syntax.  One DoxygenStyle serves all three languages.
    """
    # Act
    out = LANGUAGES[lang].generator("crc32", variant="table", comment_style="doxygen")
    src = "\n".join(out) if isinstance(out, tuple) else out

    # Assert -- the doc-tool tags appear and the blocks stay balanced.  Java's
    # header documents its class, so only C and C# carry an @file block.
    expected_file_block = lang != "java"
    actual_file_block = "@file" in src
    assert actual_file_block == expected_file_block, (
        f"{lang}: doxygen @file block present={actual_file_block}"
    )
    assert "@brief" in src, f"{lang}: doxygen must tag summaries with @brief"
    assert "@param state" in src, f"{lang}: doxygen must emit @param for update"
    assert "@return" in src, f"{lang}: doxygen must emit @return"
    # Count every block-open ``/*`` (``/**`` is a superset spelling of it, and
    # C's ``#endif /* GUARD */`` is a plain block too) against every ``*/``.
    actual_open = src.count("/*")
    actual_close = src.count("*/")
    assert actual_open == actual_close, (
        f"{lang}: doxygen block comments must balance "
        f"({actual_open} '/*' vs {actual_close} '*/')"
    )


def test_plain_does_not_leak_doxygen_tags() -> None:
    """The default plain style must never emit doxygen markup."""
    # Act
    header, _ = LANGUAGES["c"].generator("crc32")  # type: ignore[misc]

    # Assert
    assert "@brief" not in header, "plain style must not emit doxygen tags"


def test_doxygen_rejected_for_non_brace_languages() -> None:
    """doxygen applies to C / C# / Java; other targets are rejected."""
    # Act / Assert -- Rust/Go have their own (reserved) doc styles.
    for lang in ("rust", "go", "lua", "typescript", "python", "verilog", "vhdl", "zig"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "doxygen")


# ── google-style Python docstrings ───────────────────────────────────────


def test_google_emits_napoleon_sections() -> None:
    """The google style renders Args:/Returns:/Note: sections -- no py change."""
    # Act
    src = LANGUAGES["python"].generator(
        "crc32", variant="table", comment_style="google"
    )

    # Assert -- the Napoleon section headers appear, and a param is listed
    # under Args (indented one level deeper than the header).
    assert "Args:" in src, "google must emit an Args: section"
    assert "Returns:" in src, "google must emit a Returns: section"
    assert "Note:" in src, "google must emit a Note: section"
    assert "        state: running int state" in src, (
        "google must list params indented under Args:"
    )


def test_google_python_is_valid_and_executes() -> None:
    """Google-style output stays syntactically valid, runnable Python."""
    # Arrange
    src = LANGUAGES["python"].generator(
        "crc32", variant="table", comment_style="google"
    )

    # Act -- parse + run the embedded self-test.
    ast.parse(src)
    ns: dict = {}
    exec(src, ns)  # generated code under test
    self_test = ns["crc32_self_test"]

    # Assert
    actual = self_test()
    assert actual is True, "google-style crc32 self_test must pass"


def test_google_is_python_only() -> None:
    """google is registered for Python; other targets are rejected."""
    # Act / Assert
    for lang in ("c", "rust", "go", "java", "csharp", "typescript"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "google")


def test_numpy_emits_underlined_sections() -> None:
    """numpydoc renders underlined Parameters/Returns sections, valid Python."""
    # Act
    src = LANGUAGES["python"].generator("crc32", variant="table", comment_style="numpy")

    # Assert -- section header underlined with matching-length dashes.
    assert "Parameters\n    ----------" in src, "numpy needs an underlined Parameters"
    assert "Returns\n    -------" in src, "numpy needs an underlined Returns"
    ast.parse(src)  # still valid Python


def test_rest_emits_param_field_lists() -> None:
    """reST renders :param:/:returns: field lists, valid Python."""
    # Act
    src = LANGUAGES["python"].generator("crc32", variant="table", comment_style="rest")

    # Assert
    assert ":param state: running int state" in src, "rest needs :param: fields"
    assert ":returns: the updated int state" in src, "rest needs a :returns: field"
    ast.parse(src)


def test_numpy_and_rest_are_python_only() -> None:
    """numpy and rest are registered for Python; other targets are rejected."""
    # Act / Assert
    for style in ("numpy", "rest"):
        for lang in ("c", "rust", "go", "java", "csharp", "typescript"):
            with pytest.raises(ValueError, match="not valid for language"):
                comment_style_for(lang, style)


# ── Python doc styles render cleanly in Sphinx ───────────────────────────

# Napoleon's google section headers: a line that is only one of these words
# and a colon may be followed by an indented body without a blank line.
_NAPOLEON_GOOGLE_SECTION = re.compile(
    r"^\s*(Args|Arguments|Attention|Caution|Danger|Error|Example|Examples|Hint"
    r"|Important|Keyword Args|Keyword Arguments|Methods|Note|Notes"
    r"|Other Parameters|Parameters|Return|Returns|Raise|Raises|References"
    r"|See Also|Tip|Todo|Warning|Warnings|Warns|Yield|Yields):\s*$"
)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _rest_layout_problems(doc: str, *, google: bool) -> list[str]:
    """Lines of ``doc`` that docutils would report, by the rules they broke.

    docutils is not a test dependency, so this applies the three layout
    rules the generated module headers broke: a line may indent past the
    line above it only after a blank line, under a one-line paragraph
    (docutils reads that as a definition list item), or in google style
    under a napoleon section header; it may unindent only after a blank
    line; and a paragraph ending in ``::`` needs a blank line, then an
    indented block.  The lines of a literal block are verbatim, so only its
    edges are checked.
    """
    lines = doc.splitlines()
    literal = _literal_lines(lines)
    problems = []
    for i in range(1, len(lines)):
        prev, cur = lines[i - 1], lines[i]
        if not prev.strip() or not cur.strip() or i in literal:
            continue
        if _indent(cur) > _indent(prev):
            one_line_term = i == 1 or not lines[i - 2].strip()
            napoleon_header = google and _NAPOLEON_GOOGLE_SECTION.match(prev)
            if not (one_line_term or napoleon_header):
                problems.append(f"line {i + 1}: unexpected indentation: {cur!r}")
        elif _indent(cur) < _indent(prev):
            problems.append(f"line {i + 1}: unindent without a blank line: {cur!r}")
    for i, line in enumerate(lines):
        if line.rstrip().endswith("::"):
            follow = lines[i + 1 : i + 3]
            if not (
                len(follow) == 2
                and not follow[0].strip()
                and follow[1].strip()
                and _indent(follow[1]) > _indent(line)
            ):
                problems.append(f"line {i + 1}: '::' without a literal block: {line!r}")
    return problems


def _literal_lines(lines: list[str]) -> set[int]:
    """Indexes of the non-blank lines inside ``::`` literal blocks.

    A block starts after a line ending in ``::`` and runs until the first
    non-blank line indented no deeper than that lead.
    """
    inside = set()
    for lead, line in enumerate(lines):
        if not line.rstrip().endswith("::"):
            continue
        for i in range(lead + 1, len(lines)):
            if not lines[i].strip():
                continue
            if _indent(lines[i]) <= _indent(line):
                break
            inside.add(i)
    return inside


def _in_literal_block(lines: list[str], i: int) -> bool:
    return i in _literal_lines(lines)


def _module_docstring(style: str, **request) -> str:
    files = LANGUAGES["python"].generate_files(comment_style=style, **request)
    doc = ast.get_docstring(ast.parse(files[0].content), clean=True)
    assert doc, f"python/{style}: generated module has no docstring"
    return doc


def _custom_request() -> dict:
    from crcglot.catalogue import custom_algorithm

    return {"custom": custom_algorithm(width=16, poly=0x1021, init=0xFFFF)}


_PY_REST_STYLES = ("rest", "numpy", "google")
_PY_HEADER_REQUESTS = {
    "crc32": lambda: {"algorithm": "crc32"},
    "crc12-umts": lambda: {"algorithm": "crc12-umts"},
    "custom": _custom_request,
    "bundle": lambda: {"algorithm": ["crc32", "crc8"]},
}


class TestPythonModuleDocstringIsValidRest:
    """The rest, numpy and google styles exist for Sphinx users, so the
    module docstring each one writes must build cleanly under ``-W``.

    Regression for Fable 2026-12-10, generated Finding 8: all three wrote
    the streaming example, the "Verify:" continuation and the reproduce
    command as indented lines with no ``::`` and no blank line, which
    docutils reports as "Unexpected indentation" (four errors per file for
    rest and numpy, one for google).  The layout rules checked here were
    matched against Sphinx 9 with autodoc and napoleon on the old and new
    output.
    """

    @pytest.mark.parametrize("request_id", list(_PY_HEADER_REQUESTS))
    @pytest.mark.parametrize("style", _PY_REST_STYLES)
    def test_module_docstring_has_no_layout_errors(self, style, request_id):
        # Arrange
        request = _PY_HEADER_REQUESTS[request_id]()

        # Act
        doc = _module_docstring(style, **request)
        actual = _rest_layout_problems(doc, google=style == "google")

        # Assert
        assert actual == [], f"python/{style}/{request_id}: {actual}\n{doc}"

    @pytest.mark.parametrize(
        "request_id", [r for r in _PY_HEADER_REQUESTS if r != "bundle"]
    )
    @pytest.mark.parametrize("style", _PY_REST_STYLES)
    def test_streaming_example_is_a_literal_block(self, style, request_id):
        """A block quote or definition list would also build without
        warnings, but it renders the code as prose, its line breaks folded.
        (A bundle's header points to each member's example instead.)"""
        # Arrange
        request = _PY_HEADER_REQUESTS[request_id]()
        lines = _module_docstring(style, **request).splitlines()

        # Act
        loop = next(i for i, ln in enumerate(lines) if "for chunk in chunks" in ln)
        actual = _in_literal_block(lines, loop)

        # Assert
        assert actual is True, (
            f"python/{style}/{request_id}: the loop is not in a '::' block"
        )

    @pytest.mark.parametrize("request_id", list(_PY_HEADER_REQUESTS))
    @pytest.mark.parametrize("style", _PY_REST_STYLES)
    def test_reproduce_command_is_a_literal_block(self, style, request_id):
        """The old bundle header built cleanly yet rendered the command as
        a definition list, so this is checked apart from the layout rules."""
        # Arrange
        request = _PY_HEADER_REQUESTS[request_id]()
        lines = _module_docstring(style, **request).splitlines()

        # Act
        command = next(
            i for i, ln in enumerate(lines) if ln.lstrip().startswith("crcglot ")
        )
        actual = _in_literal_block(lines, command)

        # Assert
        assert actual is True, (
            f"python/{style}/{request_id}: the command is not in a '::' block"
        )


class TestNumpyReturnsNamesTheType:
    """numpydoc reads the first line under ``Returns`` as the type and the
    indented lines below it as the description.

    Regression for Fable 2026-12-10, generated Finding 8: the description
    sat alone, indented, so napoleon rendered "Return type: the updated
    int state (not yet finalized)."
    """

    _EXPECTED_TYPES = {
        "crc32_init": "int",
        "crc32_update": "int",
        "crc32_finalize": "int",
        "crc32": "int",
        "crc32_self_test": "bool",
    }

    @pytest.mark.parametrize("variant", sorted(LANGUAGES["python"].variants))
    def test_returns_is_a_type_line_then_an_indented_description(self, variant):
        # Arrange
        src = LANGUAGES["python"].generator(
            "crc32", variant=variant, comment_style="numpy"
        )
        functions = {
            node.name: ast.get_docstring(node, clean=True) or ""
            for node in ast.walk(ast.parse(src))
            if isinstance(node, ast.FunctionDef)
        }

        # Act
        actual_types = {}
        actual_descriptions = {}
        for name in self._EXPECTED_TYPES:
            lines = functions[name].splitlines()
            at = lines.index("Returns")
            actual_types[name] = lines[at + 2]
            actual_descriptions[name] = lines[at + 3]

        # Assert -- the type line is bare; the description is indented under it.
        assert actual_types == self._EXPECTED_TYPES, (
            f"numpy/{variant}: Returns type lines {actual_types}"
        )
        for name, line in actual_descriptions.items():
            assert line.startswith("    ") and line.strip(), (
                f"numpy/{variant}: {name} Returns description not indented: {line!r}"
            )


# ── rustdoc (Rust) and godoc (Go) ────────────────────────────────────────


def test_rustdoc_emits_markdown_sections() -> None:
    """rustdoc renders /// item docs with # Arguments / # Returns Markdown."""
    # Act
    src = LANGUAGES["rust"].generator("crc32", variant="table", comment_style="rustdoc")

    # Assert -- Markdown section headers + backtick-quoted param bullets, all
    # inside outer (``///``) doc comments.
    assert "/// # Arguments" in src, "rustdoc must emit a # Arguments section"
    assert "/// # Returns" in src, "rustdoc must emit a # Returns section"
    assert "/// * `state` - running u32 state" in src, (
        "rustdoc must list params as backtick-quoted bullets"
    )


def test_rustdoc_is_rust_only() -> None:
    """rustdoc is registered for Rust; other targets are rejected."""
    # Act / Assert
    for lang in ("c", "go", "python", "java", "csharp"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "rustdoc")


def test_godoc_doc_opens_with_identifier_and_a_verb() -> None:
    """godoc docs read "Name does X" (Go's golint convention), in grammar.

    Regression: the style used to lowercase the imperative summary behind the
    name, giving "Crc32Init return the initial ..." and "Crc32 one-shot
    convenience: ...".
    """
    # Act
    src = LANGUAGES["go"].generator("crc32", variant="table", comment_style="godoc")

    # Assert -- each doc opens with the (Pascal, by Go default) name + a verb.
    go = _names("go")
    expected = {
        "init": f"// {go['init']} returns the initial CRC state",
        "update": f"// {go['update']} folds input into the running CRC state and "
        "returns the new state.",
        "finalize": f"// {go['finalize']} applies the final XOR to produce the CRC.",
        "oneshot": f"// {go['oneshot']} is the one-shot convenience:",
        "self_test": f"// {go['self_test']} checks the implementation against "
        "independent reference CRCs.",
    }
    for role, line in expected.items():
        assert line in src, f"godoc {role} doc must open {line!r}"


def test_godoc_is_go_only() -> None:
    """godoc is registered for Go; other targets are rejected."""
    # Act / Assert
    for lang in ("c", "rust", "python", "java", "csharp", "typescript"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "godoc")


# ── javadoc (Java) and jsdoc / TSDoc (TypeScript) ────────────────────────


def test_javadoc_emits_param_return_no_brief() -> None:
    """JavaDoc uses @param/@return and -- unlike doxygen -- no @brief/@file."""
    # Act
    src = LANGUAGES["java"].generator("crc32", variant="table", comment_style="javadoc")

    # Assert
    assert "@param state running int state" in src, "javadoc needs @param"
    assert "@return the updated int state" in src, "javadoc needs @return"
    assert "@brief" not in src, "javadoc must not use doxygen's @brief"
    assert "@file" not in src, "javadoc must not use doxygen's @file"
    assert src.count("/*") == src.count("*/"), "javadoc blocks must balance"


def test_jsdoc_uses_tsdoc_hyphen_and_returns() -> None:
    """TSDoc JSDoc uses '@param name - desc' and '@returns', no {type}."""
    # Act
    src = LANGUAGES["typescript"].generator(
        "crc32", variant="table", comment_style="jsdoc"
    )

    # Assert
    assert "@param state - running number state" in src, (
        "jsdoc must use the TSDoc ' - ' parameter separator"
    )
    assert "@returns the updated number state" in src, "jsdoc needs @returns"
    assert "{number}" not in src, "TSDoc omits {type} (the signature has it)"
    assert src.count("/*") == src.count("*/"), "jsdoc blocks must balance"


def test_javadoc_jsdoc_language_restrictions() -> None:
    """javadoc is Java-only; jsdoc is TypeScript-only."""
    # Act / Assert
    for lang in ("c", "csharp", "rust", "go", "python", "typescript"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "javadoc")
    for lang in ("c", "csharp", "rust", "go", "python", "java"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "jsdoc")


# ── docfx (C# XML documentation comments) ────────────────────────────────


def test_docfx_emits_xml_doc_tags() -> None:
    """docfx renders /// <summary> <param name=...> <returns> XML for C#."""
    # Act
    src = LANGUAGES["csharp"].generator("crc32", variant="table", comment_style="docfx")

    # Assert -- line-prefixed (///) XML tags, params keyed by name.
    assert "/// <summary>" in src, "docfx must open a <summary>"
    assert '/// <param name="state">running uint state' in src, (
        "docfx must emit <param name=...> elements"
    )
    assert "/// <returns>the updated uint state" in src, "docfx needs <returns>"
    assert "/** " not in src, "docfx uses /// XML, not a /** */ block"


def test_docfx_escapes_xml_metacharacters() -> None:
    """A '<' or '&' in doc text is escaped so the XML stays well-formed.

    No catalogue prose contains those today, but the renderer must not be the
    weak link if one ever does -- a bare '<' would break the XML doc parse.
    """
    # Arrange -- exercise the escaper directly on adversarial text.
    from crcglot.comments.docfx import _xml_escape  # local to test

    # Act
    actual = _xml_escape("a < b && c")
    expected = "a &lt; b &amp;&amp; c"

    # Assert
    assert actual == expected, f"_xml_escape gave {actual!r}"


def test_docfx_is_csharp_only() -> None:
    """docfx is registered for C#; other targets are rejected."""
    # Act / Assert
    for lang in ("c", "java", "rust", "go", "python", "typescript"):
        with pytest.raises(ValueError, match="not valid for language"):
            comment_style_for(lang, "docfx")


def test_comment_style_default_is_plain() -> None:
    """Omitting comment_style yields the same bytes as an explicit plain."""
    # Act -- hold variant constant (bitwise, matching _source) so this isolates
    # comment_style; the default variant is "auto"/fastest, a separate axis.
    implicit = _source("rust")
    explicit = "\n".join(  # rust returns a str, but stay uniform
        s if isinstance(s, str) else "\n".join(s)
        for s in [
            LANGUAGES["rust"].generator(
                "crc32", variant="bitwise", comment_style="plain"
            )
        ]
    )

    # Assert
    assert implicit == explicit, "default comment_style must equal 'plain'"


# ── per-language plain structure ─────────────────────────────────────────


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_header_carries_provenance_and_check(lang: str) -> None:
    """Every file header names its reveng source and the check value."""
    # Act
    src = _source(lang)

    # Assert -- provenance line and the check: line both present.
    assert "parameters from the reveng CRC catalogue" in src, (
        f"{lang}: header missing reveng provenance"
    )
    assert "check:" in src, f"{lang}: header missing check: line"


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_header_shows_streaming_triple(lang: str) -> None:
    """The copy-paste example names all three streaming functions.

    This is the whole point of the feature: a consumer must learn the
    ``init -> update -> finalize`` contract from the comments, not the tests.
    """
    # Act
    src = _source(lang)

    # Assert -- names use the language's idiomatic naming default.
    names = _names(lang)
    for role in ("init", "update", "finalize"):
        assert names[role] in src, f"{lang}: streaming example missing {names[role]}"


# ── streaming example: update inside a loop ──────────────────────────────

_EXAMPLE_CELLS = [
    (lang, style) for lang in sorted(LANGUAGES) for style in styles_for_language(lang)
]


def _files_text(lang: str, style: str) -> str:
    """crc32 for ``lang`` in ``style`` through the front door, as one string."""
    files = generate_files(lang, "crc32", comment_style=style)
    return "\n".join(f.content for f in files)


def _code_indent(line: str) -> int:
    """How far a comment line's code is indented, after its comment marker.

    Python docstring lines carry no marker, so their raw indentation counts.
    A tab counts as four spaces: gofmt indents a Go doc comment's code block
    with one (``//\tcode``).
    """
    body = line.lstrip()
    for marker in ("///", "//!", "//", "--", "*"):
        if body.startswith(marker):
            rest = body[len(marker) :].expandtabs(4)
            return len(rest) - len(rest.lstrip(" "))
    return len(line) - len(body)


def _example_indents(src: str, anchor: str, lang: str) -> tuple[int, int]:
    """Code indentation of the init line and the update call after ``anchor``."""
    names = _names(lang)
    lines = src[src.index(anchor) :].splitlines()
    init_line = next(ln for ln in lines if names["init"] in ln)
    update_line = next(ln for ln in lines if f"{names['update']}(" in ln)
    return _code_indent(init_line), _code_indent(update_line)


class TestStreamingExampleLoops:
    """The streaming example shows ``update`` called once per chunk in a loop.

    The example used to be three straight lines with a single ``update``
    call, which reads as "pass the whole message once": exactly the use that
    makes the streaming API pointless.  The same lines render in the file
    header and in ``update``'s own doc block, in every comment style.  The
    claim checked here is structural: the ``update`` call sits in a loop body,
    so it is indented deeper than the ``init`` call before the loop.
    """

    @pytest.mark.parametrize(
        ("lang", "style"),
        _EXAMPLE_CELLS,
        ids=[f"{lg}-{st}" for lg, st in _EXAMPLE_CELLS],
    )
    def test_header_example_calls_update_inside_a_loop(self, lang, style):
        # Act
        src = _files_text(lang, style)
        init_indent, update_indent = _example_indents(src, "Streaming", lang)

        # Assert
        assert update_indent > init_indent, (
            f"{lang}/{style}: header update call (indent {update_indent}) is not "
            f"inside a loop below init (indent {init_indent})"
        )

    @pytest.mark.parametrize(
        ("lang", "style"),
        _EXAMPLE_CELLS,
        ids=[f"{lg}-{st}" for lg, st in _EXAMPLE_CELLS],
    )
    def test_update_doc_example_calls_update_inside_a_loop(self, lang, style):
        # Act
        src = _files_text(lang, style)
        init_indent, update_indent = _example_indents(
            src, "input into the running CRC state", lang
        )

        # Assert
        assert update_indent > init_indent, (
            f"{lang}/{style}: update doc's update call (indent {update_indent}) is "
            f"not inside a loop below init (indent {init_indent})"
        )

    @pytest.mark.parametrize("style", styles_for_language("rust"))
    def test_rust_doc_example_is_fenced_ignore(self, style):
        """rustdoc compiles every untagged code block in a ``///`` doc as a
        doctest, and the example's ``chunks`` belongs to the caller, so an
        unfenced example would fail ``cargo test`` in the user's crate."""
        # Act
        src = _files_text("rust", style)

        # Assert
        assert "/// ```ignore" in src, f"rust/{style}: update example is not ```ignore"

    def test_vhdl_example_calls_init_without_parentheses(self):
        """A parameterless VHDL function is called bare: ghdl rejects
        ``crc32_init()`` with "empty association list is not allowed", which
        is what the example used to show."""
        # Arrange
        init = _names("vhdl")["init"]

        # Act
        src = _files_text("vhdl", "plain")

        # Assert
        assert f"{init}()" not in src, "VHDL example calls init with empty parentheses"
        assert f"s := {init};" in src, "VHDL example must call init bare"


class TestStreamingContractMatchesTheTarget:
    """The calling contract around the example says what each target's
    ``update`` actually takes (Fable 2026-12-10 generated-comments review,
    Findings 6, 10 and 11).

    Verilog's ``update`` takes one byte, so "once per chunk" and "a single
    update" were wrong there.  VHDL packs bytes into one vector, so the
    reader needs to know which end is first.  C# and Java ``update`` take a
    whole array, so a partly filled read buffer must be cut to its count.
    rustdoc renders prose after ``# Returns`` as part of that section.
    """

    @pytest.mark.parametrize("algorithm", ["crc32", "crc8", "crc12-umts", "crc64-xz"])
    def test_verilog_comments_describe_bytes_not_chunks(self, algorithm):
        # Act
        src = "\n".join(f.content for f in generate_files("verilog", algorithm))

        # Assert
        assert "chunk" not in src, f"verilog/{algorithm}: a comment mentions chunks"
        assert "update once per message byte in order" in src, (
            f"verilog/{algorithm}: update's contract does not say one byte per call"
        )
        assert "init, one update per byte, finalize." in src, (
            f"verilog/{algorithm}: the one-shot is not described as a byte loop"
        )
        assert "packed message" not in src, (
            f"verilog/{algorithm}: 'packed' names the opposite SystemVerilog type"
        )

    def test_vhdl_comments_name_the_first_byte(self):
        # Act
        src = _files_text("vhdl", "plain")

        # Assert -- the header caveat, update's data and the one-shot's data
        actual = src.count("leftmost 8 bits")
        assert actual >= 3, (
            f"VHDL names the first byte's position {actual} times; expected the "
            "header caveat and both data parameters"
        )

    @pytest.mark.parametrize(
        ("lang", "trim"), [("csharp", "buf[..n]"), ("java", "Arrays.copyOf(buf, n)")]
    )
    def test_array_update_example_cuts_the_read_buffer(self, lang, trim):
        # Act
        src = _files_text(lang, "plain")

        # Assert
        assert "only the bytes read" in src and trim in src, (
            f"{lang}: the example does not say to cut a read buffer to its count"
        )
        assert "e.g. from a Stream" not in src and "from an InputStream" not in src, (
            f"{lang}: the bare stream hint invites folding in stale bytes"
        )

    def test_rustdoc_puts_the_contract_before_the_sections(self):
        # Act
        src = _files_text("rust", "rustdoc")
        start = src.index("/// Fold input into the running CRC state")
        block = src[start : src.index("/// # Examples", start)]

        # Assert
        contract = block.index("For each message, call init once")
        arguments = block.index("/// # Arguments")
        assert contract < arguments, (
            "rustdoc: the calling contract renders inside a section, not before it"
        )


@pytest.mark.parametrize(
    ("lang", "style"), _EXAMPLE_CELLS, ids=[f"{lg}-{st}" for lg, st in _EXAMPLE_CELLS]
)
def test_file_overview_opens_the_file(lang: str, style: str) -> None:
    """The overview is the first thing in every emitted file.

    Regression: Rust, Lua, TypeScript and Zig emitted it after the lookup
    tables, about 270 lines down for slice-by-8 (crc32's default variant).
    """
    # Act
    files = generate_files(lang, "crc32", comment_style=style)

    # Assert -- the header's first line, "crc32 -- <desc>", opens each file
    # (doxygen puts ``@file`` on the line before it; a Go package doc opens
    # "Package crc implements crc32 (<desc>).").
    for f in files:
        actual = f.content.splitlines()[:2]
        assert any("crc32 -- " in ln or "implements crc32 (" in ln for ln in actual), (
            f"{lang}/{style}/{f.filename}: file opens with {actual}, not the overview"
        )


# ── streaming example: executes ──────────────────────────────────────────


def _has_dotnet_sdk() -> bool:
    """A ``dotnet`` with an SDK: a runtime-only install cannot ``dotnet run``."""
    if shutil.which("dotnet") is None:
        return False
    try:
        sdks = subprocess.run(
            ["dotnet", "--list-sdks"], capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return sdks.returncode == 0 and bool(sdks.stdout.strip())


def _tool(name: str) -> str | None:
    """A tool's path; npm installs tsx on Windows as ``tsx.cmd``."""
    return shutil.which(name) or shutil.which(f"{name}.cmd")


def _exec_param(lang: str, *tools: str) -> object:
    """A slow, toolchain-gated case, evaluated at import like ``HAS_<tool>``."""
    if lang == "csharp":
        missing = [] if _has_dotnet_sdk() else ["dotnet SDK"]
    else:
        missing = [t for t in tools if _tool(t) is None]
    return pytest.param(
        lang,
        id=lang,
        marks=[
            pytest.mark.slow,
            pytest.mark.skipif(bool(missing), reason=f"{missing} not on PATH"),
        ],
    )


_EXAMPLE_RUNS = [
    _exec_param("c", "gcc"),
    _exec_param("csharp"),
    _exec_param("go", "go"),
    _exec_param("java", "javac", "java"),
    _exec_param("lua", "lua"),
    pytest.param("python", id="python"),  # in-process: no toolchain, not slow
    _exec_param("rust", "rustc"),
    _exec_param("typescript", "tsx"),
    _exec_param("verilog", "iverilog", "vvp"),
    _exec_param("vhdl", "ghdl"),
    _exec_param("zig", "zig"),
]

#: crc32's reveng check value: every driver but C's streams "123456789".
_CHECK = ALGORITHMS["crc32"].check
#: C's driver reads this from a file, so its 256-byte fread loop runs 4 times.
_PATTERN = bytes((i * 167 + 13) & 0xFF for i in range(1000))


def _update_doc_example(src: str, lang: str) -> str:
    """The code under ``Example:`` in update's plain doc, as a reader copies it."""
    lines = src.splitlines()
    start = next(
        i for i, ln in enumerate(lines) if "input into the running CRC state" in ln
    )
    ex = next(
        i for i in range(start, len(lines)) if lines[i].rstrip().endswith("Example:")
    )
    code: list[str] = []
    for ln in lines[ex + 1 :]:
        if ln.strip() in ('"""', "*/"):
            break
        if lang == "python":  # a docstring: no per-line marker
            code.append(ln)
            continue
        m = re.match(r"\s*(///|//|--|\*)(?:[ \t]|$)(.*)$", ln)
        if m is None:
            break
        code.append(m.group(2))
    code = [ln for ln in code if not ln.strip().startswith("```")]
    return textwrap.dedent("\n".join(code)).strip("\n")


def _first_group(pattern: str, src: str) -> str:
    """Group 1 of ``pattern``'s first match in ``src`` (multiline)."""
    m = re.search(pattern, src, re.MULTILINE)
    assert m is not None, f"generated source has no match for {pattern!r}"
    return m.group(1)


def _fill(template: str, ex: str, indent: int, **subs: str) -> str:
    """``template`` with the example at ``@EX@`` and each ``@KEY@`` replaced."""
    out = template.replace("@EX@", textwrap.indent(ex, " " * indent))
    for key, value in subs.items():
        out = out.replace(f"@{key}@", value)
    return textwrap.dedent(out).lstrip("\n")


_C_MAIN = r"""
    #include <stdio.h>
    #include <stdint.h>
    #include "crc32.h"

    int main(void) {
        FILE *fp = fopen("msg.bin", "rb");
        if (!fp) return 2;
@EX@
        fclose(fp);
        if (crc != @EXPECTED@u) {
            printf("EXAMPLE FAIL %08X\n", (unsigned)crc);
            return 1;
        }
        printf("EXAMPLE PASS\n");
        return 0;
    }
"""

_CS_PROJ = (
    '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
    "<TargetFramework>net8.0</TargetFramework><Nullable>disable</Nullable>"
    "</PropertyGroup></Project>"
)

_CS_MAIN = r"""
    using System;
    using System.Collections.Generic;

    public static class Program {
        public static int Main() {
            var chunks = new List<byte[]> {
                new byte[] { 0x31, 0x32, 0x33, 0x34 },
                new byte[0],
                new byte[] { 0x35, 0x36, 0x37, 0x38, 0x39 },
            };
@EX@
            if (crc != 0x@CHECK@u) {
                Console.WriteLine("EXAMPLE FAIL " + crc.ToString("X8"));
                return 1;
            }
            Console.WriteLine("EXAMPLE PASS");
            return 0;
        }
    }
"""

_GO_TEST = r"""
    package @PKG@

    import "testing"

    func TestUpdateDocExample(t *testing.T) {
        chunks := [][]byte{[]byte("1234"), {}, []byte("56789")}
@EX@
        if crc != 0x@CHECK@ {
            t.Fatalf("EXAMPLE FAIL %08X", crc)
        }
        t.Log("EXAMPLE PASS")
    }
"""

_JAVA_MAIN = r"""
    import java.util.List;

    public class Main {
        public static void main(String[] args) {
            List<byte[]> chunks = List.of(
                new byte[] {0x31, 0x32, 0x33, 0x34},
                new byte[0],
                new byte[] {0x35, 0x36, 0x37, 0x38, 0x39});
@EX@
            if (crc != 0x@CHECK@) {
                System.out.println("EXAMPLE FAIL " + Integer.toHexString(crc));
                System.exit(1);
            }
            System.out.println("EXAMPLE PASS");
        }
    }
"""

_LUA_MAIN = r"""
    local crc = dofile("@FILE@")
    local chunks = {"1234", "", "56789"}
@EX@
    if value ~= 0x@CHECK@ then
        print(string.format("EXAMPLE FAIL %08X", value))
        os.exit(1)
    end
    print("EXAMPLE PASS")
"""

_RUST_MAIN = r"""
    fn main() {
        let chunks: Vec<&[u8]> = vec![&b"1234"[..], &b""[..], &b"56789"[..]];
@EX@
        if crc != 0x@CHECK@ {
            println!("EXAMPLE FAIL {:08X}", crc);
            std::process::exit(1);
        }
        println!("EXAMPLE PASS");
    }
"""

_TS_MAIN = r"""
    import { @IMPORTS@ } from "./@MODULE@";

    const enc = new TextEncoder();
    const chunks: Uint8Array[] = [enc.encode("1234"), new Uint8Array(0), enc.encode("56789")];
@EX@
    if (crc !== 0x@CHECK@) {
        console.log("EXAMPLE FAIL " + crc.toString(16));
        process.exit(1);
    }
    console.log("EXAMPLE PASS");
"""

_ZIG_MAIN = r"""
    const std = @import("std");

    pub fn main() !void {
        const chunks = [_][]const u8{ "1234", "", "56789" };
@EX@
        if (crc != 0x@CHECK@) return error.ExampleFailed;
        std.debug.print("EXAMPLE PASS\n", .{});
    }
"""

_SV_TB = r"""
    module tb;
        import @PKG@::*;
        byte unsigned msg[];
        logic [31:0] state, crc;
        initial begin
            msg = new[9];
            foreach (msg[i]) msg[i] = 8'h31 + i;  // "123456789"
@EX@
            if (crc == 32'h@CHECK@) $display("EXAMPLE PASS");
            else $display("EXAMPLE FAIL %h", crc);
            $finish;
        end
    endmodule
"""

_VHDL_TB = r"""
    library ieee;
    use ieee.std_logic_1164.all;
    use work.@PKG@.all;

    entity tb is
    end entity;

    architecture sim of tb is
        -- A VHDL array has one element subtype, so the chunks share a length.
        type chunk_array is array (natural range <>) of std_logic_vector(23 downto 0);
        constant chunks : chunk_array := (x"313233", x"343536", x"373839");
    begin
        process
            variable s, crc : std_logic_vector(31 downto 0);
        begin
@EX@
            assert crc = x"@CHECK@" report "EXAMPLE FAIL" severity failure;
            report "EXAMPLE PASS";
            wait;
        end process;
    end architecture;
"""


def _build_example_driver(lang: str, d: Path, src: str, ex: str) -> list[list[str]]:
    """Write ``lang``'s driver around ``ex`` into ``d``; return the commands to run."""
    check = f"{_CHECK:08X}"
    if lang == "c":
        (d / "msg.bin").write_bytes(_PATTERN)
        expected = f"0x{compute(_PATTERN, 'crc32'):08X}"
        (d / "main.c").write_text(_fill(_C_MAIN, ex, 8, EXPECTED=expected))
        exe = str(d / "main.exe")
        return [["gcc", "-std=c99", "-o", exe, "main.c", "crc32.c"], [exe]]
    if lang == "csharp":
        (d / "Probe.csproj").write_text(_CS_PROJ)
        (d / "Program.cs").write_text(_fill(_CS_MAIN, ex, 12, CHECK=check))
        return [["dotnet", "run", "--project", "Probe.csproj"]]
    if lang == "go":
        pkg = _first_group(r"^package (\w+)", src)
        (d / "go.mod").write_text("module crcdoc\n\ngo 1.21\n")
        (d / "example_test.go").write_text(_fill(_GO_TEST, ex, 8, PKG=pkg, CHECK=check))
        return [["go", "test", "-v", "-run", "TestUpdateDocExample", "."]]
    if lang == "java":
        (d / "Main.java").write_text(_fill(_JAVA_MAIN, ex, 12, CHECK=check))
        sources = sorted(p.name for p in d.glob("*.java"))
        return [["javac", "-d", ".", *sources], ["java", "-cp", ".", "Main"]]
    if lang == "lua":
        lua_file = next(d.glob("*.lua")).name
        (d / "main.lua").write_text(_fill(_LUA_MAIN, ex, 4, FILE=lua_file, CHECK=check))
        return [["lua", "main.lua"]]
    if lang == "rust":
        (d / "main.rs").write_text(src + "\n" + _fill(_RUST_MAIN, ex, 8, CHECK=check))
        exe = str(d / "main.exe")
        return [["rustc", "-A", "dead_code", "-o", exe, "main.rs"], [exe]]
    if lang == "typescript":
        module = next(d.glob("*.ts")).stem
        imports = ", ".join(re.findall(r"export function (\w+)", src))
        (d / "main.ts").write_text(
            _fill(_TS_MAIN, ex, 4, IMPORTS=imports, MODULE=module, CHECK=check)
        )
        return [["tsx", "main.ts"]]
    if lang == "zig":
        (d / "main.zig").write_text(src + "\n" + _fill(_ZIG_MAIN, ex, 8, CHECK=check))
        return [["zig", "run", "main.zig"]]
    if lang == "verilog":
        pkg = _first_group(r"^package (\w+);", src)
        (d / "tb.sv").write_text(_fill(_SV_TB, ex, 12, PKG=pkg, CHECK=check))
        sv = next(p.name for p in d.glob("*.sv") if p.name != "tb.sv")
        return [["iverilog", "-g2012", "-o", "tb.vvp", sv, "tb.sv"], ["vvp", "tb.vvp"]]
    if lang == "vhdl":
        pkg = _first_group(r"^package (\w+) is", src)
        (d / "tb.vhd").write_text(_fill(_VHDL_TB, ex, 12, PKG=pkg, CHECK=check))
        vhd = next(p.name for p in d.glob("*.vhd") if p.name != "tb.vhd")
        return [
            ["ghdl", "-a", "--std=08", vhd, "tb.vhd"],
            ["ghdl", "-e", "--std=08", "tb"],
            ["ghdl", "-r", "--std=08", "tb"],
        ]
    raise AssertionError(f"no example driver for {lang!r}")


def _run_tool(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    exe = _tool(cmd[0]) or cmd[0]
    return subprocess.run(
        [exe, *cmd[1:]], cwd=cwd, capture_output=True, text=True, timeout=600
    )


class TestStreamingExampleExecutes:
    """update's doc example compiles, runs, and reproduces the one-shot CRC.

    TestStreamingExampleLoops checks the example's shape; this runs it.  Each
    case pulls the example out of the generated plain-style comment, as a
    reader copies it, and wraps it in a driver that supplies only the names
    the example leaves to the caller: ``chunks``, C's ``fp``, Verilog's
    ``msg``.  The driver builds it with the target's own toolchain and
    compares the CRC with crc32's check value.  ``chunks`` puts an empty chunk
    between two non-empty ones; C instead reads a 1000-byte file through its
    256-byte buffer, so its loop runs four times.  Both earlier example bugs
    fail here: Rust's ``let s =`` shadowing carried no state through a loop,
    and VHDL's ``init()`` does not analyze.
    """

    @pytest.mark.parametrize("lang", _EXAMPLE_RUNS)
    def test_update_doc_example_reproduces_the_crc(self, lang, tmp_path):
        # Arrange
        files = generate_files(lang, "crc32")
        for f in files:
            (tmp_path / f.filename).write_text(f.content, encoding="utf-8")
        src = "\n".join(f.content for f in files)
        ex = _update_doc_example(src, lang)

        # Act / Assert -- Python runs in-process; every other target builds.
        if lang == "python":
            ns: dict = {}
            exec(src, ns)  # generated code under test
            ns["chunks"] = [b"1234", b"", b"56789"]
            exec(ex, ns)  # the doc example under test
            actual = ns["crc"]
            assert actual == _CHECK, (
                f"python example gave {actual:08X}, expected {_CHECK:08X}"
            )
            return
        output = ""
        for cmd in _build_example_driver(lang, tmp_path, src, ex):
            proc = _run_tool(cmd, tmp_path)
            output = (proc.stdout + proc.stderr).strip()
            assert proc.returncode == 0, (
                f"{lang}: `{' '.join(cmd)}` exited {proc.returncode} on the example"
                f"\n{ex}\n--- output ---\n{output[-3000:]}"
            )
        assert "EXAMPLE PASS" in output, (
            f"{lang}: the example's CRC did not match\n{ex}\n--- output ---\n{output}"
        )

    @pytest.mark.slow
    @pytest.mark.skipif(_tool("rustdoc") is None, reason="rustdoc not on PATH")
    @pytest.mark.parametrize("style", styles_for_language("rust"))
    def test_rustdoc_test_ignores_the_rust_example(self, style, tmp_path):
        """``cargo test`` runs ``rustdoc --test`` over a library's docs, which
        would compile an unfenced example and fail on the caller's ``chunks``.
        The rustdoc style also shows the example in the module's ``//!``
        header, so it has two ignored doctests (the command is ``text``)."""
        # Arrange
        src = generate_files("rust", "crc32", comment_style=style)[0].content
        (tmp_path / "lib.rs").write_text(src, encoding="utf-8")

        # Act
        proc = _run_tool(
            [
                "rustdoc",
                "--test",
                "--crate-type",
                "lib",
                "--crate-name",
                "crc",
                "lib.rs",
            ],
            tmp_path,
        )

        # Assert
        output = (proc.stdout + proc.stderr).strip()
        expected_ignored = 2 if style == "rustdoc" else 1
        assert proc.returncode == 0, f"rust/{style}: rustdoc --test failed\n{output}"
        assert f"0 passed; 0 failed; {expected_ignored} ignored" in output, (
            f"rust/{style}: expected {expected_ignored} ignored doctest(s)\n{output}"
        )


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_header_mentions_oneshot_and_selftest(lang: str) -> None:
    """The header documents the one-shot call and the self-test."""
    # Act
    src = _source(lang)

    # Assert
    assert "One-shot:" in src, f"{lang}: header missing One-shot: line"
    assert "Verify:" in src, f"{lang}: header missing Verify: line"
    assert _names(lang)["self_test"] in src, (
        f"{lang}: header missing self-test reference"
    )


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_each_function_is_documented(lang: str) -> None:
    """The four invariant doc-block summaries each appear in the output."""
    # Arrange -- the invariant summaries authored once in comments.py.
    # ``finalize`` is deliberately excluded: its summary is parameter-aware
    # (see test_finalize_summary_*), not a fixed string.
    summaries = (
        "Return the initial CRC state",
        "Fold input into the running CRC state",
        "One-shot convenience",
        "Self-test the implementation",
    )

    # Act
    src = _source(lang)

    # Assert
    for summary in summaries:
        assert summary in src, f"{lang}: missing doc block summary {summary!r}"


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_finalize_summary_tracks_xorout(lang: str) -> None:
    """finalize's summary reflects whether the algorithm has a final XOR.

    The body XORs only when ``xorout != 0``; the summary must agree.  crc32
    has ``xorout=0xFFFFFFFF`` (final XOR) while crc16-modbus has ``xorout=0``
    (a ``return state`` no-op), so the two must read differently.
    """
    # Act
    xor_src = _source(lang, "crc32")
    noop_src = _source(lang, "crc16-modbus")

    # Assert -- xor-only algorithm names the XOR, no-op algorithm denies it.
    assert "Apply the final XOR to produce the CRC." in xor_src, (
        f"{lang}: crc32 finalize must document the final XOR"
    )
    assert "applies no final transform" not in xor_src, (
        f"{lang}: crc32 finalize must not claim it is a no-op"
    )
    assert "this algorithm applies no final transform" in noop_src, (
        f"{lang}: crc16-modbus finalize must document the no-op"
    )
    assert "final XOR" not in noop_src, (
        f"{lang}: crc16-modbus finalize must not claim a final XOR"
    )


def test_finalize_summary_reflect_case() -> None:
    """A ``refin != refout`` algorithm documents output reflection in finalize.

    One catalogue entry is asymmetric (crc12-umts: refin=False, refout=True,
    xorout=0) and reaches the reflect-only branch; no catalogue entry combines
    reflection with a final XOR, so the reflect+XOR wording is only reachable
    through a custom spec and is exercised directly here.
    """
    # Arrange -- a custom spec with mismatched reflection and a final XOR;
    # generate_python_from_entry is the seam for non-catalogue algorithms.
    from crcglot.lang.python import generate_python_from_entry
    from crcglot.catalogue import AlgorithmInfo

    algo = AlgorithmInfo(
        width=8,
        poly=0x07,
        init=0x00,
        refin=True,
        refout=False,
        xorout=0x55,
        check=0x00,
        desc="reflect-case probe",
        source="custom",
    )

    # Act
    src = generate_python_from_entry("odd", algo)

    # Assert
    expected = "Reflect the CRC and apply the final XOR to produce the result."
    assert expected in src, "mismatched refin/refout must document reflection"


def test_finalize_wording_covers_all_shapes() -> None:
    """Each (reflects, xors) shape gets its own summary and matching predicate."""
    # Arrange / Act -- all four shapes; reflects := refout != refin.
    from crcglot.comments.model import _finalize_wording

    actual = {
        "reflect+xor": _finalize_wording(refin=True, refout=False, xorout=0x55),
        "reflect": _finalize_wording(refin=True, refout=False, xorout=0),
        "xor": _finalize_wording(refin=True, refout=True, xorout=0x55),
        "noop": _finalize_wording(refin=True, refout=True, xorout=0),
    }
    expected = {
        "reflect+xor": (
            "Reflect the CRC and apply the final XOR to produce the result.",
            "reflects the CRC and applies the final XOR to produce the result.",
        ),
        "reflect": (
            "Reflect the CRC to produce the final result.",
            "reflects the CRC to produce the final result.",
        ),
        "xor": (
            "Apply the final XOR to produce the CRC.",
            "applies the final XOR to produce the CRC.",
        ),
        "noop": (
            "Return the finished CRC; this algorithm applies no final transform.",
            "returns the finished CRC; this algorithm applies no final transform.",
        ),
    }

    # Assert
    assert actual == expected, f"finalize (summary, predicate) mismatch: {actual}"


# ── special considerations ───────────────────────────────────────────────


def test_c_selftest_documents_zero_on_success() -> None:
    """C's self-test returns an int; the docs must state 0 == success."""
    # Act
    src = _source("c")

    # Assert
    assert "returns 0 on success" in src, "C header must document 0-on-success"


class TestSignedResultCaveat:
    """Targets without unsigned integers say when a result can read negative.

    Java's int (width 32) and long (width 64), and Lua 5.3+'s signed 64-bit
    integer (width 64), hold a correct bit pattern whose decimal value is
    negative when the high bit is set: CRC-64/XZ's check value 0x995DC9BBDF1939FA
    prints as -7395533204333446662.  Narrower widths never reach the sign bit,
    so they carry no caveat.  Width 64 used to go undocumented in both.
    """

    @pytest.mark.parametrize(
        ("lang", "algorithm", "conversion"),
        [
            ("java", "crc32", "Integer.toUnsignedLong"),
            ("java", "crc64-xz", "Long.toUnsignedString"),
            ("lua", "crc64-xz", 'string.format("%u", x)'),
        ],
        ids=["java-w32", "java-w64", "lua-w64"],
    )
    def test_sign_bit_width_documents_the_unsigned_conversion(
        self, lang, algorithm, conversion
    ):
        # Act
        src = _source(lang, algorithm, variant="table")

        # Assert -- the header plus the finalize and one-shot docs name it.
        actual = src.count(conversion)
        assert actual >= 3, (
            f"{lang}/{algorithm}: {conversion} appears {actual}x; expected it in "
            "the header, finalize and the one-shot"
        )

    @pytest.mark.parametrize(
        ("lang", "width"),
        [("java", 16), ("java", 40), ("lua", 32)],
        ids=["java-w16", "java-w40-long", "lua-w32"],
    )
    def test_width_below_the_sign_bit_has_no_caveat(self, lang, width):
        """Java holds widths 33-63 in a long that they never fill; the catalogue
        has none, so a custom polynomial covers that range."""
        # Arrange
        from crcglot.catalogue import custom_algorithm

        cust = custom_algorithm(width=width, poly=0x1021)

        # Act
        src = "\n".join(f.content for f in generate_files(lang, custom=cust))

        # Assert
        assert "high bit is set" not in src, (
            f"{lang}/width {width}: cannot read negative, yet carries a sign caveat"
        )


def test_verilog_documents_one_byte_update() -> None:
    """Verilog's update takes one byte; the gotcha must be in the comments."""
    # Act
    src = _source("verilog")

    # Assert
    assert "byte per call" in src, (
        "Verilog update must document its one-byte-per-call contract"
    )


@pytest.mark.parametrize("lang", ("verilog", "vhdl"))
def test_hdl_documents_simulator_scope(lang: str) -> None:
    """Both HDLs disclose they are simulator references, not synthesizable RTL."""
    # Act
    src = _source(lang)

    # Assert
    assert "Simulator reference" in src, f"{lang}: missing simulator-scope note"


# ── comment-balance safety ───────────────────────────────────────────────


# Valid (language, name, variant) cells for the block-comment balance check.
# Built explicitly (not via skips) so the run is all-green: slice8 only
# applies at width 32/64, so it is paired only with the wide algorithms.
_BLOCK_BALANCE_CELLS = [
    (lang, name, variant)
    for lang in _BLOCK_COMMENT_LANGS
    for name in ("crc32", "crc8", "crc16-modbus", "crc64-xz")
    for variant in LANGUAGES[lang].variants_for_width(ALGORITHMS[name].width)
]


@pytest.mark.parametrize("lang, name, variant", _BLOCK_BALANCE_CELLS)
def test_block_comments_balanced(lang: str, name: str, variant: str) -> None:
    """Block-comment output never emits an unmatched ``/*`` or ``*/``.

    A stray ``*/`` inside a description or example would prematurely close the
    comment and break compilation -- the one failure mode the execution suite
    might miss if the bad text lands in a rarely-compiled cell.
    """
    # Act
    out = LANGUAGES[lang].generator(name, variant=variant)
    assert out is not None, f"{lang}: generator returned None for {name!r}"
    src = "\n".join(out) if isinstance(out, tuple) else out

    # Assert
    actual_open = src.count("/*")
    actual_close = src.count("*/")
    assert actual_open == actual_close, (
        f"{lang}/{name}/{variant}: unbalanced block comments "
        f"({actual_open} '/*' vs {actual_close} '*/')"
    )


def test_no_catalogue_description_contains_block_marker() -> None:
    """No catalogue ``desc`` carries a ``/*`` or ``*/`` block-comment marker.

    The ``plain`` renderer is line-oriented and passes descriptions through
    verbatim, so a catalogue entry whose prose contained a comment terminator
    would silently unbalance the C header.  Guard the *inputs* so that can
    never happen, rather than trying to escape it at render time.
    """
    # Act / Assert
    offenders = [
        name
        for name, algo in ALGORITHMS.items()
        if "/*" in algo.desc or "*/" in algo.desc
    ]
    assert offenders == [], (
        f"catalogue descriptions must not contain block-comment markers: {offenders}"
    )


# ── reproduce-with-crcglot provenance block ──────────────────────────────
#
# Every file header carries a "Reproduce with crcglot <version>:" block whose
# second line is the exact command that regenerates the file (always on, no
# flag).  It flows through the shared `_header_body` (plain / numpy / rest /
# rustdoc / godoc / docfx / jsdoc / javadoc) and the two hand-written header
# bodies (google, doxygen), so it must render in EVERY (language, style) cell
# with balanced delimiters where the style is block-based.  C also carries the
# version and command in the linkable `const` record (see test_c_gen.py).

_PROV_MARKER = "Reproduce with crcglot "


def _prov_command(text: str) -> str:
    """The command under the block's lead, comment prefix removed.

    The reST styles put a blank line between the ``::`` lead and the
    command (a literal block), so this takes the first line after the lead
    that holds the command rather than the very next line.
    """
    lines = text.splitlines()
    lead = next(i for i, ln in enumerate(lines) if _PROV_MARKER in ln)
    command_line = next(ln for ln in lines[lead + 1 :] if "crcglot " in ln)
    return command_line[command_line.index("crcglot ") :]


# Every (language, style) pair, derived from the registry so a new style is
# covered automatically (age-proof, per the project's cruft-audit guidance).
_PROV_STYLE_CELLS = [
    (lang, style) for lang in sorted(LANGUAGES) for style in styles_for_language(lang)
]


def _prov_source(
    lang: str, *, style: str, name: str = "crc32", variant: str = "bitwise"
) -> str:
    """Generate ``name`` for ``lang`` in ``style`` and flatten to one string."""
    out = LANGUAGES[lang].generator(
        name,
        variant=variant,
        comment_style=style,
    )
    assert out is not None, f"{lang}/{style}: generator returned None for {name!r}"
    return "\n".join(out) if isinstance(out, tuple) else out


def test_prov_stamps_the_crcglot_version() -> None:
    """The block stamps the producing ``crcglot.__version__`` so a reader knows
    which release emitted the file and can regenerate it with the same one."""
    # Arrange
    import crcglot

    # Act
    src = _prov_source("c", style="plain")

    # Assert -- the block's lead line carries the installed crcglot version.
    expected = f"Reproduce with crcglot {crcglot.__version__}:"
    assert expected in src, f"header should open the block with {expected!r}"


@pytest.mark.parametrize("lang, style", _PROV_STYLE_CELLS)
def test_prov_block_present_in_every_style(lang: str, style: str) -> None:
    """Every (language, style) cell emits the block with its command, and
    block-comment styles stay delimiter-balanced (no injection)."""
    # Act
    src = _prov_source(lang, style=style)

    # Assert -- the block is present and its command names this request.
    assert _PROV_MARKER in src, f"{lang}/{style}: reproduce-with block missing"
    actual = _prov_command(src)
    expected = f"crcglot {lang} crc32 --small --comment={style} --naming="
    assert actual.startswith(expected), (
        f"{lang}/{style}: command {actual!r} should start {expected!r}"
    )

    # Assert -- block-comment renderings remain balanced.
    actual_open, actual_close = src.count("/*"), src.count("*/")
    assert actual_open == actual_close, (
        f"{lang}/{style}: provenance block unbalanced the comment "
        f"({actual_open} '/*' vs {actual_close} '*/')"
    )


def test_prov_variant_is_canonical() -> None:
    """The command names the resolved variant's flag, never ``--fast``.

    Rust ``crc32`` with ``variant="auto"`` resolves to slice-by-8; the command
    must say ``--slice8``, so a later release that changes what ``--fast``
    means still regenerates the same file.
    """
    # Act
    src = _prov_source("rust", style="plain", name="crc32", variant="auto")

    # Assert
    actual = _prov_command(src).split()[3]
    expected = "--slice8"
    assert actual == expected, (
        f"provenance should name the resolved {expected!r}, got {actual!r}"
    )


def test_prov_spells_out_a_custom_polynomial() -> None:
    """A custom's command carries its parameters (it used to say only
    ``algorithm: custom``, which reproduces nothing)."""
    # Arrange
    from crcglot.catalogue import custom_algorithm

    cust = custom_algorithm(width=16, poly=0x1021, desc="a custom crc")

    # Act
    files = LANGUAGES["rust"].generate_files(custom=cust)
    actual = _prov_command(files[0].content)

    # Assert
    expected = (
        "crcglot rust --custom width=16 poly=0x1021 init=0x0000 refin=false "
        'refout=false xorout=0x0000 "desc=a custom crc" --table'
    )
    assert actual.startswith(expected), (
        f"custom command {actual!r} should start {expected!r}"
    )


def _replay_requests() -> list:
    """(language, generate_files kwargs) cases whose block must replay.

    Every language, with each naming knob the CLI has (``name=``,
    ``symbol=`` + ``name=``, a non-default style and variant), customs with
    and without a description and a name, and two bundles: one whose members
    resolve to different variants (the command says ``--fast``) and one named,
    in a doc style, whose members share a variant.
    """
    from crcglot.catalogue import custom_algorithm

    quoted = custom_algorithm(
        width=16,
        poly=0x1021,
        init=0xFFFF,
        refin=True,
        refout=True,
        desc='a "quoted" crc',
    )
    plain = custom_algorithm(width=12, poly=0x80F)
    cases = []
    for lang in sorted(LANGUAGES):
        cases += [
            (lang, {"algorithm": "crc16-xmodem"}),
            (
                lang,
                {
                    "algorithm": "crc32",
                    "variant": "bitwise",
                    "comment_style": styles_for_language(lang)[-1],
                },
            ),
            (lang, {"algorithm": "crc16-xmodem", "name": "my-widget"}),
            (lang, {"custom": quoted, "name": "frame_crc"}),
            (lang, {"custom": plain}),
            (lang, {"algorithm": ["crc32", "crc8"]}),
            (
                lang,
                {
                    "algorithm": ["crc16-xmodem", "crc16-modbus"],
                    "name": "my-bundle",
                    "comment_style": styles_for_language(lang)[-1],
                },
            ),
        ]
        if lang != "java":  # Java refuses symbol=
            cases.append(
                (lang, {"algorithm": "crc32", "symbol": "crc32", "name": "out"})
            )
    return cases


_REPLAY = _replay_requests()


def _replay_id(value) -> str:
    return "+".join(value) if isinstance(value, list) else str(value)


class TestReproduceCommandReplays:
    """The command in a file's reproduce block regenerates that file.

    Regression for Finding 2 of the Fable 2026-12-10 generated-comments review
    (docs/verification/2026-12-10-fable-generated.md): the block was a list of
    ``key: value`` fields whose ``symbol:`` held a base name, not what the
    CLI's ``symbol=`` means, whose ``naming:`` was false once ``symbol=`` was
    used, whose ``variant: bitwise`` named no flag, and which carried no
    parameters for a custom.  Feeding it back gave a different file or an
    error.  Each case here generates through the Python API, runs the block's
    command through the real CLI, and requires the same bytes back.
    """

    @pytest.mark.parametrize(
        ("lang", "kwargs"),
        _REPLAY,
        ids=[
            f"{lang}-"
            + "-".join(
                f"{k}={_replay_id(v) if k != 'custom' else 'custom'}"
                for k, v in kw.items()
            )
            for lang, kw in _REPLAY
        ],
    )
    def test_block_command_regenerates_the_file(self, lang, kwargs, capsys):
        # Arrange
        import shlex

        from crcglot.cli import main

        files = LANGUAGES[lang].generate_files(**kwargs)
        command = _prov_command(files[0].content)

        # Act
        rc = main(shlex.split(command)[1:])
        out, err = capsys.readouterr()

        # Assert
        assert rc == 0, f"{command!r} failed: {err!r}"
        for f in files:
            assert f.content in out, (
                f"{command!r} did not regenerate {f.filename} byte for byte"
            )


class TestCustomProvenanceScoping:
    """Generated comments claim reveng origin / independent references only when true.

    Regression for Finding 3 of the Fable verification report
    (docs/verification/2026-07-02-fable.md): every custom generation used to stamp
    "Generated by crcglot from reveng/<symbol> -- a verified reference
    implementation" and headline the self-test as "against independent
    reference CRCs", neither of which is true for a non-catalogue custom
    (its check value is crcglot-computed).  docs/generated-code.md's
    embedded-self-test section states the custom limitation correctly; the
    generated files must agree with it.
    """

    _REVENG_LINE = "parameters from the reveng CRC catalogue"
    _CUSTOM_LINE = "custom parameters (not a reveng catalogue entry"
    _INDEP_SUMMARY = "against independent reference CRCs"
    _CUSTOM_SUMMARY = "against its embedded check value"
    _CUSTOM_NOTE = "no independent reference"

    @staticmethod
    def _content(language: str, **kwargs) -> str:
        files = LANGUAGES[language].generate_files(**kwargs)
        return "\n".join(f.content for f in files)

    @pytest.mark.parametrize("language", sorted(LANGUAGES))
    def test_catalogue_output_keeps_the_reveng_line(self, language):
        # Act
        src = self._content(language, algorithm="crc32")

        # Assert
        assert self._REVENG_LINE in src, (
            f"{language}: catalogue output lost the reveng origin line"
        )
        assert self._INDEP_SUMMARY in src, (
            f"{language}: catalogue self-test summary must claim independent refs"
        )

    @pytest.mark.parametrize("language", sorted(LANGUAGES))
    def test_custom_output_is_scoped(self, language):
        # Arrange -- a genuine non-catalogue polynomial (no goldens exist).
        from crcglot.catalogue import custom_algorithm

        cust = custom_algorithm(width=16, poly=0x1337, init=0xABCD)

        # Act
        src = self._content(language, custom=cust)

        # Assert -- no reveng claim, no independence claim, scoped note present.
        # Only the origin line ("not a reveng catalogue entry") may name reveng:
        # VHDL's self-test comment once called a custom's check value "the
        # canonical reveng check value", which the "reveng/" check missed.
        actual_reveng = [
            ln.strip()
            for ln in src.splitlines()
            if "reveng" in ln and "not a reveng catalogue entry" not in ln
        ]
        assert actual_reveng == [], (
            f"{language}: custom output mentions reveng: {actual_reveng}"
        )
        assert self._REVENG_LINE not in src, (
            f"{language}: custom output claims a verified reference"
        )
        assert self._CUSTOM_LINE in src, (
            f"{language}: custom output lacks the scoped origin line"
        )
        assert self._CUSTOM_SUMMARY in src, (
            f"{language}: custom self-test summary is not scoped"
        )
        assert self._CUSTOM_NOTE in src, (
            f"{language}: custom self-test note must state no independent reference"
        )

    def test_goldens_matching_custom_keeps_independent_wording(self):
        """A custom whose parameters coincide with a catalogue entry picks up
        the four independent goldens (parameter resolution), so its self-test
        may keep the independent-references wording; its origin line still
        reads as custom."""
        # Arrange -- crc5-usb's exact parameters through the custom door.
        from crcglot.catalogue import custom_algorithm

        cust = custom_algorithm(
            width=5, poly=0x05, init=0x1F, refin=True, refout=True, xorout=0x1F
        )

        # Act
        src = self._content("c", custom=cust)

        # Assert
        assert self._CUSTOM_LINE in src, (
            "params-matching custom must still read as custom in its origin line"
        )
        assert self._INDEP_SUMMARY in src, (
            "params-matching custom carries the catalogue goldens, so the "
            "independent-references summary is true and must stay"
        )

    @pytest.mark.parametrize(
        ("language", "style"),
        [("c", "doxygen"), ("python", "google")],
        ids=["c-doxygen", "python-google"],
    )
    def test_style_specific_headers_scope_the_custom_line_too(self, language, style):
        """doxygen and google build their own headers (separate copies of the
        origin line), so the scoping must hold there as well."""
        # Arrange
        from crcglot.catalogue import custom_algorithm

        cust = custom_algorithm(width=16, poly=0x1337)

        # Act
        src = self._content(language, custom=cust, comment_style=style)

        # Assert
        assert self._REVENG_LINE not in src, (
            f"{language}/{style}: custom output claims a reveng origin"
        )
        assert self._CUSTOM_LINE in src, (
            f"{language}/{style}: scoped origin line missing"
        )


_STYLE_CASES = [
    (language, style.name)
    for language, info in sorted(LANGUAGES.items())
    for style in info.styles
]


class TestNonRevengEntryNamesItsSource:
    """A catalogue entry reveng does not list is credited to its own source.

    Regression for Finding 1 of the 2026-12-10 Fable review of generated
    comments (docs/verification/2026-12-10-fable-generated.md): every catalogue
    header read "Generated by crcglot from reveng/<name> -- a verified
    reference implementation", including crc8-bacnet and crc32-bacnet, which
    reveng does not list and whose parameters come from the BACnet spec as
    cited by the IETF draft in ``AlgorithmInfo.source``.  crc8-bacnet's
    polynomial was wrong at the time, so the line vouched for a wrong CRC.
    """

    _SOURCE = ALGORITHMS["crc8-bacnet"].source

    @pytest.mark.parametrize(
        ("language", "style"),
        _STYLE_CASES,
        ids=[f"{lang}-{s}" for lang, s in _STYLE_CASES],
    )
    def test_origin_line_names_the_entry_source(self, language, style):
        # Act
        files = LANGUAGES[language].generate_files(
            algorithm="crc8-bacnet", comment_style=style
        )
        src = "\n".join(f.content for f in files)

        # Assert -- the origin line names the spec; nothing else credits reveng.
        expected_line = f"parameters from {self._SOURCE} (not a reveng catalogue entry)"
        assert expected_line in src, (
            f"{language}/{style}: origin line should read {expected_line!r}"
        )
        actual_reveng = [
            ln.strip()
            for ln in src.splitlines()
            if "reveng" in ln and "not a reveng catalogue entry" not in ln
        ]
        assert actual_reveng == [], (
            f"{language}/{style}: crc8-bacnet output credits reveng: {actual_reveng}"
        )


# ── doc tools accept files generated in their own style ──────────────────

#: One CRC and a two-CRC bundle, with no class name in common, so both can
#: share one C# project or one javadoc run.
_DOC_TOOL_REQUESTS: dict[str, str | list[str]] = {
    "single": "crc16-xmodem",
    "bundle": ["crc32", "crc8"],
}


def _doc_tool_files(lang: str, style: str, request_id: str) -> list:
    algorithm = _DOC_TOOL_REQUESTS[request_id]
    return list(
        LANGUAGES[lang].generate_files(algorithm=algorithm, comment_style=style)
    )


def _comment_before(lines: list[str], i: int) -> list[str]:
    """The comment block that ends on the line above ``lines[i]``, if any."""
    end = i - 1
    if end < 0 or not lines[end].strip().endswith(("*/", "</summary>")):
        return []
    start = end
    while start > 0 and not lines[start].lstrip().startswith(("/*", "///")):
        start -= 1
    while start > 0 and lines[start - 1].lstrip().startswith("///"):
        start -= 1
    return lines[start : end + 1]


class TestDocToolStyleLayout:
    """Each doc-tool style lays out what its tool needs to document the file.

    Regression for Fable 2026-12-10, generated Finding 9.  Built in their
    own style, the files drew warnings from the tool the style is named
    after: C#'s compiler flagged the doxygen ``/** @file */`` block (CS1587)
    and the undocumented class (CS1591); doxygen flagged the C provenance
    record and the Java and C# classes; javadoc flagged the implicit
    constructor.  javadoc and doxygen also ran the header's example and
    reproduce command into the prose around them.  These check the layout
    that fixes each one; TestDocToolsBuildCleanly runs javadoc and the C#
    compiler themselves (doxygen is not a required toolchain).
    """

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_csharp_doxygen_file_block_is_not_an_xml_doc(self, request_id):
        """``/*!`` is doxygen's other block opener; C# reads only ``/**``
        and ``///`` as XML docs, and one before ``using`` documents nothing."""
        # Arrange
        (cs,) = _doc_tool_files("csharp", "doxygen", request_id)

        # Act
        actual = cs.content.split("using System;")[0]

        # Assert
        assert actual.startswith("/*! @file"), (
            f"csharp/doxygen/{request_id}: file block opens {actual[:12]!r}"
        )
        assert "/**" not in actual and "///" not in actual, (
            f"csharp/doxygen/{request_id}: an XML doc precedes 'using'"
        )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    @pytest.mark.parametrize("style", ["docfx", "doxygen"])
    def test_csharp_classes_carry_an_xml_doc(self, style, request_id):
        # Arrange
        (cs,) = _doc_tool_files("csharp", style, request_id)
        lines = cs.content.splitlines()

        # Act
        classes = [
            i for i, ln in enumerate(lines) if ln.startswith("public static class ")
        ]
        actual = {lines[i]: _comment_before(lines, i) for i in classes}

        # Assert -- the bundle has a class per CRC; each one is documented.
        assert len(classes) == (2 if request_id == "bundle" else 1), (
            f"csharp/{style}/{request_id}: classes {list(actual)}"
        )
        for decl, doc in actual.items():
            assert doc and doc[0].lstrip().startswith(("/**", "///")), (
                f"csharp/{style}/{request_id}: {decl!r} has no XML doc: {doc}"
            )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    @pytest.mark.parametrize("style", ["plain", "doxygen"])
    def test_c_provenance_record_is_documented(self, style, request_id):
        # Arrange
        header = next(
            f
            for f in _doc_tool_files("c", style, request_id)
            if f.filename.endswith(".h")
        )
        lines = header.content.splitlines()
        opener = "/**" if style == "doxygen" else "/*"

        # Act
        decls = [
            i
            for i, ln in enumerate(lines)
            if ln.strip()
            in ("typedef struct {", "const char *version;", "const char *command;")
            or ln.startswith("extern const crcglot_provenance_t ")
        ]
        actual = {lines[i].strip(): _comment_before(lines, i) for i in decls}

        # Assert
        assert len(decls) >= 4, f"c/{style}/{request_id}: record lines {list(actual)}"
        for decl, doc in actual.items():
            assert doc and doc[0].lstrip().startswith(opener), (
                f"c/{style}/{request_id}: {decl!r} has no {opener} doc: {doc}"
            )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    @pytest.mark.parametrize("style", [s.name for s in LANGUAGES["java"].styles])
    def test_java_class_has_one_private_constructor(self, style, request_id):
        """A bundle combines one class per CRC, so it must keep exactly one."""
        # Arrange
        (java,) = _doc_tool_files("java", style, request_id)
        cls = java.filename.removesuffix(".java")

        # Act
        actual = java.content.count(f"    private {cls}() {{}}")

        # Assert
        assert actual == 1, f"java/{style}/{request_id}: {actual} private constructors"

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_java_doxygen_header_documents_the_class(self, request_id):
        # Arrange
        (java,) = _doc_tool_files("java", "doxygen", request_id)
        lines = java.content.splitlines()
        decl = next(
            i for i, ln in enumerate(lines) if ln.startswith("public final class")
        )

        # Act -- only blank lines may separate the header from the class.
        header_end = max(i for i in range(decl) if lines[i].strip() == "*/")
        actual_between = [ln for ln in lines[header_end + 1 : decl] if ln.strip()]

        # Assert
        assert "@file" not in java.content, f"java/doxygen/{request_id}: @file block"
        assert actual_between == [], (
            f"java/doxygen/{request_id}: between header and class: {actual_between}"
        )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    @pytest.mark.parametrize("lang", sorted(_DOXYGEN_LANGS))
    def test_doxygen_reproduce_command_is_a_code_block(self, lang, request_id):
        # Arrange
        text = "\n".join(
            f.content for f in _doc_tool_files(lang, "doxygen", request_id)
        )
        lines = [ln.lstrip(" */!").rstrip() for ln in text.splitlines()]

        # Act
        lead = next(i for i, ln in enumerate(lines) if ln.startswith("Reproduce with"))
        actual = lines[lead - 1 : lead + 4]

        # Assert -- a paragraph break, the lead, then the command fenced.
        assert actual[0] == "" and actual[2] == "@code{.unparsed}", (
            f"{lang}/doxygen/{request_id}: reproduce block {actual}"
        )
        assert actual[3].startswith(f"crcglot {lang} ") and actual[4] == "@endcode", (
            f"{lang}/doxygen/{request_id}: reproduce block {actual}"
        )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_javadoc_header_marks_every_paragraph(self, request_id):
        """javadoc joins lines and ignores blank ones, so a paragraph or a
        code block exists only where an HTML tag opens it."""
        # Arrange
        (java,) = _doc_tool_files("java", "javadoc", request_id)
        header = java.content.split("*/")[0]
        lines = [ln.lstrip(" /*").rstrip() for ln in header.splitlines()]

        # Act -- the paragraphs after the summary, code blocks set aside.
        paragraphs, current, in_pre = [], [], False
        for ln in lines[1:]:
            if ln.startswith("<pre>"):
                in_pre = True
            if in_pre:
                in_pre = not ln.endswith("</pre>")
                continue
            if ln:
                current.append(ln)
            elif current:
                paragraphs.append(current)
                current = []
        paragraphs += [current] if current else []
        actual_unmarked = [
            p[0] for p in paragraphs if not p[0].startswith(("<p>", "<ul>"))
        ]

        # Assert
        assert actual_unmarked == [], (
            f"java/javadoc/{request_id}: paragraphs without <p>: {actual_unmarked}"
        )
        assert "<pre>\ncrcglot java " in "\n".join(lines), (
            f"java/javadoc/{request_id}: reproduce command not in <pre>"
        )
        if request_id == "single":
            assert "<pre>{@code" in lines, "java/javadoc: example not in <pre>{@code"


_CS_DOC_PROJECT = """\
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net{major}.0</TargetFramework>
    <GenerateDocumentationFile>true</GenerateDocumentationFile>
    <ImplicitUsings>disable</ImplicitUsings>
  </PropertyGroup>
</Project>
"""


def _dotnet_major() -> str:
    out = subprocess.run(
        ["dotnet", "--version"], capture_output=True, text=True, timeout=60
    )
    return out.stdout.strip().split(".")[0]


@pytest.mark.slow
class TestDocToolsBuildCleanly:
    """javadoc and the C# compiler report nothing on files in their styles.

    Regression for Fable 2026-12-10, generated Finding 9 (see
    TestDocToolStyleLayout for the layout these depend on).  Each run takes a
    single CRC and a two-CRC bundle together.
    """

    @pytest.mark.skipif(not _has_dotnet_sdk(), reason="dotnet SDK not on PATH")
    @pytest.mark.parametrize("style", ["docfx", "doxygen"])
    def test_csharp_doc_build_has_no_warnings(self, style, tmp_path):
        # Arrange
        for request_id in _DOC_TOOL_REQUESTS:
            for f in _doc_tool_files("csharp", style, request_id):
                (tmp_path / f.filename).write_text(f.content, encoding="utf-8")
        project = _CS_DOC_PROJECT.format(major=_dotnet_major())
        (tmp_path / "docs.csproj").write_text(project, encoding="utf-8")

        # Act
        build = _run_tool(["dotnet", "build", "-nologo", "-clp:NoSummary"], tmp_path)
        actual = sorted(
            {ln.split(" [")[0] for ln in build.stdout.splitlines() if " CS" in ln}
        )

        # Assert
        assert build.returncode == 0, f"csharp/{style}: build failed:\n{build.stdout}"
        assert actual == [], f"csharp/{style}: compiler diagnostics {actual}"

    @pytest.mark.skipif(_tool("javadoc") is None, reason="javadoc not on PATH")
    def test_javadoc_reports_nothing(self, tmp_path):
        # Arrange
        sources = []
        for request_id in _DOC_TOOL_REQUESTS:
            for f in _doc_tool_files("java", "javadoc", request_id):
                (tmp_path / f.filename).write_text(f.content, encoding="utf-8")
                sources.append(f.filename)

        # Act
        run = _run_tool(
            ["javadoc", "-Xdoclint:all", "-quiet", "-d", "api", *sources], tmp_path
        )
        actual = [ln for ln in (run.stdout + run.stderr).splitlines() if ln.strip()]

        # Assert
        assert run.returncode == 0, f"javadoc failed: {actual}"
        assert actual == [], f"javadoc output: {actual}"


# ── the self-test advice fits the target ─────────────────────────────────


def _prose(text: str) -> str:
    """``text`` with comment markers and line breaks removed, lowercased."""
    marker = re.compile(r"^\s*(//!|///?|--|#|\*|/\*\*?|/\*!|\"\"\"|<p>)?\s*")
    lines = (marker.sub("", ln) for ln in text.splitlines())
    return " ".join(" ".join(lines).split()).lower()


def _selftest_advice(lang: str) -> str:
    from importlib import import_module

    from crcglot.comments.model import DEFAULT_SELFTEST_ADVICE

    module = import_module(f"crcglot.lang.{lang}")
    return getattr(module, "_SELFTEST_ADVICE", DEFAULT_SELFTEST_ADVICE)


_NOT_COMPILED = ("lua", "python", "typescript", "verilog", "vhdl")


class TestSelfTestAdviceFitsTheTarget:
    """Every header says when to run the self-test, and the self-test's own
    doc comment says the same thing.

    Regression for Fable 2026-12-10, generated Finding 11: the Python, Lua
    and TypeScript headers said "run it once on your toolchain to catch a
    compiler / endianness mismatch" while Python's google style said
    "interpreter ... build / width", so the same file gave different advice
    in different styles, and the docs say Python does not need the run at
    all.  Verilog and VHDL had the compiler wording too.
    """

    @pytest.mark.parametrize(("lang", "style"), _STYLE_CASES)
    def test_header_and_self_test_doc_give_the_same_advice(self, lang, style):
        # Arrange
        expected = _prose(_selftest_advice(lang)).rstrip(".")

        # Act
        files = LANGUAGES[lang].generate_files(algorithm="crc32", comment_style=style)
        actual = _prose("\n".join(f.content for f in files)).count(expected)

        # Assert -- once on the Verify line, once in the self-test's doc.
        assert actual >= 2, (
            f"{lang}/{style}: advice {expected!r} printed {actual} time(s)"
        )

    @pytest.mark.parametrize(
        ("lang", "style"),
        [(lang, s) for lang, s in _STYLE_CASES if lang in _NOT_COMPILED],
    )
    def test_no_compiler_wording_where_nothing_is_compiled(self, lang, style):
        # Arrange
        from crcglot.catalogue import custom_algorithm

        requests: tuple[dict[str, Any], ...] = (
            {"algorithm": "crc32"},
            {"algorithm": ["crc32", "crc8"]},
            {"custom": custom_algorithm(width=16, poly=0x1021)},
        )

        # Act
        text = "\n".join(
            f.content
            for request in requests
            for f in LANGUAGES[lang].generate_files(comment_style=style, **request)
        )
        actual = sorted(
            {w for w in ("toolchain", "compiler", "endianness") if w in text.lower()}
        )

        # Assert
        assert actual == [], f"{lang}/{style}: says {actual}"


class TestCustomHeaderStatesParametersOnce:
    """A custom's header names it, then gives its parameters on one line.

    Regression for Fable 2026-12-10, generated Finding 11: the first line
    repeated the parameters in Python's format (``refin=False``,
    ``xorout=0x155``) above a Parameters line in crcglot's (``refin=false``,
    ``xorout=0x0155``).
    """

    @pytest.mark.parametrize(("lang", "style"), _STYLE_CASES)
    def test_only_the_parameters_line_states_the_parameters(self, lang, style):
        # Arrange
        from crcglot.catalogue import custom_algorithm

        cust = custom_algorithm(width=13, poly=0x1CF5, init=0x1ABC, refout=True)

        # Act
        files = LANGUAGES[lang].generate_files(custom=cust, comment_style=style)
        text = "\n".join(f.content for f in files)
        actual = [
            ln.strip()
            for ln in text.splitlines()
            if "init=0x1ABC" in ln and "crcglot " not in ln and "--custom" not in ln
        ]

        # Assert -- one Parameters line per file (C's .h and .c each have one).
        assert len(actual) == len(files), f"{lang}/{style}: {actual}"
        assert all("Parameters:" in ln for ln in actual), f"{lang}/{style}: {actual}"


# ── godoc / rustdoc headers are the package / module docs ────────────────


def _only_file(lang: str, style: str, request_id: str) -> str:
    (f,) = _doc_tool_files(lang, style, request_id)
    return f.content


def _doc_comment_lines(text: str, marker: str) -> list[str]:
    """The run of ``marker`` lines that opens ``text``, markers stripped."""
    run = []
    for line in text.splitlines():
        if not line.startswith(marker):
            break
        run.append(line[len(marker) :])
    return run


class TestPackageAndModuleDocs:
    """The godoc header is the package doc and the rustdoc header is the
    module doc, so ``go doc`` and ``cargo doc`` show them.

    Regression for Fable 2026-12-10, generated Finding 11: both headers were
    ordinary ``//`` comments that neither tool attaches to anything, and
    godoc ran each function's parameters together into one paragraph.
    """

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_godoc_header_sits_on_the_package_clause(self, request_id):
        # Arrange
        text = _only_file("go", "godoc", request_id)
        lines = text.splitlines()

        # Act
        header = _doc_comment_lines(text, "//")
        after = lines[len(header)]

        # Assert -- no blank line between the comment and ``package crc``.
        assert header[0].startswith(" Package crc implements "), (
            f"go/{request_id}: header opens {header[0]!r}"
        )
        assert after == "package crc", (
            f"go/{request_id}: line after the header is {after!r}"
        )

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_godoc_header_code_is_tab_indented(self, request_id):
        # Arrange
        header = _doc_comment_lines(_only_file("go", "godoc", request_id), "//")

        # Act
        actual = [ln for ln in header if ln.startswith("\t")]

        # Assert -- the command always; the streaming loop in a single file.
        expected_command = [ln for ln in actual if ln.startswith("\tcrcglot go ")]
        assert len(expected_command) == 1, f"go/{request_id}: code lines {actual}"
        if request_id == "single":
            assert any("Update(" in ln for ln in actual), (
                f"go/{request_id}: the streaming loop is not a code block: {actual}"
            )

    def test_godoc_parameters_are_a_list(self):
        # Arrange
        text = _only_file("go", "godoc", "single")
        update = _names("go", "crc16-xmodem")["update"]

        # Act
        start = text.index(f"// {update} folds")
        doc = text[start : text.index(f"func {update}(")]

        # Assert -- go doc renders ``//   - name:`` lines as a list.
        assert "//   - state: " in doc, f"go: update's state param:\n{doc}"
        assert "//   - data: " in doc, f"go: update's data param:\n{doc}"

    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_rustdoc_header_is_the_module_doc(self, request_id):
        # Arrange
        text = _only_file("rust", "rustdoc", request_id)

        # Act
        header = _doc_comment_lines(text, "//!")
        later = [ln for ln in text.splitlines()[len(header) :] if "//!" in ln]

        # Assert -- one ``//!`` run at the top (rustc rejects one below items).
        assert header, f"rust/{request_id}: the file does not open with //!"
        assert later == [], f"rust/{request_id}: //! below the header: {later}"
        assert " ```text" in header, f"rust/{request_id}: command not in a text fence"
        if request_id == "single":
            assert " ```ignore" in header, (
                f"rust/{request_id}: example not in an ignore fence"
            )


@pytest.mark.slow
class TestPackageAndModuleDocsRender:
    """``go doc`` and ``rustdoc`` show the header on the package or module.

    The rendered side of TestPackageAndModuleDocs, for a single CRC and a
    bundle.
    """

    @pytest.mark.skipif(_tool("go") is None, reason="go not on PATH")
    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_go_doc_shows_the_package_doc(self, request_id, tmp_path):
        # Arrange
        for f in _doc_tool_files("go", "godoc", request_id):
            (tmp_path / f.filename).write_text(f.content, encoding="utf-8")
        (tmp_path / "go.mod").write_text("module example.com/crc\n\ngo 1.21\n")

        # Act
        run = _run_tool(["go", "doc", "-all", "."], tmp_path)
        package_doc = run.stdout.split("\nFUNCTIONS\n")[0]

        # Assert
        assert run.returncode == 0, f"go/{request_id}: go doc failed\n{run.stderr}"
        assert "Package crc implements" in package_doc, (
            f"go/{request_id}: no package doc\n{run.stdout}"
        )
        assert "\n    crcglot go " in package_doc, (
            f"go/{request_id}: the reproduce command is not code\n{package_doc}"
        )

    @pytest.mark.skipif(_tool("rustdoc") is None, reason="rustdoc not on PATH")
    @pytest.mark.parametrize("request_id", list(_DOC_TOOL_REQUESTS))
    def test_rustdoc_shows_the_module_doc(self, request_id, tmp_path):
        # Arrange
        (f,) = _doc_tool_files("rust", "rustdoc", request_id)
        (tmp_path / f.filename).write_text(f.content, encoding="utf-8")
        crate = Path(f.filename).stem

        # Act
        run = _run_tool(
            ["rustdoc", "--edition", "2021", "--crate-type", "lib", f.filename],
            tmp_path,
        )
        index = tmp_path / "doc" / crate / "index.html"
        page = index.read_text(encoding="utf-8") if index.exists() else ""

        # Assert
        assert run.returncode == 0, f"rust/{request_id}: rustdoc failed\n{run.stderr}"
        assert run.stderr.strip() == "", f"rust/{request_id}: {run.stderr}"
        assert "Reproduce with crcglot" in page, (
            f"rust/{request_id}: the module page has no header text"
        )
