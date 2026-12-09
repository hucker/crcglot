"""The build declaration in ``setup.py``: what an install from the sdist may do.

``setup.py`` is read as source (``ast``), never run, since running it builds.
"""

from __future__ import annotations

import ast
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
