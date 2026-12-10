"""Standard JavaDoc ``/** ... @param ... @return ... */``.  Java-only.

A member of the JavaDoc ``/** ... */`` family.  Unlike doxygen it carries no
``@brief`` / ``@file`` -- the summary IS the first sentence -- via the shared
:func:`_tagged_block_body` helper.
"""

from __future__ import annotations

from collections.abc import Sequence

from crcglot._helpers import _hex

from .base import (
    _BLOCKDOC_SYNTAX,
    _BUNDLE_POINTER,
    _bundle_title,
    CommentStyle,
    _generated_by_line,
    _param_summary,
    _render,
    _tagged_block_body,
    _xml_escape,
)
from .model import AlgoMeta, DocBlock, ProvInfo, UsageExample


def _javadoc_prov_lines(prov: ProvInfo) -> list[str]:
    return [
        f"<p>Reproduce with crcglot {prov.version}:",
        "<pre>",
        _xml_escape(prov.command),
        "</pre>",
    ]


def _javadoc_header_body(meta: AlgoMeta, usage: UsageExample) -> list[str]:
    """The class doc as javadoc HTML: ``<p>`` paragraphs, code in ``<pre>``.

    javadoc ignores line breaks and blank lines, so the plain overview
    rendered as one run-on paragraph in which the example's trailing ``//``
    comment seemed to swallow the loop (Fable 2026-12-10 generated-comments
    review, Finding 9).  The first sentence stays the bare name and
    description, which javadoc takes as the class summary.
    """
    check = _hex(meta.check, meta.width)
    body = [
        _xml_escape(f"{meta.name} -- {meta.desc}"),
        "",
        f"<p>Parameters: {_param_summary(meta)}.",
        f'check: {usage.oneshot} over "123456789" == {check}',
        "",
        "<p>Streaming (init -> update -> finalize); update may be called any",
        "number of times over successive chunks of the message:",
        "<pre>{@code",
        *usage.streaming,
        "}</pre>",
        "",
        f"<p>One-shot: {usage.oneshot}",
        "",
        f"<p>Verify: {usage.selftest} {usage.selftest_returns}; run it once on",
        "your toolchain to catch a compiler / endianness mismatch.",
    ]
    for caveat in usage.caveats:
        body += ["", f"<p>{_xml_escape(caveat)}"]
    body += ["", f"<p>{_xml_escape(_generated_by_line(meta))}"]
    if meta.provenance is not None:
        body += ["", *_javadoc_prov_lines(meta.provenance)]
    return body


class JavadocStyle(CommentStyle):
    """Standard JavaDoc ``/** ... @param ... @return ... */``.  Java-only."""

    name = "javadoc"
    label = "Javadoc"
    description = "JavaDoc /** @param @return */ comments"
    languages = frozenset({"java"})

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        return _render(_BLOCKDOC_SYNTAX, _javadoc_header_body(meta, usage), indent=0)

    def bundle_header(
        self, title: str, members: Sequence[tuple[str, str]], prov: ProvInfo
    ) -> list[str]:
        body = [
            _bundle_title(title, len(members)),
            "",
            "<ul>",
            *(f"<li>{_xml_escape(f'{name} -- {desc}')}</li>" for name, desc in members),
            "</ul>",
            "",
            f"<p>{_BUNDLE_POINTER[0]}",
            *_BUNDLE_POINTER[1:],
            "",
            *_javadoc_prov_lines(prov),
        ]
        return _render(_BLOCKDOC_SYNTAX, body, indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        body = _tagged_block_body(
            block, param_sep=" ", returns_tag="return", pre_example=True
        )
        return _render(_BLOCKDOC_SYNTAX, body, indent)
