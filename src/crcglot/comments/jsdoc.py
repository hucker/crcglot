"""TSDoc-flavored JSDoc ``/** ... @param x - ... @returns ... */``.

TypeScript-only.  The other JavaDoc-family member: omits ``{type}``
annotations -- the signature already carries the types -- and uses the TSDoc
`` - `` parameter separator and ``@returns`` tag, via the shared
:func:`_tagged_block_body` helper.
"""

from __future__ import annotations

from collections.abc import Sequence

from .base import (
    _BLOCKDOC_SYNTAX,
    _bundle_body,
    CommentStyle,
    _header_body,
    _render,
    _tagged_block_body,
)
from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample


class JsdocStyle(CommentStyle):
    """TSDoc-flavored JSDoc ``/** ... @param x - ... @returns ... */``.

    TypeScript-only.  Omits ``{type}`` annotations -- the signature already
    carries the types -- and uses the TSDoc `` - `` parameter separator.
    """

    name = "jsdoc"
    label = "JSDoc"
    description = "TSDoc /** @param x - ... @returns */ comments"
    languages = frozenset({"typescript"})

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        return _render(_BLOCKDOC_SYNTAX, _header_body(meta, usage), indent=0)

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        body = _bundle_body(title, members, prov)
        return _render(_BLOCKDOC_SYNTAX, body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        body = _tagged_block_body(
            block, param_sep=" - ", returns_tag="returns", pre_example=False
        )
        if block.example:
            # TSDoc's @example block tag, its code fenced as TSDoc recommends.
            body += ["@example", "```ts", *block.example, "```"]
        return _render(_BLOCKDOC_SYNTAX, body, indent)
