"""What the published package declares and carries.

The build declaration in ``setup.py`` (what an install from the sdist may
do) is read as source (``ast``), never run, since running it builds.  The
README is checked as the PyPI project description it becomes.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

SETUP_PY = Path(__file__).resolve().parent.parent / "setup.py"


class TestExtensionIsOptional:
    """The C accelerator is optional in every build mode.

    Where no wheel matches and the sdist cannot compile ``crcglot._c`` (no C
    compiler, or a compile error), the install goes on with the pure-Python
    engine.  A required extension failed the whole install on such a machine,
    and with it the install of every package depending on crcglot.  The
    published wheels cannot lose the accelerator this way: cibuildwheel's test
    command fails any wheel whose ``backend()`` is not ``"c"``.  Probed in WSL
    by building the sdist on GIL 3.14 with ``CC=false``: the build failed
    before, and now installs with ``backend() == "python"``.
    """

    def test_setup_marks_the_extension_optional_in_every_mode(self):
        # Arrange
        tree = ast.parse(SETUP_PY.read_text(encoding="utf-8"))
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "Extension"
        ]

        # Act
        actual = [
            ast.unparse(keyword.value)
            for call in calls
            for keyword in call.keywords
            if keyword.arg == "optional"
        ]

        # Assert -- a literal, so no build mode can make it required again
        expected = ["True"]
        assert actual == expected, (
            f"setup.py's one Extension must say optional=True as a literal; "
            f"found {actual} across {len(calls)} Extension call(s)"
        )


README = SETUP_PY.parent / "README.md"

#: A Markdown link or image target that is neither absolute nor an in-page anchor.
_RELATIVE_TARGET = re.compile(r"\]\((?!https?:|#|mailto:)([^)\s]+)\)")


class TestReadmeAsPypiDescription:
    """The README's links work on PyPI, which renders it but hosts no other file.

    Regression for Finding 17 of the Fable 2026-12-10 text review
    (docs/verification/2026-12-10-fable-text.md): the 0.33.4 description
    carried relative targets (``docs/MCP.md``, ``EXAMPLES.md``, ``llms.txt``)
    that resolve on GitHub and nowhere on PyPI.
    """

    def test_every_link_target_is_absolute(self):
        # Act
        relative = _RELATIVE_TARGET.findall(README.read_text(encoding="utf-8"))

        # Assert
        assert relative == [], f"README links PyPI cannot follow: {relative}"
