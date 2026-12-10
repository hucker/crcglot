"""C# CRC generator.

Emits a complete ``.cs`` file declaring a ``public static class``
containing five methods:

  - ``<fname>_init()`` -- return the starting state
  - ``<fname>_update(state, data)`` -- feed bytes, return new state
  - ``<fname>_finalize(state)`` -- apply output reflection + xorout
  - ``<fname>(data)`` -- one-shot wrapper (init + update + finalize)
  - ``<fname>_self_test()`` -- True iff the algorithm reproduces its
    independent reference values

The streaming primitives let callers compute a CRC over data that
arrives in chunks (file streams, network buffers, log shards) without
buffering everything.  The one-shot wrapper preserves the simple API
for the common case.  ``_self_test()`` lets a downstream caller
verify the implementation works on their .NET runtime before trusting
its output -- callable from xUnit / NUnit / MSTest, a startup
self-check, or anywhere.

C# integer specifics handled here:

* ``byte ^ byte`` evaluates to ``int``, so direct assignment to a
  narrower type requires an explicit cast.  The generator emits
  ``(byte)(...)`` / ``(ushort)(...)`` wrappers where the destination is
  narrower than ``int``.  Compound assignment (``crc ^= b``) implicitly
  casts back, so we use compound ops wherever possible.
* Hex literals exceeding ``int.MaxValue`` need ``u`` (uint) or ``UL``
  (ulong) suffixes; the per-width hex helper adds them.

Class name defaults to the PascalCase'd function name so multiple
generated files coexist in the same project without collision.  The
file emits ``using System;`` to keep boilerplate minimal -- the only
.NET BCL surface needed beyond the language primitives.

Verified at build time by ``tests.test_csharp_gen.TestGenerateCSharp``
(structural) and ``TestGeneratedCSharpExecutes`` (compile + run via
``dotnet script`` or ``dotnet run``; slow-marked).
"""

# ruff: noqa: F541  - f-strings without placeholders used for code alignment

from __future__ import annotations

from typing import Literal

from crcglot._helpers import (
    _build_slice8_tables,
    _build_table,
    _func_name,
    _join_naming,
    _variant_to_flags,
    resolve_variant,
)
from crcglot._vectors import goldens_for
from crcglot.catalogue import (
    ALGORITHMS,
    AlgorithmInfo,
    _reflect,
    unknown_algorithm_error,
)
from crcglot.comments import (
    AlgoMeta,
    DocParam,
    UsageExample,
    build_prov,
    comment_style_for,
    standard_doc_blocks,
)


def _cs_hex(value: int, width: int) -> str:
    """Format an integer as a C# hex literal with the right type suffix.

    Width 8 / 16 fit in ``int`` without a suffix; width 32 uses ``u``
    (uint), width 64 uses ``UL`` (ulong).  Without the suffix, the
    compiler infers ``int`` and rejects values above ``int.MaxValue``.
    """
    hex_w = (width + 3) // 4
    body = f"0x{value:0{hex_w}X}"
    if width <= 16:
        return body
    if width <= 32:
        return f"{body}u"
    return f"{body}UL"


def _cs_type(width: int) -> str:
    """Pick the C# unsigned integer type for the algorithm width."""
    if width <= 8:
        return "byte"
    if width <= 16:
        return "ushort"
    if width <= 32:
        return "uint"
    return "ulong"


def _cs_pascal_class(fname: str) -> str:
    """Derive a PascalCase class name from a snake_case function name.

    ``crc16_modbus`` -> ``Crc16Modbus``; ``crc32`` -> ``Crc32``.
    Used as the default container class so multiple generated files
    don't collide on a generic name like ``Crc``.
    """
    parts = fname.split("_")
    return "".join(p[:1].upper() + p[1:] for p in parts if p)


