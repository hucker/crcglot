"""Google-style Python docstrings (``Args:`` / ``Returns:`` / ``Note:``).

The docstring convention CLAUDE.md mandates for the project's own code.
Python-only; overrides the two hooks, so ``python.py`` is unchanged.
"""

from __future__ import annotations

from crcglot._helpers import _hex

from .base import (
    _EXAMPLE_LEAD,
    CommentStyle,
    _generated_by_line,
    _param_summary,
    _prov_block_lines,
    _render,
)
from .model import AlgoMeta, DocBlock, UsageExample


def _google_block_body(block: DocBlock) -> list[str]:
    """A function docstring in Google style (``Args:`` / ``Returns:`` / ...)."""
    body = [block.summary]
    if block.params:
        body += ["", "Args:"]
        for p in block.params:
            body.append(f"    {p.name}: {p.text}")
    if block.returns:
        body += ["", "Returns:", f"    {block.returns}"]
    if block.notes:
        body += ["", "Note:"]
        for note in block.notes:
            body.append(f"    {note}")
    if block.example:
        # A literal block, not ``>>>`` lines: the example is not a doctest.
        body += ["", "Example:", f"    {_EXAMPLE_LEAD}::", ""]
        body += ["        " + ln if ln else "" for ln in block.example]
    return body


def _google_header_body(meta: AlgoMeta, usage: UsageExample) -> list[str]:
    """The module overview as a Google-style docstring with an Example section."""
    body = [
        f"{meta.name} -- {meta.desc}",
        "",
        f"Parameters: {_param_summary(meta)}.",
        f'check: {usage.oneshot} over "123456789" == {_hex(meta.check, meta.width)}',
        "",
        "Example:",
        "    Streaming -- call init, then update over each chunk, then finalize::",
        "",
    ]
    body += ["        " + ln for ln in usage.streaming]
    body += ["", f"    One-shot: {usage.oneshot}"]
    notes = [
        f"Verify with {usage.selftest} ({usage.selftest_returns}); run it once "
        "on your interpreter to catch a build / width mismatch.",
    ]
    notes += list(usage.caveats)
    notes.append(_generated_by_line(meta))
    if meta.provenance is not None:
        # A literal block: the command indented straight under the note
        # paragraph was an "Unexpected indentation" error (Fable 2026-12-10
        # generated-comments review, Finding 8).
        notes += ["", *_prov_block_lines(meta.provenance, literal=True)]
    body.append("")
    body.append("Note:")
    for n in notes:
        body.append(f"    {n}" if n else "")
    return body


class GoogleStyle(CommentStyle):
    """Google-style Python docstrings (``Args:`` / ``Returns:`` / ``Note:``).

    Overrides the two hook methods only; the structured inputs are identical
    to :class:`PlainStyle`, so ``python.py`` is unchanged.  Python-only.
    """

    name = "google"
    label = "Google"
    description = "Google-style docstrings (Args / Returns / Note)"
    languages = frozenset({"python"})
    rst = True

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        return _render(self.syntax, _google_header_body(meta, usage), indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _google_block_body(block), indent)
