"""Verilog CRC generator (SystemVerilog 2012 dialect).

Emits a single ``.sv`` file containing a ``package`` with five
functions:

  - ``<fname>_init`` -- return the starting state ([W-1:0])
  - ``<fname>_update(state, byte_in)`` -- feed one byte, return new state
  - ``<fname>_finalize(state)`` -- apply output reflection + xorout
  - ``<fname>(data)`` -- one-shot wrapper over a ``byte data[]``
    dynamic array
  - ``<fname>_self_test`` -- returns ``1'b1`` iff the algorithm
    reproduces the reveng catalogue check value for ``"123456789"``

Wrapped in ``package <fname>_pkg ... endpackage`` so a testbench can
``import <fname>_pkg::*;`` and call the functions directly.  Compiled
under ``iverilog -g2012`` (SystemVerilog 2012); the same construct
works under Verilator and modern commercial simulators.

Scope note: like the VHDL target, this is a simulator-friendly
reference implementation -- pure combinational functions over packed
bit vectors.  Synthesizable pipelined RTL (always_ff blocks, a real
hardware datapath) is a future enhancement; the function-in-package
form is the right shape for "verified reference implementation",
not a drop-in synthesizable IP block.

Verified at build time by ``tests.test_verilog_gen
.TestGeneratedVerilogExecutes`` (one-shot path via iverilog + vvp).
"""

# ruff: noqa: F541  - f-strings without placeholders used for code alignment

from __future__ import annotations

from typing import Literal

from crcglot._helpers import (
    _func_name,
    combine_concat,
    resolve_variant,
    crc_function_names,
)
from crcglot._vectors import goldens_for
from crcglot.catalogue import (
    ALGORITHMS,
    AlgorithmInfo,
    _reflect,
    unknown_algorithm_error,
)
from crcglot.comments import (
    HDL_SELFTEST_INPUTS_NOTE,
    AlgoMeta,
    DocParam,
    UsageExample,
    build_prov,
    comment_style_for,
    standard_doc_blocks,
)


#: When to run the self-test on this target and what it catches; the
#: header and the self-test's doc comment both print it.
_SELFTEST_ADVICE = (
    "run it once in your simulator to catch a tool or language-version mismatch."
)


def _sv_lit(value: int, width: int) -> str:
    """Format an integer constant as a SystemVerilog sized hex literal."""
    hex_w = (width + 3) // 4
    return f"{width}'h{value:0{hex_w}X}"


def _self_test_sv(names, check, width, style, docs, goldens) -> list[str]:
    """Emit a SystemVerilog self_test function returning 1'b1 on success.

    For a catalogue algorithm (``goldens`` present) it checks the empty
    input and the reveng check string; a custom polynomial
    (``goldens is None``) falls back to the check string alone.  The empty
    input exercises the init-then-finalize path with no message bytes.
    The all-bytes / 1 KiB vectors the software targets use are a
    table-coverage tool, and this bitwise package carries no table, so
    they are not generated here.

    The function returns the comparison result so a testbench can do
    ``assert (<fname>_self_test());`` or use it in any boolean context.
    """
    n = names
    check_decl = [
        f"        byte unsigned check_data[] = '{{",
        f"            8'h31, 8'h32, 8'h33, 8'h34, 8'h35,",
        f"            8'h36, 8'h37, 8'h38, 8'h39",
        f"        }};",
    ]
    if goldens is None:
        body = [
            f"    function automatic bit {n['self_test']}();",
            *check_decl,
            f"        return ({n['oneshot']}(check_data) == {_sv_lit(check, width)});",
            f"    endfunction",
        ]
    else:
        g = goldens
        body = [
            f"    function automatic bit {n['self_test']}();",
            f"        byte unsigned empty_data[];",
            *check_decl,
            f"        empty_data = new[0];",
            f"        return ({n['oneshot']}(empty_data) == {_sv_lit(g['empty'], width)})",
            f"            && ({n['oneshot']}(check_data) == {_sv_lit(g['check'], width)});",
            f"    endfunction",
        ]
    return ["", *style.doc_block(docs["self_test"], indent=4), *body]


def generate_verilog(
    name: str,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
) -> str:
    """Look up a CRC algorithm by name and generate a Verilog package.

    Thin wrapper around :func:`generate_verilog_from_entry`; use the
    latter directly for custom (non-catalogue) algorithm specs.

    Raises:
        UnknownAlgorithmError: ``name`` is not in the catalogue (also a
            ``ValueError``); the message suggests close names.
        ValueError: ``variant`` is not available at this width.
    """
    algo = ALGORITHMS.get(name)
    if algo is None:
        raise unknown_algorithm_error(name)
    return generate_verilog_from_entry(
        name,
        algo,
        symbol=symbol,
        variant=variant,
        comment_style=comment_style,
        naming=naming,
    )