# C# wraps each algorithm in its own PascalCase class (`_cs_pascal_class`),
# so the class already namespaces the methods; prefixing every method with
# the algorithm name only stutters (`Crc32.Crc32Init`).  Worse, the bare
# one-shot would be the PascalCase base, which equals the class name -- C#
# rejects a member named like its enclosing type (CS0542), so that output
# would not compile.  So C# methods carry the *role* only and the class
# carries the identity: the one-shot is `Compute` (never the class name),
# and a bundle of several algorithms stays unambiguous because each lives
# in its own class (`Crc32.Compute`, `Crc16Xmodem.Compute`).
_CS_ROLE_TOKENS: dict[str, tuple[str, ...]] = {
    "oneshot": ("compute",),
    "init": ("init",),
    "update": ("update",),
    "finalize": ("finalize",),
    "self_test": ("self", "test"),
}


def _cs_method_names(naming: str) -> dict[str, str]:
    """C# method identifiers: role words only, cased per ``naming``.

    The class (`_cs_pascal_class`) namespaces them, so methods do not
    repeat the algorithm name.  ``Compute`` / ``Init`` / ``Update`` /
    ``Finalize`` / ``SelfTest`` under the pascal default; a ``naming``
    override re-cases the same role words.  Independent of the algorithm
    or any ``symbol=`` override (those name the class), so the one-shot
    can never collide with the class name.
    """
    return {
        role: _join_naming(list(tokens), naming)
        for role, tokens in _CS_ROLE_TOKENS.items()
    }


def _cs_cast(width: int, expr: str) -> str:
    """Wrap ``expr`` with an explicit cast to the state's unsigned type.

    Always emitted, not just for byte / ushort.  The reason it's needed
    for ``uint`` / ``ulong`` too: ``byte << 24`` evaluates to ``int``
    (because ``<<`` promotes its left operand), and compound assignment
    ``uint ^= int`` is not auto-cast-back-able (the int -> uint
    conversion is not implicit, and ``^=`` is not a shift operator so
    the compound-assignment shift exception doesn't rescue it).
    Wrapping the rhs with ``(uint)(...)`` is an explicit conversion
    that compiles cleanly.  The cast is redundant when the rhs is
    already of the state's type (e.g. ``(crc << 1) ^ poly`` at uint),
    but C# accepts redundant casts without warning, so it's cheaper
    to always emit than to thread "do I need it here" through every
    call site.
    """
    if width <= 8:
        return f"(byte)({expr})"
    if width <= 16:
        return f"(ushort)({expr})"
    if width <= 32:
        return f"(uint)({expr})"
    return f"(ulong)({expr})"


def _cs_byte_lit(b: int) -> str:
    """C# byte hex literal: ``0xNN``."""
    return f"0x{b:02X}"


def _check_input_bytes_cs() -> str:
    """Emit ``new byte[] { 0x31, 0x32, ... }`` for ASCII ``"123456789"``.

    Avoids pulling in ``System.Text.Encoding`` just to spell the canonical
    reveng check string -- the bytes are constant and self-evidently the
    ASCII digits 1-9.
    """
    return "new byte[] { " + ", ".join(_cs_byte_lit(ord(c)) for c in "123456789") + " }"


def _format_table_csharp(table: list[int], width: int, cstype: str) -> str:
    """Format a lookup table as a C# ``private static readonly`` array."""
    hex_w = (width + 3) // 4
    suffix = "u" if width <= 32 and width > 16 else ("UL" if width > 32 else "")
    lines = [f"    private static readonly {cstype}[] _crcTable = new {cstype}[] {{"]
    for row in range(0, 256, 8):
        vals = ", ".join(
            f"0x{table[i]:0{hex_w}X}{suffix}" for i in range(row, min(row + 8, 256))
        )
        lines.append(f"        {vals},")
    lines.append("    };")
    return "\n".join(lines)


def _format_slice8_tables_csharp(
    tables: list[list[int]],
    width: int,
    cstype: str,
) -> str:
    """Format the 8 slice-by-8 tables as a C# 2D ``private static readonly``
    array.  Uses a multi-dimensional array (``[,]``) rather than a jagged
    array (``[][]``) -- compiles to a single contiguous block, slightly
    faster indexing than chasing pointers through outer-array entries.
    """
    hex_w = (width + 3) // 4
    suffix = "u" if width <= 32 and width > 16 else ("UL" if width > 32 else "")
    lines = [
        f"    private static readonly {cstype}[,] _crcSliceTables = new {cstype}[,] {{",
    ]
    for t_idx, table in enumerate(tables):
        lines.append(f"        {{  // T{t_idx}")
        for row in range(0, 256, 8):
            vals = ", ".join(
                f"0x{table[i]:0{hex_w}X}{suffix}" for i in range(row, min(row + 8, 256))
            )
            lines.append(f"            {vals},")
        lines.append(f"        }},")
    lines.append("    };")
    return "\n".join(lines)


