"""rustdoc ``///`` item docs with Markdown sections (``# Arguments`` / ...).

Rust-only.  Items get ``///`` docs; the file header is the module's inner
doc (``//!``), so rustdoc shows it as the module's (or crate's) page.
"""

from __future__ import annotations

from collections.abc import Sequence

from .base import (
    _RUST_IGNORE_FENCE,
    CommentStyle,
    _block_bundle_body,
    _block_header_body,
    _bundle_title,
    _code_lines,
    _render,
    _Syntax,
)
from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample

_INNER_DOC_SYNTAX = _Syntax("line", prefix="//!")


def _rust_code(lines: Sequence[str], kind: str) -> list[str]:
    """A fenced block rustdoc renders but never compiles as a doctest.

    The example names the caller's ``chunks`` and the command is shell, so
    either would fail ``cargo test`` as a doctest.
    """
    fence = "```ignore" if kind == "example" else "```text"
    return [fence, *lines, "```"]


def _rustdoc_block_body(block: DocBlock) -> list[str]:
    """A function doc in rustdoc Markdown (``# Arguments`` / ``# Returns``).

    Notes go between the summary and the first section: rustdoc renders
    everything after a ``# Returns`` heading as part of that section.
    """
    body = [block.summary]
    for note in block.notes:
        body += ["", note]
    if block.params:
        body += ["", "# Arguments", ""]
        for p in block.params:
            body.append(f"* `{p.name}` - {p.text}")
    if block.returns:
        ret = block.returns[0].upper() + block.returns[1:]
        body += ["", "# Returns", "", ret]
    if block.example:
        body += ["", "# Examples", "", *_code_lines(block.example, _RUST_IGNORE_FENCE)]
    return body


class RustdocStyle(CommentStyle):
    """rustdoc ``//!`` module and ``///`` item docs with Markdown sections.

    Rust-only.  The ``//!`` header makes the file a module's own source
    (``mod crc32;``): ``include!`` and pasting below other items reject it.
    """

    name = "rustdoc"
    label = "Rustdoc"
    description = "rustdoc //! module and /// item docs with Markdown (# Arguments)"
    languages = frozenset({"rust"})

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        """The module's ``//!`` doc.

        As a plain ``//`` banner it documented nothing, so rustdoc showed no
        check value or streaming overview (Fable 2026-12-10
        generated-comments review, Finding 11).
        """
        summary = f"{meta.name} -- {meta.desc}"
        body = _block_header_body(meta, usage, summary=summary, code=_rust_code)
        return _render(_INNER_DOC_SYNTAX, body, indent=0)

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        summary = _bundle_title(title, len(members))
        body = _block_bundle_body(summary, members, prov, code=_rust_code)
        return _render(_INNER_DOC_SYNTAX, body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _rustdoc_block_body(block), indent)