def generate_verilog_from_entry(
    name: str,
    algo: AlgorithmInfo,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
    stem: str | None = None,
    section: bool = False,
) -> str:
    """Generate a SystemVerilog package from an :class:`AlgorithmInfo`.

    Args:
        name: Algorithm name (used in comments).
        algo: Algorithm parameters as a typed :class:`AlgorithmInfo`.
        symbol: Optional override for the generated function name
            (default: ``_func_name(name)``).  Package name derives
            from the symbol.
        stem: Optional identifier-base override (cased per ``naming``,
            unlike the verbatim ``symbol``); ``name`` still labels the code.
        variant: ``"auto"`` / ``"bitwise"`` (both bit-by-bit; the only
            shape this generator emits) -- accepted for API symmetry with
            the other generators.  Passing ``"table"`` or ``"slice8"``
            raises ``ValueError`` (table-driven Verilog deferred, same
            scope decision as VHDL).
        section: Render the file header as a plain section banner with no
            reproduce block: this CRC is one member of a bundle, whose own
            header (set by the combiner) covers the file.

    Returns:
        SystemVerilog source string.
    """
    resolved = resolve_variant("verilog", algo.width, variant)
    w = algo.width
    poly = algo.poly
    init = algo.init
    refin = algo.refin
    refout = algo.refout
    xorout = algo.xorout
    check = algo.check
    desc = algo.desc
    from crcglot.targets import naming_convention_for

    naming = naming_convention_for("verilog", naming)
    base = symbol if symbol else _func_name(stem if stem is not None else name)
    names = crc_function_names(base, naming, is_override=symbol is not None)
    pkg = f"{base}_pkg"

    if refin:
        init_state = _reflect(init, w)
        poly_val = _reflect(poly, w)
    else:
        init_state = init
        poly_val = poly

    style = comment_style_for("verilog", comment_style)
    if section:
        style = style.as_bundle_member()
    provenance = build_prov(
        algo=algo,
        algorithm=name,
        target="verilog",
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
            f"state = {names['init']}();",
            "foreach (msg[i]) begin  // one byte per call, in message order",
            f"    state = {names['update']}(state, msg[i]);",
            "end",
            f"crc = {names['finalize']}(state);",
        ),
        oneshot=f"{names['oneshot']}(data)",
        selftest=f"{names['self_test']}",
        selftest_returns="returns 1'b1 on success",
        selftest_advice=_SELFTEST_ADVICE,
        caveats=(
            "update consumes ONE byte per call -- the one-shot wrapper "
            "loops over the array for you.",
            "Simulator reference (verified under ghdl / iverilog), not a "
            "drop-in synthesizable RTL core.",
        ),
        per_byte=True,
    )
    docs = standard_doc_blocks(
        names,
        state_type=f"{w}-bit",
        data_params=(DocParam("byte_in", "the next message byte (8 bits)."),),
        oneshot_params=(
            DocParam(
                "data",
                "the message as a dynamic array of bytes (byte unsigned data[]).",
            ),
        ),
        selftest_returns="1'b1",
        selftest_advice=_SELFTEST_ADVICE,
        refin=refin,
        refout=refout,
        xorout=xorout,
        selftest_inputs_note=HDL_SELFTEST_INPUTS_NOTE,
        independent_refs=goldens is not None,
        update_example=usage.streaming,
        per_byte=True,
    )

    lines: list[str] = []
    lines += style.file_header(meta, usage)
    lines += [
        f"",
        f"`ifndef {pkg.upper()}_SV",
        f"`define {pkg.upper()}_SV",
        f"",
        f"package {pkg};",
    ]

    # ---- <fname>_init ----
    lines.append(f"")
    lines += style.doc_block(docs["init"], indent=4)
    lines += [
        f"    function automatic [{w - 1}:0] {names['init']}();",
        f"        {names['init']} = {_sv_lit(init_state, w)};",
        f"    endfunction",
    ]

    # ---- <fname>_update(state, byte_in) ----
    # Single-byte update -- caller loops over data themselves.  This
    # matches the streaming-friendly shape (callers can feed bytes
    # as they arrive without pre-buffering).
    lines.append(f"")
    lines += style.doc_block(docs["update"], indent=4)
    lines += [
        f"    function automatic [{w - 1}:0] {names['update']}("
        f"input [{w - 1}:0] state, input [7:0] byte_in);",
        f"        logic [{w - 1}:0] crc;",
        f"        crc = state;",
    ]
    if refin and w < 8:
        # Sub-byte reflected: bit-by-bit, LSB first.  The byte (8 bits) is
        # wider than the register, so it can't be zero-extended/XORed whole
        # ({(w-8){1'b0}} is a negative replication for width < 8).
        lines += [
            f"        for (int j = 0; j < 8; j++) begin",
            f"            if ((crc[0] ^ byte_in[j]) == 1'b1) begin",
            f"                crc = (crc >> 1) ^ {_sv_lit(poly_val, w)};",
            f"            end else begin",
            f"                crc = crc >> 1;",
            f"            end",
            f"        end",
        ]
    elif refin:
        # Reflected: XOR byte into low byte, then right-shift loop.
        if w == 8:
            # For w=8 the resize is trivial; no shift needed for the XOR.
            lines += [
                f"        crc = crc ^ byte_in;",
            ]
        else:
            lines += [
                f"        crc = crc ^ {{{{{w - 8}{{1'b0}}}}, byte_in}};",
            ]
        lines += [
            f"        for (int j = 0; j < 8; j++) begin",
            f"            if (crc[0] == 1'b1) begin",
            f"                crc = (crc >> 1) ^ {_sv_lit(poly_val, w)};",
            f"            end else begin",
            f"                crc = crc >> 1;",
            f"            end",
            f"        end",
        ]
    elif w < 8:
        # Sub-byte non-reflected: bit-by-bit, MSB first.
        lines += [
            f"        for (int j = 7; j >= 0; j--) begin",
            f"            if ((crc[{w - 1}] ^ byte_in[j]) == 1'b1) begin",
            f"                crc = (crc << 1) ^ {_sv_lit(poly_val, w)};",
            f"            end else begin",
            f"                crc = crc << 1;",
            f"            end",
            f"        end",
        ]
    else:
        # Non-reflected: XOR byte into high byte, then left-shift loop.
        if w == 8:
            lines += [
                f"        crc = crc ^ byte_in;",
            ]
        else:
            lines += [
                f"        crc = crc ^ ({{{{{w - 8}{{1'b0}}}}, byte_in}} << {w - 8});",
            ]
        lines += [
            f"        for (int j = 0; j < 8; j++) begin",
            f"            if (crc[{w - 1}] == 1'b1) begin",
            f"                crc = (crc << 1) ^ {_sv_lit(poly_val, w)};",
            f"            end else begin",
            f"                crc = crc << 1;",
            f"            end",
            f"        end",
        ]
    lines += [
        f"        {names['update']} = crc;",
        f"    endfunction",
    ]

    # ---- <fname>_finalize(state) ----
    lines.append(f"")
    lines += style.doc_block(docs["finalize"], indent=4)
    lines += [
        f"    function automatic [{w - 1}:0] {names['finalize']}("
        f"input [{w - 1}:0] state);",
        f"        logic [{w - 1}:0] crc;",
        f"        crc = state;",
    ]
    if refout != refin:
        lines += [
            f"        // reflect output (refout != refin)",
            f"        begin : reflect",
            f"            logic [{w - 1}:0] reflected;",
            f"            reflected = '0;",
            f"            for (int k = 0; k < {w}; k++)",
            f"                reflected[k] = crc[{w - 1} - k];",
            f"            crc = reflected;",
            f"        end",
        ]
    if xorout:
        lines.append(f"        {names['finalize']} = crc ^ {_sv_lit(xorout, w)};")
    else:
        lines.append(f"        {names['finalize']} = crc;")
    lines.append(f"    endfunction")

    # ---- one-shot ----
    lines.append(f"")
    lines += style.doc_block(docs["oneshot"], indent=4)
    lines += [
        f"    function automatic [{w - 1}:0] {names['oneshot']}("
        f"input byte unsigned data[]);",
        f"        logic [{w - 1}:0] s;",
        f"        s = {names['init']}();",
        f"        foreach (data[i]) begin",
        f"            s = {names['update']}(s, data[i]);",
        f"        end",
        f"        {names['oneshot']} = {names['finalize']}(s);",
        f"    endfunction",
    ]

    # ---- self-test ----
    lines.extend(_self_test_sv(names, check, w, style, docs, goldens))

    lines += [
        f"",
        f"endpackage",
        f"",
        f"`endif",
    ]

    return "\n".join(lines)


# The registry reaches every language's combiner as ``combine_verilog``.
# Verilog bundles by plain concatenation: per-symbol tables already keep
# several algorithms in one file collision-free.
combine_verilog = combine_concat