def _update_loop_csharp_slice8(
    w: int,
    refin: bool,
    cstype: str,
) -> list[str]:
    """Emit the per-8-byte slice-by-8 main loop + byte-by-byte tail for C#.

    Variable ``crc`` (of type ``cstype``) is assumed to already hold the
    incoming state.  Walks ``data`` 8 bytes at a time via 8 chained table
    lookups, then falls back to single-byte via T0 for any 1-7 trailing
    bytes.  Only valid for w == 32 or w == 64.

    C# specifics:
    - ``byte << 24`` evaluates to ``int``; the ``uint`` state requires
      an explicit cast.  For w=64, ``byte << 56`` would silently lose
      bits (int shift count masked to 5 bits), so widen ``data[i]`` to
      the state type *before* shifting.
    - Multi-dim array indexing: ``_crcSliceTables[t, byte_value]`` --
      byte_value widens to int implicitly.
    """
    if w == 32:
        if refin:
            return [
                "        int i = 0;",
                "        while (i + 8 <= data.Length) {",
                "            uint b03 = (uint)data[i] | (uint)data[i + 1] << 8"
                " | (uint)data[i + 2] << 16 | (uint)data[i + 3] << 24;",
                "            uint b47 = (uint)data[i + 4] | (uint)data[i + 5] << 8"
                " | (uint)data[i + 6] << 16 | (uint)data[i + 7] << 24;",
                "            uint xored = crc ^ b03;",
                "            crc = _crcSliceTables[7, (byte)xored]"
                " ^ _crcSliceTables[6, (byte)(xored >> 8)]",
                "                ^ _crcSliceTables[5, (byte)(xored >> 16)]"
                " ^ _crcSliceTables[4, (byte)(xored >> 24)]",
                "                ^ _crcSliceTables[3, (byte)b47]"
                " ^ _crcSliceTables[2, (byte)(b47 >> 8)]",
                "                ^ _crcSliceTables[1, (byte)(b47 >> 16)]"
                " ^ _crcSliceTables[0, (byte)(b47 >> 24)];",
                "            i += 8;",
                "        }",
                "        while (i < data.Length) {",
                "            crc = _crcSliceTables[0, (byte)(crc ^ data[i])]"
                " ^ (crc >> 8);",
                "            i++;",
                "        }",
            ]
        return [
            "        int i = 0;",
            "        while (i + 8 <= data.Length) {",
            "            uint b03 = (uint)data[i] << 24 | (uint)data[i + 1] << 16"
            " | (uint)data[i + 2] << 8 | (uint)data[i + 3];",
            "            uint b47 = (uint)data[i + 4] << 24 | (uint)data[i + 5] << 16"
            " | (uint)data[i + 6] << 8 | (uint)data[i + 7];",
            "            uint xored = crc ^ b03;",
            "            crc = _crcSliceTables[7, (byte)(xored >> 24)]"
            " ^ _crcSliceTables[6, (byte)(xored >> 16)]",
            "                ^ _crcSliceTables[5, (byte)(xored >> 8)]"
            " ^ _crcSliceTables[4, (byte)xored]",
            "                ^ _crcSliceTables[3, (byte)(b47 >> 24)]"
            " ^ _crcSliceTables[2, (byte)(b47 >> 16)]",
            "                ^ _crcSliceTables[1, (byte)(b47 >> 8)]"
            " ^ _crcSliceTables[0, (byte)b47];",
            "            i += 8;",
            "        }",
            "        while (i < data.Length) {",
            "            byte top = (byte)(crc >> 24);",
            "            crc = _crcSliceTables[0, (byte)(top ^ data[i])] ^ (crc << 8);",
            "            i++;",
            "        }",
        ]
    # w == 64.  Each byte must be widened to ulong BEFORE shifting --
    # otherwise byte promotes to int, and `int << 56` masks the shift
    # count to 5 bits, silently corrupting the high bytes.
    if refin:
        return [
            "        int i = 0;",
            "        while (i + 8 <= data.Length) {",
            "            ulong b = (ulong)data[i] | (ulong)data[i + 1] << 8"
            " | (ulong)data[i + 2] << 16 | (ulong)data[i + 3] << 24",
            "                | (ulong)data[i + 4] << 32 | (ulong)data[i + 5] << 40"
            " | (ulong)data[i + 6] << 48 | (ulong)data[i + 7] << 56;",
            "            ulong xored = crc ^ b;",
            "            crc = _crcSliceTables[7, (byte)xored]"
            " ^ _crcSliceTables[6, (byte)(xored >> 8)]",
            "                ^ _crcSliceTables[5, (byte)(xored >> 16)]"
            " ^ _crcSliceTables[4, (byte)(xored >> 24)]",
            "                ^ _crcSliceTables[3, (byte)(xored >> 32)]"
            " ^ _crcSliceTables[2, (byte)(xored >> 40)]",
            "                ^ _crcSliceTables[1, (byte)(xored >> 48)]"
            " ^ _crcSliceTables[0, (byte)(xored >> 56)];",
            "            i += 8;",
            "        }",
            "        while (i < data.Length) {",
            "            crc = _crcSliceTables[0, (byte)(crc ^ data[i])] ^ (crc >> 8);",
            "            i++;",
            "        }",
        ]
    return [
        "        int i = 0;",
        "        while (i + 8 <= data.Length) {",
        "            ulong b = (ulong)data[i] << 56 | (ulong)data[i + 1] << 48"
        " | (ulong)data[i + 2] << 40 | (ulong)data[i + 3] << 32",
        "                | (ulong)data[i + 4] << 24 | (ulong)data[i + 5] << 16"
        " | (ulong)data[i + 6] << 8 | (ulong)data[i + 7];",
        "            ulong xored = crc ^ b;",
        "            crc = _crcSliceTables[7, (byte)(xored >> 56)]"
        " ^ _crcSliceTables[6, (byte)(xored >> 48)]",
        "                ^ _crcSliceTables[5, (byte)(xored >> 40)]"
        " ^ _crcSliceTables[4, (byte)(xored >> 32)]",
        "                ^ _crcSliceTables[3, (byte)(xored >> 24)]"
        " ^ _crcSliceTables[2, (byte)(xored >> 16)]",
        "                ^ _crcSliceTables[1, (byte)(xored >> 8)]"
        " ^ _crcSliceTables[0, (byte)xored];",
        "            i += 8;",
        "        }",
        "        while (i < data.Length) {",
        "            byte top = (byte)(crc >> 56);",
        "            crc = _crcSliceTables[0, (byte)(top ^ data[i])] ^ (crc << 8);",
        "            i++;",
        "        }",
    ]


