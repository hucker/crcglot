"""godoc ``//`` docs that open with the declared identifier.  Go-only.

Overrides only ``doc_block``; the file header is identical to plain (go's
``//`` banner).  The defining idiom is Go's convention that a doc comment
opens with the name it documents ("Name does X").
"""

from __future__ import annotations

from .base import CommentStyle, _block_body, _render
from .model import DocBlock


def _godoc_block_body(block: DocBlock) -> list[str]:
    """A function doc in godoc style: opens with the identifier, then prose.

    Reuses the plain body and rewrites the summary line to ``<name> <verb>s...``
    -- Go's ``golint`` convention ("comment should be of the form 'Name ...'").
    The third-person :attr:`DocBlock.predicate` supplies the verb; a block
    without one keeps its summary as written rather than gaining a name that
    would leave it ungrammatical ("Crc32Init return ...").
    """
    body = list(_block_body(block))
    if block.symbol and block.predicate and body:
        body[0] = f"{block.symbol} {block.predicate}"
    return body


class GodocStyle(CommentStyle):
    """godoc ``//`` docs that open with the declared identifier.  Go-only."""

    name = "godoc"
    label = "Godoc"
    description = "godoc // comments that open with the identifier"
    languages = frozenset({"go"})

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _godoc_block_body(block), indent)
