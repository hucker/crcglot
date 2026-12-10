"""NumPy-style Python docstrings (numpydoc: underlined Parameters / Returns).

Python-only.  The convention ubiquitous in scientific Python (numpy, scipy,
pandas, scikit-learn).  The module header is the shared reStructuredText
overview (literal blocks, no bare indentation).  Per-parameter types are
omitted (the generated signatures already carry them, which is idiomatic
numpydoc when annotations are present); the Returns entry names its type,
because numpydoc reads the first unindented line there as the type.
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


def _section(title: str) -> list[str]:
    """A numpydoc section header underlined with dashes of matching length."""
    return [title, "-" * len(title)]


def _numpy_block_body(block: DocBlock) -> list[str]:
    """A function docstring in NumPy style (underlined Parameters / Returns)."""
    body = [block.summary]
    if block.params:
        body += ["", *_section("Parameters")]
        for p in block.params:
            body.append(p.name)
            body.append(f"    {p.text}")
    if block.returns:
        # numpydoc: the type on its own line, the description indented below.
        # An indented description alone renders as "Return type: <text>".
        body += ["", *_section("Returns"), block.returns_type, f"    {block.returns}"]
    if block.notes:
        body += ["", *_section("Notes"), *block.notes]
    if block.example:
        # A literal block, not ``>>>`` lines: the example is not a doctest.
        body += ["", *_section("Examples"), f"{_EXAMPLE_LEAD}::", ""]
        body += _code_lines(block.example)
    return body


class NumpyStyle(CommentStyle):
    """NumPy-style (numpydoc) Python docstrings.  Python-only."""

    name = "numpy"
    label = "NumPy"
    description = "NumPy (numpydoc) docstrings, underlined Parameters / Returns"
    languages = frozenset({"python"})
    rst = True

    def file_header(self, meta: AlgoMeta, usage: UsageExample) -> list[str]:
        return _render(self.syntax, _rst_header_body(meta, usage), indent=0)

    def doc_block(self, block: DocBlock, indent: int = 0) -> list[str]:
        return _render(self.syntax, _numpy_block_body(block), indent)
