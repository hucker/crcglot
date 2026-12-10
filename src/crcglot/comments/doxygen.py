"""Doxygen ``/** @brief @param @return */`` markup for C / C# / Java.

Demonstrates the seam: DoxygenStyle overrides only the two hook methods,
consuming the same structured :class:`AlgoMeta` / :class:`DocBlock` the
generators already build -- no generator changes.
"""

from __future__ import annotations

from collections.abc import Sequence

from crcglot._helpers import _hex

from .base import (
    _BLOCKDOC_SYNTAX,
    _BUNDLE_POINTER,
    _bundle_title,
    CommentStyle,
    _code_lines,
    _generated_by_line,
    _param_summary,
    _render,
    _Syntax,
    _xml_escape,
)
from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample

#: Doxygen's Qt-style block.  C#'s compiler reads every ``/**`` comment as an
#: XML doc and warns CS1587 for one that documents no declaration (a file
#: block); doxygen reads ``/*!`` the same as ``/**`` and the compiler ignores it.
_QT_BLOCKDOC_SYNTAX = _Syntax("block", open="/*!")


def _doxy_prov_lines(prov: ProvInfo) -> list[str]:
    """The reproduce block as its own paragraph, the command a code block.

    Without the paragraph break and the code block doxygen ran the lead and
    the command into the note above them as one sentence (Fable 2026-12-10
    generated-comments review, Finding 9).  ``{.unparsed}`` keeps doxygen
    from highlighting a shell command as the file's language; ``@verbatim``
    would also keep each line's leading ``*``.
    """
    return [
        f"Reproduce with crcglot {prov.version}:",
        "@code{.unparsed}",
        f"    {prov.command}",
        "@endcode",
    ]


def _doxy_block_body(block: DocBlock) -> list[str]:
    """A function doc block in Doxygen tags (``@brief`` / ``@param`` / ...)."""
    body = [f"@brief {block.summary}"]
    if block.params:
        body.append("")
        for p in block.params:
            body.append(f"@param {p.name} {p.text}")
    if block.returns:
        body.append(f"@return {block.returns}")
    for note in block.notes:
        body.append(f"@note {note}")
    if block.example:
        body += ["", "@par Example", "@code"]
        body += _code_lines(block.example)
        body.append("@endcode")
    return body


def _doxy_header_body(
    meta: AlgoMeta, usage: UsageExample, *, file_block: bool
) -> list[str]:
    """The file overview in Doxygen tags, with an ``@code`` example.

    ``file_block`` makes it an ``@file`` block; without it the block documents
    the declaration that follows it (Java's class).
    """
    body = [
        *(["@file"] if file_block else []),
        f"@brief {meta.name} -- {meta.desc}",
        "",
        f"Parameters: {_param_summary(meta)}.",
        f'check: {usage.oneshot} over "123456789" == {_hex(meta.check, meta.width)}',
        "",
        "Streaming -- call init, then update over each chunk, then finalize:",
        "@code",
    ]
    body += ["    " + ln for ln in usage.streaming]
    body += [
        "@endcode",
        "",
        f"One-shot: {usage.oneshot}",
        f"@note Verify with {usage.selftest} ({usage.selftest_returns}); run it "
        "once on your toolchain to catch a compiler / endianness mismatch.",
    ]
    for caveat in usage.caveats:
        body += ["", f"@note {caveat}"]
    body += [
        "",
        f"@note {_generated_by_line(meta)}",
    ]
    if meta.provenance is not None:
        body += ["", *_doxy_prov_lines(meta.provenance)]
    return body


class DoxygenStyle(CommentStyle):
    """Doxygen ``/** @brief ... @param ... */`` markup for C, C# and Java.

    The structured inputs are the ones :class:`PlainStyle` renders.  The file
    block differs by language: an ``@file`` block in C, the same as doxygen's
    ``/*!`` block in C# (the compiler warns on a ``/**`` that documents no
    declaration), and the class doc in Java.
    """

    name = "doxygen"
    label = "Doxygen"
    description = "Doxygen /** @brief @param @return */ markup"
    languages = frozenset({"c", "csharp", "java"})

    @property
    def _file_block(self) -> bool:
        """Java's header sits on its class, so it documents the class (as the
        javadoc style does); an ``@file`` block there left the class
        undocumented ("Compound Crc32 is not documented")."""
        return self.language != "java"

    @property
    def _header_syntax(self) -> _Syntax:
        return _QT_BLOCKDOC_SYNTAX if self.language == "csharp" else _BLOCKDOC_SYNTAX

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        body = _doxy_header_body(meta, usage, file_block=self._file_block)
        return _render(self._header_syntax, body, indent=0)

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        body = [
            *(["@file"] if self._file_block else []),
            f"@brief {_bundle_title(title, len(members))}",
            "",
            *(f"- {name} -- {desc}" for name, desc in members),
            "",
            *_BUNDLE_POINTER,
            "",
            *_doxy_prov_lines(prov),
        ]
        return _render(self._header_syntax, body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(_BLOCKDOC_SYNTAX, _doxy_block_body(block), indent)

    def type_doc(self, summary: str) -> list[str]:
        """C#'s class gets a brief: the ``/*!`` file block cannot document
        it, and the compiler wants an XML doc on the public type (CS1591)."""
        if self.language != "csharp":
            return []
        return [f"/** @brief {_xml_escape(summary)} */"]