def _update_loop_csharp(
    w: int,
    poly: int,
    refin: bool,
    cstype: str,
    table: bool,
) -> list[str]:
    """Emit the per-byte main-loop lines for the update method."""
    mask = _cs_hex((1 << w) - 1, w)
    if table:
        if w == 8:
            return [
                "        foreach (byte b in data) {",
                "            crc = _crcTable[crc ^ b];",
                "        }",
            ]
        if refin:
            # XOR low byte of crc with input byte -> table index; shift crc right.
            return [
                "        foreach (byte b in data) {",
                f"            crc = {_cs_cast(w, f'_crcTable[(byte)(crc ^ b)] ^ (crc >> 8)')};",
                "        }",
            ]
        return [
            "        foreach (byte b in data) {",
            f"            crc = {_cs_cast(w, f'_crcTable[(byte)((crc >> {w - 8}) ^ b)] ^ (crc << 8) & {mask}')};",
            "        }",
        ]
    if refin:
        ref_poly = _reflect(poly, w)
        return [
            "        foreach (byte b in data) {",
            "            crc ^= b;",
            "            for (int i = 0; i < 8; i++) {",
            f"                if ((crc & {_cs_hex(1, w)}) != 0)",
            f"                    crc = {_cs_cast(w, f'(crc >> 1) ^ {_cs_hex(ref_poly, w)}')};",
            "                else",
            f"                    crc >>= 1;",
            "            }",
            "        }",
        ]
    if w < 8:
        # Sub-byte non-reflected: bit-by-bit, MSB first.  The byte-aligned
        # ``b << (w - 8)`` fold is a negative shift for width < 8.
        return [
            "        foreach (byte b in data) {",
            "            for (int j = 7; j >= 0; j--) {",
            f"                int bit = (b >> j) & 1;",
            f"                if ((((crc >> {w - 1}) & 1) ^ bit) != 0)",
            f"                    crc = {_cs_cast(w, f'(crc << 1) ^ {_cs_hex(poly, w)}')};",
            "                else",
            f"                    crc = {_cs_cast(w, 'crc << 1')};",
            f"                crc &= {mask};",
            "            }",
            "        }",
        ]
    shift_left = f"crc = {_cs_cast(w, 'crc << 1')};" if w <= 16 else "crc <<= 1;"
    # For widths where ``w - 8`` is >= 32, C# masks shift counts on
    # int down to 5 bits, so ``b << 56`` would compile to ``b << (56 &
    # 0x1F)`` and lose the high bits.  Widen ``b`` to the state type
    # *before* shifting to keep the full count.
    if w == 8:
        b_aligned = "b"
    elif w >= 64:
        b_aligned = f"({cstype})b << {w - 8}"
    else:
        b_aligned = f"b << {w - 8}"
    return [
        "        foreach (byte b in data) {",
        f"            crc ^= {_cs_cast(w, b_aligned)};",
        "            for (int i = 0; i < 8; i++) {",
        f"                if ((crc & {_cs_hex(1 << (w - 1), w)}) != 0)",
        f"                    crc = {_cs_cast(w, f'(crc << 1) ^ {_cs_hex(poly, w)}')};",
        "                else",
        f"                    {shift_left}",
        f"                crc &= {mask};",
        "            }",
        "        }",
    ]


