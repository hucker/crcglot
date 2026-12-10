"""VHDL CRC generator.

Emits a single ``.vhd`` file containing a package with five functions:

  - ``<fname>_init`` -- return the starting state (std_logic_vector)
  - ``<fname>_update(state, data)`` -- feed bytes, return new state
  - ``<fname>_finalize(state)`` -- apply output reflection + xorout
  - ``<fname>(data)`` -- one-shot wrapper (init + update + finalize)
  - ``<fname>_self_test`` -- runs the algorithm against the canonical
    reveng check string ``"123456789"`` and reports whether the
    result matches.  Designed to be called from a testbench process
    via ``assert`` (crcglot's pytest harness synthesizes that
    testbench to verify the generator).

The streaming primitives let callers process a byte stream that
arrives in chunks (any-length packed std_logic_vector per update
call).  The one-shot wrapper preserves the simple API for the
common case.

Scope note: simulator-friendly VHDL (pure functions over
``std_logic_vector``).  Compiles and simulates under GHDL and is
enough to verify correctness against the reveng catalogue.
Synthesizable FPGA hardware (pipelined entity / architecture) is a
future enhancement -- the function-in-package form is the right
shape for a "verified reference implementation"; a hardware
designer will typically want to wrap a synthesizable wrapper
around it.

Verified at build time by ``tests.test_vhdl_gen.TestGeneratedVhdlExecutes``
(one-shot path) and ``TestGeneratedVhdlStreaming`` (streaming
splittability invariant).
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


def _vhdl_lit(value: int, width: int) -> str:
    """Format an integer constant as a VHDL ``unsigned``-compatible literal.

    Hex bit-string literals (``x"..."``) are used when ``width`` is a
    multiple of 4 because they are width-explicit (no need to pass the
    size separately) and don't suffer from ``to_unsigned``'s ``natural``
    range limit -- which silently rejects values >= 2^31 with a
    runtime bound-check failure.  That bites every 32-bit CRC whose
    init / poly / check value happens to exceed 0x7FFFFFFF
    (most of them: 0xFFFFFFFF is a common init).

    For widths that aren't a multiple of 4 (e.g. CRC-5, CRC-12), the
    max possible value fits in ``natural``, so ``to_unsigned`` is
    safe and we keep using it.
    """
    if width % 4 == 0:
        hex_w = width // 4
        return f'x"{value:0{hex_w}X}"'
    return f"to_unsigned({value}, {width})"


def _self_test_vhdl(names, check: int, width: int, goldens) -> str:
    """Emit a VHDL self-test function returning ``true`` / ``false``.

    For a catalogue algorithm (``goldens`` present) it checks the empty
    input and the reveng check string; a custom polynomial
    (``goldens is None``) falls back to the check string alone.  The empty
    case is ``finalize(init)`` -- the CRC of no message bytes -- which
    exercises the init-then-finalize path the check string does not.  The
    all-bytes / 1 KiB vectors the software targets use are a
    table-coverage tool and this bitwise package carries no table, so they
    are not generated here.

    Designed to be called from a testbench process via ``assert ...
    severity failure`` -- crcglot's pytest harness synthesizes that
    testbench at test time.
    """
    n = names
    check_const = [
        f"        constant kCheckInput: std_logic_vector(71 downto 0) :=",
        f'            x"313233343536373839";  -- ASCII "123456789"',
    ]
    if goldens is None:
        lines = [
            f'    -- Check "123456789" against the value crcglot computed for this '
            f"custom polynomial; true on success.",
            f"    function {n['self_test']} return boolean is",
            *check_const,
            f"    begin",
            f"        return unsigned({n['oneshot']}(kCheckInput)) = "
            f"{_vhdl_lit(check, width)};",
            f"    end function;",
        ]
        return "\n".join(lines)
    g = goldens
    lines = [
        f'    -- Check the empty input and "123456789"; true on success.',
        f"    function {n['self_test']} return boolean is",
        *check_const,
        f"    begin",
        f"        return unsigned({n['finalize']}({n['init']})) = "
        f"{_vhdl_lit(g['empty'], width)}",
        f"            and unsigned({n['oneshot']}(kCheckInput)) = "
        f"{_vhdl_lit(g['check'], width)};",
        f"    end function;",
    ]
    return "\n".join(lines)


def generate_vhdl(
    name: str,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
) -> str:
    """Look up a CRC algorithm by name and generate a VHDL package.

    Thin wrapper around :func:`generate_vhdl_from_entry`; use the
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
    return generate_vhdl_from_entry(
        name,
        algo,
        symbol=symbol,
        variant=variant,
        comment_style=comment_style,
        naming=naming,
    )


