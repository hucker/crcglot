"""godoc ``//`` docs that open with the declared identifier.  Go-only.

The defining idiom is Go's convention that a doc comment opens with the
name it documents ("Name does X").  The file header is the package's doc
comment ("Package crc ..."), written the way gofmt writes doc comments: a
blank line before each code block, code indented by a tab, lists as
``  - item``.
"""

from __future__ import annotations

from collections.abc import Sequence

from .base import (
    CommentStyle,
    _block_body,
    _block_bundle_body,
    _block_header_body,
    _bundle_title,
    _render,
)
from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample

#: The package clause the Go generator writes (``package crc``).
_PACKAGE = "crc"


def _go_code(lines: Sequence[str], kind: str) -> list[str]:
    """A doc-comment code block: each line indented by one tab."""
    del kind
    return ["\t" + ln if ln else "" for ln in lines]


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
    # go doc reflows consecutive "name: text" lines into one paragraph, so
    # the parameters are a list (Fable 2026-12-10 generated-comments review,
    # Finding 11), and the example is a tab-indented code block.
    params = {f"{p.name}: {p.text}" for p in block.params}
    example = {"    " + ln for ln in block.example if ln}
    return [
        f"  - {ln}" if ln in params else "\t" + ln[4:] if ln in example else ln
        for ln in body
    ]


class GodocStyle(CommentStyle):
    """godoc ``//`` docs that open with the declared identifier.  Go-only."""

    name = "godoc"
    label = "Godoc"
    description = "godoc // comments that open with the identifier"
    languages = frozenset({"go"})

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        """The package doc comment; the generator puts it on ``package crc``.

        As a plain ``//`` banner set apart by a blank line it documented
        nothing, so ``go doc`` showed no check value or streaming overview
        (Fable 2026-12-10 generated-comments review, Finding 11).
        """
        summary = f"Package {_PACKAGE} implements {meta.name} ({meta.desc})."
        body = _block_header_body(meta, usage, summary=summary, code=_go_code)
        return _render(self.syntax, body, indent=0)

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        del title
        count = _bundle_title(_PACKAGE, len(members)).partition(" -- ")[2]
        summary = f"Package {_PACKAGE} implements {count.rstrip('.')}:"
        body = _block_bundle_body(summary, members, prov, code=_go_code)
        return _render(self.syntax, body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _godoc_block_body(block), indent)