def _self_test_csharp(names, check, width, cstype, style, docs, goldens) -> list[str]:
    """Emit a static method returning true on success.

    For a catalogue algorithm ``goldens`` carries four independent
    reference CRCs; the two large inputs are reproduced with
    byte-at-a-time loops (no embedded array).  A custom polynomial
    (``goldens is None``) falls back to the single ``check`` assertion.
    """
    n = names
    if goldens is None:
        return [
            *style.doc_block(docs["self_test"], indent=4),
            f"    public static bool {n['self_test']}() {{",
            f"        return {n['oneshot']}({_check_input_bytes_cs()}) == "
            f"{_cs_hex(check, width)};",
            "    }",
        ]
    g = goldens
    return [
        *style.doc_block(docs["self_test"], indent=4),
        f"    public static bool {n['self_test']}() {{",
        f"        if ({n['oneshot']}(new byte[0]) != {_cs_hex(g['empty'], width)}) "
        "return false;",
        f"        if ({n['oneshot']}({_check_input_bytes_cs()}) != "
        f"{_cs_hex(g['check'], width)}) return false;",
        "        {",
        f"            {cstype} s = {n['init']}();",
        "            for (int i = 0; i < 256; i++) {",
        f"                s = {n['update']}(s, new byte[] {{ (byte)i }});",
        "            }",
        f"            if ({n['finalize']}(s) != {_cs_hex(g['all_bytes'], width)}) "
        "return false;",
        "        }",
        "        {",
        f"            {cstype} s = {n['init']}();",
        "            for (int i = 0; i < 1024; i++) {",
        f"                s = {n['update']}("
        "s, new byte[] { (byte)((i * 167 + 13) & 0xFF) });",
        "            }",
        f"            if ({n['finalize']}(s) != {_cs_hex(g['binary_1k'], width)}) "
        "return false;",
        "        }",
        "        return true;",
        "    }",
    ]