def generate_vhdl_from_entry(
    name: str,
    algo: AlgorithmInfo,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
    stem: str | None = None,
    section: bool = False,
) -> str:
    """Generate a VHDL package from an :class:`AlgorithmInfo`.

    Args:
        name: Algorithm name (used in comments).
        algo: Algorithm parameters as a typed :class:`AlgorithmInfo`.
        symbol: Optional override for the generated function name
            (default: ``_func_name(name)``).  Package name derives
            from the symbol so include references match.
        stem: Optional identifier-base override (cased per ``naming``,
            unlike the verbatim ``symbol``); ``name`` still labels the code.
        variant: ``"auto"`` / ``"bitwise"`` (both bit-by-bit; the only
            shape this generator emits) -- accepted for API symmetry with
            the other generators.  Passing ``"table"`` or ``"slice8"``
            raises ``ValueError`` (table-driven VHDL deferred).
        section: Render the file header as a plain section banner with no
            reproduce block: this CRC is one member of a bundle, whose own
            header (set by the combiner) covers the file.

    Returns:
        VHDL source string.
    """
    resolved = resolve_variant("vhdl", algo.width, variant)
    w = algo.width
    poly = algo.poly
    init = algo.init
    refin = algo.refin
    refout = algo.refout
    xorout = algo.xorout
    check = algo.check
    desc = algo.desc
    from crcglot.targets import naming_convention_for

    naming = naming_convention_for("vhdl", naming)
    base = symbol if symbol else _func_name(stem if stem is not None else name)
    names = crc_function_names(base, naming, is_override=symbol is not None)
    pkg = f"{base}_pkg"

    # Pre-loaded init state and (for reflected algorithms) the reflected
    # polynomial used in the right-shift loop.
    if refin:
        init_state = _reflect(init, w)
        poly_val = _reflect(poly, w)
    else:
        init_state = init
        poly_val = poly

    style = comment_style_for("vhdl", comment_style)
    if section:
        style = style.as_bundle_member()
    provenance = build_prov(
        algo=algo,
        algorithm=name,
        target="vhdl",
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
        # A parameterless VHDL function is called without parentheses: ghdl
        # rejects ``init()`` ("empty association list is not allowed").
        streaming=(
            f"s := {names['init']};",
            "for i in chunks'range loop  -- in message order; each a multiple of 8 bits",
            f"    s := {names['update']}(s, chunks(i));",
            "end loop;",
            f"crc := {names['finalize']}(s);",
        ),
        oneshot=f"{names['oneshot']}(data)",
        selftest=f"{names['self_test']}",
        selftest_returns="returns true on success",
        selftest_advice=_SELFTEST_ADVICE,
        caveats=(
            "Input vectors are packed bytes, the first message byte in the "
            "leftmost 8 bits; the length must be a multiple of 8 bits.",
            "Simulator reference (verified under ghdl), not a drop-in "
            "synthesizable RTL core.",
        ),
    )
    docs = standard_doc_blocks(
        names,
        state_type=f"{w}-bit std_logic_vector",
        data_params=(
            DocParam(
                "data",
                "the next chunk of the message as a packed std_logic_vector, "
                "first byte in the leftmost 8 bits (length a multiple of 8).",
            ),
        ),
        oneshot_params=(
            DocParam(
                "data",
                "the message as a packed std_logic_vector, first byte in the "
                "leftmost 8 bits (length a multiple of 8).",
            ),
        ),
        selftest_returns="true",
        selftest_advice=_SELFTEST_ADVICE,
        refin=refin,
        refout=refout,
        xorout=xorout,
        selftest_inputs_note=HDL_SELFTEST_INPUTS_NOTE,
        independent_refs=goldens is not None,
        update_example=usage.streaming,
    )

    # ---- package declaration (forward declarations + API docs) ----
    lines: list[str] = []
    lines += style.file_header(meta, usage)
    lines += [
        f"",
        f"library ieee;",
        f"use ieee.std_logic_1164.all;",
        f"use ieee.numeric_std.all;",
        f"",
        f"package {pkg} is",
        f"",
    ]
    lines += style.doc_block(docs["init"], indent=4)
    lines.append(f"    function {names['init']} return std_logic_vector;")
    lines.append(f"")
    lines += style.doc_block(docs["update"], indent=4)
    lines.append(
        f"    function {names['update']}(state: std_logic_vector; "
        f"data: std_logic_vector) return std_logic_vector;"
    )
    lines.append(f"")
    lines += style.doc_block(docs["finalize"], indent=4)
    lines.append(
        f"    function {names['finalize']}(state: std_logic_vector) "
        f"return std_logic_vector;"
    )
    lines.append(f"")
    lines += style.doc_block(docs["oneshot"], indent=4)
    lines.append(
        f"    function {names['oneshot']}(data: std_logic_vector) return std_logic_vector;"
    )
    lines.append(f"")
    lines += style.doc_block(docs["self_test"], indent=4)
    lines += [
        f"    function {names['self_test']} return boolean;",
        f"end package;",
        f"",
        f"package body {pkg} is",
    ]

    # ---- <fname>_init ----
    lines += [
        f"",
        f"    function {names['init']} return std_logic_vector is",
        f"        variable s: unsigned({w - 1} downto 0) := "
        f"{_vhdl_lit(init_state, w)};",
        f"    begin",
        f"        return std_logic_vector(s);",
        f"    end function;",
    ]

    # ---- <fname>_update(state, data) ----
    lines += [
        f"",
        f"    function {names['update']}(state: std_logic_vector; "
        f"data: std_logic_vector) return std_logic_vector is",
        f"        variable crc: unsigned({w - 1} downto 0) := unsigned(state);",
        f"        variable byte: unsigned(7 downto 0);",
        f"        -- Normalize indexing regardless of caller's slice direction.",
        f"        constant d: std_logic_vector(data'length - 1 downto 0) := data;",
        f"        constant n: natural := data'length / 8;",
        f"    begin",
        f"        for i in 0 to n - 1 loop",
        f"            byte := unsigned(d((n - i)*8 - 1 downto (n - i - 1)*8));",
    ]
    if refin and w < 8:
        # Sub-byte reflected: bit-by-bit, LSB first.  resize(byte, w) would
        # truncate the 8-bit byte to a narrower register and silently lose
        # the high bits, so the byte must be folded in one bit at a time.
        lines += [
            f"            for j in 0 to 7 loop",
            f"                if (crc(0) xor byte(j)) = '1' then",
            f"                    crc := shift_right(crc, 1) xor "
            f"{_vhdl_lit(poly_val, w)};",
            f"                else",
            f"                    crc := shift_right(crc, 1);",
            f"                end if;",
            f"            end loop;",
        ]
    elif refin:
        lines += [
            f"            crc := crc xor resize(byte, {w});",
            f"            for j in 0 to 7 loop",
            f"                if crc(0) = '1' then",
            f"                    crc := shift_right(crc, 1) xor "
            f"{_vhdl_lit(poly_val, w)};",
            f"                else",
            f"                    crc := shift_right(crc, 1);",
            f"                end if;",
            f"            end loop;",
        ]
    elif w < 8:
        # Sub-byte non-reflected: bit-by-bit, MSB first.  shift_left by
        # (w - 8) is a negative shift amount for width < 8.
        lines += [
            f"            for j in 7 downto 0 loop",
            f"                if (crc({w - 1}) xor byte(j)) = '1' then",
            f"                    crc := shift_left(crc, 1) xor "
            f"{_vhdl_lit(poly_val, w)};",
            f"                else",
            f"                    crc := shift_left(crc, 1);",
            f"                end if;",
            f"            end loop;",
        ]
    else:
        lines += [
            f"            crc := crc xor shift_left(resize(byte, {w}), {w - 8});",
            f"            for j in 0 to 7 loop",
            f"                if crc({w - 1}) = '1' then",
            f"                    crc := shift_left(crc, 1) xor "
            f"{_vhdl_lit(poly_val, w)};",
            f"                else",
            f"                    crc := shift_left(crc, 1);",
            f"                end if;",
            f"            end loop;",
        ]
    lines += [
        f"        end loop;",
        f"        return std_logic_vector(crc);",
        f"    end function;",
    ]

    # ---- <fname>_finalize(state) ----
    finalize_lines: list[str] = [
        f"",
        f"    function {names['finalize']}(state: std_logic_vector) "
        f"return std_logic_vector is",
        f"        variable crc: unsigned({w - 1} downto 0) := unsigned(state);",
    ]
    if refout != refin:
        finalize_lines.append(
            f"        variable reflected: unsigned({w - 1} downto 0);"
        )
    finalize_lines.append(f"    begin")
    if refout != refin:
        finalize_lines += [
            f"        -- reflect output (refout != refin)",
            f"        reflected := (others => '0');",
            f"        for k in 0 to {w - 1} loop",
            f"            reflected(k) := crc({w - 1} - k);",
            f"        end loop;",
            f"        crc := reflected;",
        ]
    if xorout:
        finalize_lines.append(
            f"        return std_logic_vector(crc xor {_vhdl_lit(xorout, w)});"
        )
    else:
        finalize_lines.append(f"        return std_logic_vector(crc);")
    finalize_lines.append(f"    end function;")
    lines += finalize_lines

    # ---- <fname> one-shot wrapper ----
    lines += [
        f"",
        f"    function {names['oneshot']}(data: std_logic_vector) "
        f"return std_logic_vector is",
        f"    begin",
        f"        return {names['finalize']}("
        f"{names['update']}({names['init']}, data));",
        f"    end function;",
    ]

    # ---- self-test ----
    lines.append("")
    lines.append(_self_test_vhdl(names, check, w, goldens))

    lines.append(f"end package body;")

    return "\n".join(lines)


# The registry reaches every language's combiner as ``combine_vhdl``.
# VHDL bundles by plain concatenation: per-symbol tables already keep
# several algorithms in one file collision-free.
combine_vhdl = combine_concat
