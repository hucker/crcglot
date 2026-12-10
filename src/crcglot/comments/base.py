"""Render engine, the `plain` style, and the shared pre-render body builders.

A :class:`CommentStyle` turns the structured model into text in one language's
comment syntax.  The base class *is* the ``plain`` rendering; doc-tool styles
subclass it and override ``file_header`` / ``doc_block``.  The ``_*_body``
helpers assemble comment text **before** the language's delimiters are applied
by :func:`_render`, so styles share wording and diverge only on syntax.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from crcglot._helpers import _hex

from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample


# ── comment syntax per language (for the `plain` style) ──────────────────────


@dataclass(frozen=True)
class _Syntax:
    """How to render a `plain` comment block in one language.

    ``kind`` is ``"line"`` (prefix each line), ``"block"`` (``/* ... */``),
    or ``"docstring"`` (Python triple-quote).
    """

    kind: str
    prefix: str = ""
    open: str = "/*"
    cont: str = " *"
    close: str = " */"
    #: For ``line`` kind, the prefix used for the *file header* when it
    #: must differ from per-item docs.  Rust per-item docs are ``///``
    #: (rustdoc would bind a ``///`` file banner to the first item, and a
    #: blank line after it would warn), so the header uses plain ``//``.
    header_prefix: str = ""
    #: Opening / closing lines that wrap a code example in a per-item doc,
    #: for doc tools that would otherwise *run* an indented example.
    #: rustdoc compiles every untagged code block in a ``///`` doc as a
    #: doctest, and the example's ``chunks`` is the caller's, so ``cargo
    #: test`` would fail on it; ``ignore`` keeps it as documentation.
    code_fence: tuple[str, str] | None = None


#: The fence rustdoc renders as Rust but does not compile (see ``code_fence``).
_RUST_IGNORE_FENCE = ("```ignore", "```")

#: The sentence that introduces a reST literal-block example (``<lead>::``) in
#: the Python doc styles, which need prose before the ``::`` marker.
_EXAMPLE_LEAD = "Compute the CRC of a message that arrives in chunks"

_PLAIN_SYNTAX: dict[str, _Syntax] = {
    "c": _Syntax("block"),
    "csharp": _Syntax("line", prefix="//"),
    "go": _Syntax("line", prefix="//"),
    "java": _Syntax("line", prefix="//"),
    "lua": _Syntax("line", prefix="--"),
    "python": _Syntax("docstring"),
    "rust": _Syntax(
        "line", prefix="///", header_prefix="//", code_fence=_RUST_IGNORE_FENCE
    ),
    "typescript": _Syntax("line", prefix="//"),
    "verilog": _Syntax("line", prefix="//"),
    "vhdl": _Syntax("line", prefix="--"),
    "zig": _Syntax("line", prefix="///", header_prefix="//"),
}

#: The shared ``/** ... */`` block syntax used by doxygen, javadoc and jsdoc.
_BLOCKDOC_SYNTAX = _Syntax("block", open="/**")


def _line_sep(line: str) -> str:
    """The space after a line comment's marker; none before a tab-led line,
    which is how gofmt writes a code block in a Go doc comment (``//\tx``)."""
    return "" if line.startswith("\t") else " "


def _render(syntax: _Syntax, body: list[str], indent: int) -> list[str]:
    """Render comment ``body`` lines into ``syntax`` at ``indent`` spaces."""
    pad = " " * indent
    if syntax.kind == "line":
        return [
            f"{pad}{syntax.prefix}{_line_sep(ln)}{ln}".rstrip()
            if ln
            else f"{pad}{syntax.prefix}"
            for ln in body
        ]
    if syntax.kind == "docstring":
        if not body:
            return [f'{pad}"""', f'{pad}"""']
        out = [f'{pad}"""{body[0]}'.rstrip()]
        out += [f"{pad}{ln}".rstrip() if ln else "" for ln in body[1:]]
        out.append(f'{pad}"""')
        return out
    # block
    if not body:
        return [f"{pad}{syntax.open}{syntax.close}"]
    out = [f"{pad}{syntax.open} {body[0]}".rstrip()]
    out += [
        f"{pad}{syntax.cont} {ln}".rstrip() if ln else f"{pad}{syntax.cont}"
        for ln in body[1:]
    ]
    out.append(f"{pad}{syntax.close}")
    return out


# ── shared pre-render body builders ──────────────────────────────────────────


def _param_summary(meta: AlgoMeta) -> str:
    """The one-line Rocksoft parameter summary, shared by every style."""
    refl = f"refin={str(meta.refin).lower()}, refout={str(meta.refout).lower()}"
    return (
        f"width={meta.width}, poly={_hex(meta.poly, meta.width)}, "
        f"init={_hex(meta.init, meta.width)}, {refl}, "
        f"xorout={_hex(meta.xorout, meta.width)}"
    )


def _prov_block_lines(prov: ProvInfo, *, literal: bool = False) -> list[str]:
    """The always-on provenance block (pre-render), shared by every style.

    The producing release on the lead line, then the command that regenerates
    the file, on one line so it pastes into any shell.  ``literal`` writes it
    as a reStructuredText literal block (``::`` and a blank line), which the
    Python doc styles need: an indented line straight after a paragraph is
    an "Unexpected indentation" error to docutils.

    Examples:
        >>> p = ProvInfo("0.21.0", "crcglot c crc16-xmodem --table "
        ...              "--comment=plain --naming=snake")
        >>> _prov_block_lines(p)
        ['Reproduce with crcglot 0.21.0:', '    crcglot c crc16-xmodem --table --comment=plain --naming=snake']
    """
    lead = f"Reproduce with crcglot {prov.version}:"
    if literal:
        return [f"{lead}:", "", f"    {prov.command}"]
    return [lead, f"    {prov.command}"]


def _verify_lines(usage: UsageExample, lead: str, hang: str = "") -> list[str]:
    """The header's Verify sentence, wrapped under ``lead`` at 72 columns.

    Every style's header writes it from :attr:`UsageExample.selftest_advice`,
    so the same file gives the same advice in each style.
    """
    text = f"{usage.selftest} {usage.selftest_returns}; {usage.selftest_advice}"
    return textwrap.wrap(
        text,
        width=72,
        initial_indent=lead,
        subsequent_indent=hang,
        break_long_words=False,
        break_on_hyphens=False,
    )


def _generated_by_line(meta: AlgoMeta) -> str:
    """The header's one-line origin statement, scoped to what is true.

    It names where the parameters come from and nothing more: the reveng
    catalogue for most entries, the entry's recorded ``source`` for the few
    reveng does not list, and the caller for a custom.  It used to say
    "from reveng/<name> -- a verified reference implementation" for every
    catalogue entry, which credited the two BACnet entries to reveng and
    named no one who did the verifying (Fable 2026-12-10 reviews, generated
    comments Findings 1 and 11).
    """
    if meta.custom:
        return (
            "Generated by crcglot from custom parameters (not a reveng "
            "catalogue entry; see the self-test note on verification)."
        )
    if meta.source == "reveng":
        return "Generated by crcglot; parameters from the reveng CRC catalogue."
    return (
        f"Generated by crcglot; parameters from {meta.source} (not a reveng "
        "catalogue entry)."
    )


def _xml_escape(text: str) -> str:
    """Escape the characters that would make XML doc content ill-formed.

    Only ``&`` and ``<`` must be escaped in element content; a bare ``>``
    (as in our ``init -> update`` prose) is well-formed XML, so it is left
    readable rather than turned into ``&gt;``.  C#'s compiler checks every
    ``///`` and ``/** */`` comment as XML, and javadoc reads HTML.
    """
    return text.replace("&", "&amp;").replace("<", "&lt;")


def _bundle_title(title: str, count: int) -> str:
    """The first line of a bundle's header, shared by every style."""
    return f"{title} -- {count} CRCs generated by crcglot."


#: Where a bundle's reader finds each member's documentation.
_BUNDLE_POINTER = (
    "Each CRC's parameters, check value and streaming example are in the",
    "comment above its functions.",
)


def _bundle_body(
    title: str,
    members: Sequence[tuple[str, str]],
    prov: ProvInfo,
    *,
    literal: bool = False,
) -> list[str]:
    """The one header of a multi-CRC file (pre-render), shared by every style.

    Names the members, says where each one's own documentation is, and carries
    the single reproduce block that regenerates the whole file (as a
    reStructuredText literal block when ``literal``).
    """
    width = max(len(name) for name, _ in members)
    body = [_bundle_title(title, len(members)), ""]
    body += [f"    {name:<{width}} -- {desc}" for name, desc in members]
    body += ["", *_BUNDLE_POINTER, ""]
    return body + _prov_block_lines(prov, literal=literal)


def _rst_header_body(meta: AlgoMeta, usage: UsageExample) -> list[str]:
    """The file overview as valid reStructuredText, for Python's doc styles.

    The plain overview indents the streaming example, the ``Verify:``
    continuation and the reproduce command straight after a paragraph, which
    docutils reports as "Unexpected indentation", so a Sphinx build with
    ``-W`` failed on a file generated in the style named after it (Fable
    2026-12-10 generated-comments review, Finding 8).  Here the example and
    the command are ``::`` literal blocks and everything else is a paragraph.
    """
    return [
        f"{meta.name} -- {meta.desc}",
        "",
        f"Parameters: {_param_summary(meta)}.",
        f'check: {usage.oneshot} over "123456789" == {_hex(meta.check, meta.width)}',
        "",
        "Streaming (init -> update -> finalize); update may be called any",
        "number of times over successive chunks of the message::",
        "",
        *["    " + ln for ln in usage.streaming],
        "",
        f"One-shot: {usage.oneshot}",
        "",
        *_verify_lines(usage, "Verify: "),
        *(line for caveat in usage.caveats for line in ("", caveat)),
        "",
        _generated_by_line(meta),
        *(
            ["", *_prov_block_lines(meta.provenance, literal=True)]
            if meta.provenance is not None
            else []
        ),
    ]


def _section_syntax(language: str) -> _Syntax:
    """The ordinary (non-doc) comment a bundle member's banner renders in.

    Doc tools neither attach it to the file nor merge it with the bundle's own
    header: ``/* */`` rather than doxygen's ``/**``, ``//`` rather than
    rustdoc's ``///``, and ``#`` rather than a Python docstring, which as a
    second string statement would be invisible to ``help()`` and Sphinx.
    """
    if language == "python":
        return _Syntax("line", prefix="#")
    syntax = _PLAIN_SYNTAX[language]
    if syntax.kind == "line" and syntax.header_prefix:
        syntax = replace(syntax, prefix=syntax.header_prefix)
    return syntax


def _streaming_lead(usage: UsageExample) -> tuple[str, str]:
    """The two lines that introduce the header's streaming example."""
    if usage.per_byte:
        return (
            "Streaming (init -> update -> finalize); update takes one",
            "message byte per call, in message order:",
        )
    return (
        "Streaming (init -> update -> finalize); update may be called any",
        "number of times over successive chunks of the message:",
    )


#: Renders a header code block: ``(code lines, kind)`` to body lines, where
#: ``kind`` is ``"example"`` (the streaming loop) or ``"command"``.
CodeBlock = Callable[[Sequence[str], str], list[str]]


def _block_header_body(
    meta: AlgoMeta, usage: UsageExample, *, summary: str, code: CodeBlock
) -> list[str]:
    """The file overview as paragraphs and code blocks (pre-render).

    For doc tools that read the header as markup (godoc, rustdoc): every
    paragraph is separated by a blank line and every code block is marked
    the tool's way by ``code``, where the plain overview indents code and
    continuation lines straight after a paragraph.  ``summary`` is the
    first line.
    """
    body = [
        summary,
        "",
        f"Parameters: {_param_summary(meta)}.",
        "",
        f'check: {usage.oneshot} over "123456789" == {_hex(meta.check, meta.width)}',
        "",
        *_streaming_lead(usage),
        "",
        *code(usage.streaming, "example"),
        "",
        f"One-shot: {usage.oneshot}",
        "",
        *_verify_lines(usage, "Verify: "),
    ]
    for caveat in usage.caveats:
        body += ["", caveat]
    body += ["", _generated_by_line(meta)]
    if meta.provenance is not None:
        body += [
            "",
            f"Reproduce with crcglot {meta.provenance.version}:",
            "",
            *code([meta.provenance.command], "command"),
        ]
    return body


def _block_bundle_body(
    summary: str,
    members: Sequence[tuple[str, str]],
    prov: ProvInfo,
    *,
    code: CodeBlock,
) -> list[str]:
    """A bundle's header as paragraphs, a list and a code block (pre-render)."""
    return [
        summary,
        "",
        *(f"  - {name} -- {desc}" for name, desc in members),
        "",
        *_BUNDLE_POINTER,
        "",
        f"Reproduce with crcglot {prov.version}:",
        "",
        *code([prov.command], "command"),
    ]


def _header_body(meta: AlgoMeta, usage: UsageExample) -> list[str]:
    """Assemble the file-header text (pre-render) -- the standard structure
    shared by every language and style."""
    params = _param_summary(meta)
    body = [
        f"{meta.name} -- {meta.desc}",
        f"Parameters: {params}.",
        f'check: {usage.oneshot} over "123456789" == {_hex(meta.check, meta.width)}',
        "",
        *_streaming_lead(usage),
        "",
    ]
    body += ["    " + ln for ln in usage.streaming]
    body += [
        "",
        f"One-shot: {usage.oneshot}",
        *_verify_lines(usage, "Verify:   ", " " * 10),
    ]
    for caveat in usage.caveats:
        body += ["", caveat]
    body += [
        "",
        _generated_by_line(meta),
    ]
    if meta.provenance is not None:
        body += _prov_block_lines(meta.provenance)
    return body


def _code_lines(
    example: tuple[str, ...], fence: tuple[str, str] | None = None
) -> list[str]:
    """An example's code, fenced when given a fence, else indented 4 spaces."""
    if fence is not None:
        return [fence[0], *example, fence[1]]
    return ["    " + ln if ln else "" for ln in example]


def _block_body(block: DocBlock, fence: tuple[str, str] | None = None) -> list[str]:
    """Assemble a function doc block's text (pre-render), plain style.

    ``fence`` wraps the example for doc tools that run indented code (see
    :attr:`_Syntax.code_fence`); without one the example is indented.
    """
    body = [block.summary]
    if block.params:
        body.append("")
        for p in block.params:
            body.append(f"{p.name}: {p.text}")
    if block.returns:
        body.append("")
        body.append(f"Returns {block.returns}")
    for note in block.notes:
        body.append("")
        body.append(note)
    if block.example:
        body += ["", "Example:", "", *_code_lines(block.example, fence)]
    return body


def _tagged_block_body(
    block: DocBlock,
    *,
    param_sep: str,
    returns_tag: str,
    pre_example: bool,
) -> list[str]:
    """A ``/** ... */`` doc body using ``@param`` / ``@return`` block tags.

    ``param_sep`` joins a parameter's name and description (JavaDoc uses a
    space, TSDoc a `` - `` hyphen); ``returns_tag`` is ``return`` (JavaDoc) or
    ``returns`` (JSDoc).  Free-form notes precede the block tags, as the
    JavaDoc/JSDoc convention puts the description before the ``@`` tags.
    ``pre_example`` puts the example in that description as JavaDoc's
    ``<pre>{@code ...}</pre>``; JSDoc passes False and appends an
    ``@example`` tag instead.
    """
    body = [block.summary]
    for note in block.notes:
        body += ["", note]
    if pre_example and block.example:
        body += ["", "<pre>{@code", *block.example, "}</pre>"]
    if block.params:
        body.append("")
        for p in block.params:
            body.append(f"@param {p.name}{param_sep}{p.text}")
    if block.returns:
        body.append(f"@{returns_tag} {block.returns}")
    return body


# ── the style base + `plain` ─────────────────────────────────────────────────


class CommentStyle:
    """Base + `plain` rendering.  Subclasses override to inject doc-tool markup.

    Each concrete style is **self-describing**: it declares its own ``name``
    and the ``languages`` it renders correctly for.  The registry derives the
    whole (language, style) compatibility matrix from these, so no higher-level
    code (CLI, MCP) has to hardcode which styles fit which language.
    """

    #: Style code, e.g. ``"doxygen"`` -- the machine-readable name passed to
    #: the generator / CLI / MCP.  Set on each concrete subclass.
    name: str = ""
    #: Human-readable label for a UI dropdown, e.g. ``"Doxygen"``.
    label: str = ""
    #: One-line human description for UI tooltips / help text.
    description: str = ""
    #: Languages this style renders correctly for.  Set on each subclass.
    languages: frozenset[str] = frozenset()
    #: True for styles a reStructuredText tool reads (Python's doc styles),
    #: whose headers need ``::`` literal blocks rather than bare indentation.
    rst: bool = False

    def __init__(self, language: str) -> None:
        self.language = language
        self.syntax = _PLAIN_SYNTAX[language]

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        """Render the top-of-file overview + usage example."""
        syntax = self.syntax
        if syntax.kind == "line" and syntax.header_prefix:
            syntax = replace(syntax, prefix=syntax.header_prefix)
        return _render(syntax, _header_body(meta, usage), indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        """Render a function's doc comment at ``indent`` spaces."""
        return _render(self.syntax, _block_body(block, self.syntax.code_fence), indent)

    def type_doc(self, summary: str) -> list[str]:
        """Render the doc comment for the class that holds a CRC's functions.

        Only C# needs one apart from the file header: its ``using`` directive
        sits between the header and the class, and a build with
        ``GenerateDocumentationFile`` wants an XML doc on every public type
        (CS1591).  Java's header already sits on its class, and the other
        targets have no class, so the default is no comment.
        """
        del summary
        return []

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        """Render the one header of a multi-CRC file, as the file's doc."""
        syntax = self.syntax
        if syntax.kind == "line" and syntax.header_prefix:
            syntax = replace(syntax, prefix=syntax.header_prefix)
        body = _bundle_body(title, members, prov, literal=self.rst)
        return _render(syntax, body, indent=0)

    def as_bundle_member(self) -> CommentStyle:
        """This style for one CRC inside a bundle: its header is a banner."""
        return _BundleMemberStyle(self)


class _BundleMemberStyle(CommentStyle):
    """A style whose file header is demoted to a plain section banner.

    A bundle carries one header for the whole file (its members and one
    reproduce block).  Each member's own header becomes an ordinary comment
    above its functions, without a reproduce block, so doc tools do not merge
    the members into the file's description or keep only one of them (Fable
    2026-12-10 generated-comments review, Findings 3 and 7).  Function docs
    render in the member's own style.
    """

    def __init__(self, inner: CommentStyle) -> None:
        super().__init__(inner.language)
        self._inner = inner

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        body = _header_body(replace(meta, provenance=None), usage)
        return _render(_section_syntax(self.language), body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return self._inner.doc_block(block, indent)

    def type_doc(self, summary: str) -> list[str]:
        return self._inner.type_doc(summary)


class PlainStyle(CommentStyle):
    """Human-readable comments in the native syntax, no doc-tool markup."""

    name = "plain"
    label = "Plain"
    description = "Human-readable comments in the language's native syntax"
    languages = frozenset(_PLAIN_SYNTAX)  # every language