def combine_csharp(
    outputs: list[str], stem: str | None = None, header: str | None = None
) -> str:
    """Combine several C# class outputs into one file.

    Each output is ``using System;`` + a uniquely-named
    ``public static class``.  C# requires every ``using`` directive to
    precede all type declarations, so a naive concatenation (``using;
    class A; using; class B``) would NOT compile -- the second ``using``
    follows a type.  Hoist a single ``using System;`` to the top and strip
    it from each output.  Class names (and their private tables) are
    already per-symbol, so the classes coexist.

    Args:
        outputs: Individual :func:`generate_csharp` results, one per algorithm.
        stem: Unused; present for signature parity with the C combiner.
        header: The bundle's own header (from
            :meth:`~crcglot.comments.base.CommentStyle.bundle_header`), placed
            ahead of the members; ``None`` for a plain concatenation.

    Returns:
        One compilable C# source string with one ``using System;`` and all
        classes.

    Examples:
        >>> a = generate_csharp("crc32")
        >>> b = generate_csharp("crc16-modbus")
        >>> combine_csharp([a, b]).count("using System;")
        1
    """
    del stem
    classes = [o.replace("using System;\n", "", 1).strip("\n") for o in outputs]
    lead = f"{header}\n\n" if header else ""
    return lead + "using System;\n\n" + "\n\n".join(classes) + "\n"


def generate_csharp(
    name: str,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "pascal",
) -> str:
    """Look up a CRC algorithm by name and generate C# source for it.

    Thin wrapper around :func:`generate_csharp_from_entry`; use the
    latter directly when generating from a custom (non-catalogue)
    algorithm spec.

    Raises:
        UnknownAlgorithmError: ``name`` is not in the catalogue (also a
            ``ValueError``); the message suggests close names.
        ValueError: ``variant`` is not available at this width.
    """
    algo = ALGORITHMS.get(name)
    if algo is None:
        raise unknown_algorithm_error(name)
    return generate_csharp_from_entry(
        name,
        algo,
        symbol=symbol,
        variant=variant,
        comment_style=comment_style,
        naming=naming,
    )


