"""reStructuredText / Sphinx field-list Python docstrings (``:param:``).

Python-only.  The native Sphinx field-list convention (``:param:`` /
``:returns:``), common in Sphinx-documented codebases.  The module header is
the shared reStructuredText overview (literal blocks, no bare indentation).
"""

from __future__ import annotations

from .base import (
    _EXAMPLE_LEAD,
    CommentStyle,
    _code_lines,
    _render,
    _rst_header_body,
)
from .model import AlgoMeta, DocBlock, UsageExample


def _rest_block_body(block: DocBlock) -> list[str]:
    """A function docstring as reST field lists (``:param:`` / ``:returns:``)."""
    body = [block.summary]
    if block.params or block.returns:
        body.append("")
    for p in block.params:
        body.append(f":param {p.name}: {p.text}")
    if block.returns:
        body.append(f":returns: {block.returns}")
    for note in block.notes:
        body += ["", ".. note::", f"   {note}"]
    if block.example:
        body += ["", f"{_EXAMPLE_LEAD}::", "", *_code_lines(block.example)]
    return body


class RestStyle(CommentStyle):
    """reStructuredText / Sphinx field-list docstrings.  Python-only."""

    name = "rest"
    label = "reStructuredText"
    description = "Sphinx field-list docstrings (:param: / :returns:)"
    languages = frozenset({"python"})
    rst = True

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        return _render(self.syntax, _rst_header_body(meta, usage), indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _rest_block_body(block), indent)
