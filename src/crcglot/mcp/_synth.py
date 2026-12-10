"""Synthesize MCP tool callables from the verb manifest.

The mcp 2.0 ``MCPServer.add_tool`` builds a tool's ``inputSchema`` by
introspecting the registered callable's signature.  Rather than keep
twelve hand-written wrapper functions whose parameter lists duplicate
:data:`crcglot.VERBS` (the 1.x shape, held together by a drift test),
this module builds each callable *from* the manifest: the
:class:`~crcglot.verbs.ParamSpec` rows become ``inspect.Parameter``
entries with annotations mapped from the manifest's closed type
vocabulary, choices become ``Literal[...]`` enums, and the body is a
one-line dispatch to the matching ``crcglot._invoke._verb_*``
implementation.

The wire schema is therefore derived from the manifest by
construction; ``tests/goldens/mcp_wire.json`` (captured from the last
mcp 1.x build) pins the derivation to the previously shipped shapes so
the port provably did not move the wire.
"""

from __future__ import annotations

import inspect
from typing import Annotated, Any, Callable, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidatorFunctionWrapHandler, WithJsonSchema, WrapValidator

from crcglot import _invoke
from crcglot.exceptions import CrcglotError
from crcglot.verbs import VERBS, ParamSpec

#: Verbs whose implementation takes a ``surface=`` keyword for the
#: where-to-look-next hint in error messages ("crc_list" on this surface,
#: ``crcglot.ALGORITHMS`` on the Python surface).
_SURFACE_VERBS = frozenset(
    {"info", "vectors", "verify", "compute", "compute_many", "encode", "generate"}
)

#: The manifest's closed type vocabulary -> Python annotation.
_TYPE_MAP: dict[str, Any] = {
    "string": str,
    "integer": int,
    "boolean": bool,
    "object": dict[str, Any],
    "array[string]": list[str],
    "string | array[string]": str | list[str],
}


def _str_or_none(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    """Let ``None`` through; validate anything else as a ``str``."""
    return None if value is None else handler(value)


#: An optional text parameter, annotated as exactly ``str``.  The SDK
#: JSON-parses any string argument whose annotation is not exactly ``str``
#: (meant for list / object parameters a client sends as JSON text), so as
#: ``str | None`` a ``packet_text`` of ``{"crc":"1352"}`` arrived as a dict
#: and failed validation, and a ``data_text`` of ``[1,2,3]``, ``true`` or
#: ``null`` was turned into a list, a bool or None before crcglot saw it.
#: Re-serializing a parsed value cannot recover the text, since its exact
#: bytes are what the CRC covers (Fable 2026-12-10, text review Finding 3).
#: The validator keeps ``null`` legal and the schema override keeps the wire
#: shape ``anyOf: [string, null]``.
_OPTIONAL_TEXT: Any = Annotated[
    str,
    WrapValidator(_str_or_none),
    WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]}),
]


def _annotation(p: ParamSpec) -> Any:
    """Map one ParamSpec to the annotation the schema builder should see.

    Choices become a ``Literal`` enum (the manifest only puts choices on
    string parameters).  A parameter that is optional *and* defaults to
    ``None`` gets ``| None`` so the schema allows null, matching the
    1.x wire shape (``anyOf: [<type>, null]``).
    """
    if p.choices:
        # Runtime-constructed Literal: inherently untypeable (checkers
        # require literal arguments), deliberate here -- the enum comes
        # from the manifest at import time.
        base: Any = Literal[tuple(c.name for c in p.choices)]  # type: ignore[valid-type]  # ty: ignore[invalid-type-form]
    else:
        base = _TYPE_MAP[p.type]
    if not p.required and p.default is None:
        return _OPTIONAL_TEXT if base is str else base | None
    return base


def synthesize_tool(verb: str) -> Callable[..., dict[str, Any]]:
    """Build the callable for ``verb`` from its manifest entry.

    The returned function carries a synthesized ``__signature__`` and
    ``__annotations__`` (what ``add_tool`` introspects) and dispatches
    to ``_invoke._verb_<verb>``, adding ``surface="mcp"`` where the
    implementation offers the hint.

    Args:
        verb: A key of :data:`crcglot.VERBS`.

    Returns:
        A keyword-only callable returning the verb's wire dict.
    """
    spec = VERBS[verb]
    impl = getattr(_invoke, f"_verb_{verb}")
    pass_surface = verb in _SURFACE_VERBS

    params = []
    annotations: dict[str, Any] = {}
    for p in spec.params:
        ann = _annotation(p)
        default = inspect.Parameter.empty if p.required else p.default
        params.append(
            inspect.Parameter(
                p.name,
                inspect.Parameter.KEYWORD_ONLY,
                annotation=ann,
                default=default,
            )
        )
        annotations[p.name] = ann

    def tool_fn(**kwargs: Any) -> dict[str, Any]:
        if pass_surface:
            kwargs["surface"] = "mcp"
        try:
            return impl(**kwargs)
        except (CrcglotError, ValueError, TypeError) as exc:
            # Since mcp 2.1 the model sees only "Error executing tool <name>"
            # for any exception except the SDK's own ToolError; the detail
            # goes to the server log.  crcglot's input errors are written for
            # the caller to act on (the value echoed, the valid options, a
            # suggestion), so they are re-raised as the anticipated-failure
            # type and arrive as ``is_error=True`` with the message in the
            # content.  Anything else is a crash and keeps the SDK's handling.
            raise ToolError(str(exc)) from exc

    tool_fn.__name__ = spec.mcp_tool
    tool_fn.__qualname__ = spec.mcp_tool
    tool_fn.__doc__ = spec.summary
    tool_fn.__signature__ = inspect.Signature(  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
        params, return_annotation=dict[str, Any]
    )
    annotations["return"] = dict[str, Any]
    tool_fn.__annotations__ = annotations
    return tool_fn