def generate_csharp_from_entry(
    name: str,
    algo: AlgorithmInfo,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "pascal",
    stem: str | None = None,
    section: bool = False,
) -> str:
    """Generate a C# source file from an :class:`AlgorithmInfo`.

    Args:
        name: Algorithm name (used in comments and as the default
            function-name source).
        algo: Algorithm parameters as a typed :class:`AlgorithmInfo`.
        symbol: Optional override for the generated function name
            (default: ``_func_name(name)``).  The class name is
            derived as the PascalCase'd form of the function name.
        stem: Optional identifier-base override (cased per ``naming``,
            unlike the verbatim ``symbol``); ``name`` still labels the code.
        variant: Implementation shape -- ``"auto"`` (default -- fastest valid), ``"bitwise"``,
            ``"table"`` (256-entry lookup), or ``"slice8"`` (8 tables;
            requires ``algo.width`` to be 32 or 64; ``ValueError``
            otherwise).
        section: Render the file header as a plain section banner with no
            reproduce block: this CRC is one member of a bundle, whose own
            header (set by the combiner) covers the file.

    Returns:
        C# source code string declaring a ``public static class``.
    """
    resolved = resolve_variant("csharp", algo.width, variant)
    table, slice8 = _variant_to_flags(resolved)
    w = algo.width
    poly = algo.poly
    init = algo.init
    refin = algo.refin
    refout = algo.refout
    xorout = algo.xorout
    check = algo.check
    desc = algo.desc
    from crcglot.targets import naming_convention_for

    naming = naming_convention_for("csharp", naming)
    base = symbol if symbol else _func_name(stem if stem is not None else name)
    names = _cs_method_names(naming)
    cstype = _cs_type(w)
    cls = _cs_pascal_class(base)
    mask = _cs_hex((1 << w) - 1, w)

    init_state = _reflect(init, w) if refin else init

    style = comment_style_for("csharp", comment_style)
    if section:
        style = style.as_bundle_member()
    provenance = build_prov(
        algo=algo,
        algorithm=name,
        target="csharp",
        variant=resolved,
        comment=comment_style,
        naming=naming,
        name=stem,
        symbol=symbol,
    )
    meta = AlgoMeta(
        name=name,
        desc=desc,
        width=w,
        poly=poly,
        init=init,
        refin=refin,
        refout=refout,
        xorout=xorout,
        check=check,
        variant=variant,
        provenance=provenance,
        custom=algo.source == "custom",
        source=algo.source,
    )
    goldens = goldens_for(algo)
    usage = UsageExample(
        streaming=(
            f"{cstype} s = {cls}.{names['init']}();",
            # Update takes a whole array, so a Stream.Read buffer must be cut
            # to the count it returned or stale bytes get folded in.
            "foreach (byte[] chunk in chunks) {  // in message order; each holds "
            "only the bytes read, e.g. buf[..n]",
            f"    s = {cls}.{names['update']}(s, chunk);",
            "}",
            f"{cstype} crc = {cls}.{names['finalize']}(s);",
        ),
        oneshot=f"{cls}.{names['oneshot']}(data)",
        selftest=f"{cls}.{names['self_test']}()",
        selftest_returns="returns true on success",
    )
    docs = standard_doc_blocks(
        names,
        state_type=cstype,
        data_params=(DocParam("data", "the next chunk of message bytes."),),
        oneshot_params=(DocParam("data", "the message bytes."),),
        selftest_returns="true",
        refin=refin,
        refout=refout,
        xorout=xorout,
        independent_refs=goldens is not None,
        update_example=usage.streaming,
    )

    lines: list[str] = []
    lines += style.file_header(meta, usage)
    lines.append(f"")
    lines.append(f"using System;")
    lines.append(f"")
    lines += style.type_doc(f"{meta.name} -- {meta.desc}")
    lines.append(f"public static class {cls}")
    lines.append(f"{{")

    if slice8:
        slice_tables = _build_slice8_tables(w, poly, refin)
        lines.append(_format_slice8_tables_csharp(slice_tables, w, cstype))
        lines.append("")
    elif table:
        tbl = _build_table(w, poly, refin)
        lines.append(_format_table_csharp(tbl, w, cstype))
        lines.append("")

    # ----- <init>() -----
    lines += style.doc_block(docs["init"], indent=4)
    lines.append(f"    public static {cstype} {names['init']}() {{")
    lines.append(f"        return {_cs_hex(init_state, w)};")
    lines.append(f"    }}")
    lines.append("")

    # ----- <update>(state, data) -----
    lines += style.doc_block(docs["update"], indent=4)
    lines.append(
        f"    public static {cstype} {names['update']}({cstype} state, byte[] data) {{"
    )
    lines.append(f"        {cstype} crc = state;")
    if slice8:
        lines.extend(_update_loop_csharp_slice8(w, refin, cstype))
    else:
        lines.extend(_update_loop_csharp(w, poly, refin, cstype, table))
    lines.append(f"        return crc;")
    lines.append(f"    }}")
    lines.append("")

    # ----- <finalize>(state) -----
    lines += style.doc_block(docs["finalize"], indent=4)
    lines.append(f"    public static {cstype} {names['finalize']}({cstype} state) {{")
    if refout != refin:
        lines.append(f"        // reflect output (refout != refin)")
        lines.append(f"        {cstype} reflected = 0;")
        lines.append(f"        for (int k = 0; k < {w}; k++)")
        lines.append(
            f"            reflected |= "
            f"{_cs_cast(w, f'((state >> k) & 1) << ({w - 1} - k)')};"
        )
        lines.append(f"        state = reflected;")
    if xorout:
        lines.append(f"        return {_cs_cast(w, f'state ^ {_cs_hex(xorout, w)}')};")
    else:
        lines.append(f"        return state;")
    lines.append(f"    }}")
    lines.append("")

    # ----- one-shot wrapper -----
    lines += style.doc_block(docs["oneshot"], indent=4)
    lines.append(f"    public static {cstype} {names['oneshot']}(byte[] data) {{")
    lines.append(
        f"        return {names['finalize']}("
        f"{names['update']}({names['init']}(), data));"
    )
    lines.append(f"    }}")
    lines.append("")

    # ----- self-test -----
    lines.extend(_self_test_csharp(names, check, w, cstype, style, docs, goldens))

    lines.append(f"}}")
    _ = mask  # currently unused at top-level scope; consumed via inline helpers
    return "\n".join(lines)
