"""Go CRC generator.

Emits a complete ``.go`` file with five package-level functions:

  - ``<fname>_init() uint{8,16,32,64}`` -- return the starting state
  - ``<fname>_update(state, data) ...`` -- feed bytes, return new state
  - ``<fname>_finalize(state) ...`` -- apply output reflection + xorout
  - ``<fname>(data) ...`` -- one-shot wrapper (init + update + finalize)
  - ``<fname>_self_test() bool`` -- True iff the algorithm reproduces
    its independent reference values

The streaming primitives let callers compute a CRC over data that
arrives in chunks (large files, network streams) without buffering
everything.  The one-shot wrapper preserves the simple API for the
common case.  ``_self_test()`` lets a downstream caller verify the
implementation on their toolchain before trusting its output --
callable from ``go test``, a startup boot-check, or anywhere.

The file declares ``package crc`` by default; rename freely to drop
into an existing package, or pass ``symbol=`` to rename the function
trio (e.g. ``symbol=Crc32`` for Go-idiomatic exported names).  Lookup
tables (``--table`` and ``--slice8`` variants) are named after the
function symbol so multiple generated CRCs can coexist in one package
without table-name collisions.

Verified at build time by ``tests.test_go_gen.TestGenerateGo``
(structural) and ``TestGeneratedGoExecutes`` (compile + run via
``go run``; slow-marked, skipped without ``go`` on PATH).
"""

# ruff: noqa: F541  - f-strings without placeholders used for code alignment

from __future__ import annotations

from typing import Literal

from crcglot._helpers import (
    _build_slice8_tables,
    _build_table,
    _func_name,
    _hex,
    _mask,
    _variant_to_flags,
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
    AlgoMeta,
    DocParam,
    UsageExample,
    build_prov,
    comment_style_for,
    standard_doc_blocks,
)

#: The generator's indent unit; :func:`_gofmt_layout` turns each into a tab.
_INDENT = "    "


def _is_indented_comment(line: str) -> bool:
    """True for a ``//`` line indented past the one separating space."""
    return line.lstrip(" \t").startswith("// " + _INDENT)


def _comment_code_blocks(lines: list[str]) -> list[range]:
    """The runs of comment lines that a Go doc comment reads as code.

    A code block is a run of indented ``//`` lines opened by a blank ``//``
    line.  Bullet lines (``//   - name:``) are shallower, and a paragraph's
    indented continuation (``Verify:`` in the plain header) has no blank
    line above it, so neither counts.
    """
    blocks: list[range] = []
    i = 1
    while i < len(lines):
        if lines[i - 1].strip() == "//" and _is_indented_comment(lines[i]):
            end = i
            while end + 1 < len(lines) and _is_indented_comment(lines[end + 1]):
                end += 1
            blocks.append(range(i, end + 1))
            i = end
        i += 1
    return blocks


def _gofmt_layout(src: str) -> str:
    """``src`` with gofmt's indentation: tabs, and ``//<tab>`` code blocks.

    The generator writes four-space indents.  gofmt indents Go code with
    tabs, and in a doc comment rewrites a code block's common indent to one
    tab after ``//``.  Only leading whitespace changes, and the pass is
    idempotent, so it runs on a single file and again on a bundle.
    """
    lines = src.split("\n")
    for block in _comment_code_blocks(lines):
        bodies = [lines[j].partition("//") for j in block]
        strip = min(len(b) - len(b.lstrip(" ")) for _lead, _sep, b in bodies)
        for j, (lead, _sep, body) in zip(block, bodies, strict=True):
            lines[j] = f"{lead}//\t{body[strip:]}"
    out = []
    for line in lines:
        text = line.lstrip(" ")
        depth, extra = divmod(len(line) - len(text), len(_INDENT))
        out.append("\t" * depth + " " * extra + text)
    return "\n".join(out)


def _format_table_go(
    table: list[int],
    width: int,
    gtype: str,
    fname: str,
) -> str:
    """Format a lookup table as a Go ``var`` array literal.

    Variable name is prefixed with ``fname`` so multiple generated
    CRCs can live in the same package without table-name collisions.
    """
    hex_w = (width + 3) // 4
    lines = [f"var _{fname}_table = [256]{gtype}{{"]
    for row in range(0, 256, 8):
        vals = ", ".join(
            f"0x{table[i]:0{hex_w}X}" for i in range(row, min(row + 8, 256))
        )
        lines.append(f"    {vals},")
    lines.append("}")
    return "\n".join(lines)


def _format_slice8_tables_go(
    tables: list[list[int]],
    width: int,
    gtype: str,
    fname: str,
) -> str:
    """Format the 8 slice-by-8 tables as a Go 2D ``var`` array literal.

    Variable name is prefixed with ``fname`` so multiple generated
    CRCs can live in the same package without collisions.
    """
    hex_w = (width + 3) // 4
    lines = [f"var _{fname}_sliceTables = [8][256]{gtype}{{"]
    for t_idx, table in enumerate(tables):
        lines.append(f"    {{ // T{t_idx}")
        for row in range(0, 256, 8):
            vals = ", ".join(
                f"0x{table[i]:0{hex_w}X}" for i in range(row, min(row + 8, 256))
            )
            lines.append(f"        {vals},")
        lines.append(f"    }},")
    lines.append("}")
    return "\n".join(lines)


def _update_loop_go_slice8(
    w: int,
    refin: bool,
    gtype: str,
    fname: str,
) -> list[str]:
    """Emit the per-8-byte slice-by-8 main loop + byte-by-byte tail for Go.

    Variable ``crc`` (of type ``gtype``) is assumed to already hold the
    incoming state.  Walks ``data`` 8 bytes at a time via 8 chained
    table lookups, then falls back to single-byte via the slice-by-8
    table T0 for any 1-7 trailing bytes.

    Only valid for w == 32 or w == 64.
    """
    t = f"_{fname}_sliceTables"
    if w == 32:
        if refin:
            # Reflected: little-endian load, low byte of state XOR'd
            # into the first 4 input bytes, T7..T0 walk from low to high.
            return [
                "    for len(data) >= 8 {",
                "        b03 := uint32(data[0]) | uint32(data[1])<<8 | uint32(data[2])<<16 | uint32(data[3])<<24",
                "        b47 := uint32(data[4]) | uint32(data[5])<<8 | uint32(data[6])<<16 | uint32(data[7])<<24",
                "        xored := crc ^ b03",
                f"        crc = {t}[7][byte(xored)] ^ {t}[6][byte(xored>>8)] ^",
                f"            {t}[5][byte(xored>>16)] ^ {t}[4][byte(xored>>24)] ^",
                f"            {t}[3][byte(b47)] ^ {t}[2][byte(b47>>8)] ^",
                f"            {t}[1][byte(b47>>16)] ^ {t}[0][byte(b47>>24)]",
                "        data = data[8:]",
                "    }",
                "    for _, b := range data {",
                f"        crc = {t}[0][byte(crc)^b] ^ (crc >> 8)",
                "    }",
            ]
        # Non-reflected w=32: big-endian load, top of state XOR'd into
        # first 4 input bytes' top byte; T[7-k] indexes byte at position k.
        return [
            "    for len(data) >= 8 {",
            "        b03 := uint32(data[0])<<24 | uint32(data[1])<<16 | uint32(data[2])<<8 | uint32(data[3])",
            "        b47 := uint32(data[4])<<24 | uint32(data[5])<<16 | uint32(data[6])<<8 | uint32(data[7])",
            "        xored := crc ^ b03",
            f"        crc = {t}[7][byte(xored>>24)] ^ {t}[6][byte(xored>>16)] ^",
            f"            {t}[5][byte(xored>>8)] ^ {t}[4][byte(xored)] ^",
            f"            {t}[3][byte(b47>>24)] ^ {t}[2][byte(b47>>16)] ^",
            f"            {t}[1][byte(b47>>8)] ^ {t}[0][byte(b47)]",
            "        data = data[8:]",
            "    }",
            "    for _, b := range data {",
            "        top := byte(crc >> 24)",
            f"        crc = {t}[0][top^b] ^ (crc << 8)",
            "    }",
        ]
    # w == 64
    if refin:
        return [
            "    for len(data) >= 8 {",
            "        b := uint64(data[0]) | uint64(data[1])<<8 | uint64(data[2])<<16 | uint64(data[3])<<24 |",
            "            uint64(data[4])<<32 | uint64(data[5])<<40 | uint64(data[6])<<48 | uint64(data[7])<<56",
            "        xored := crc ^ b",
            f"        crc = {t}[7][byte(xored)] ^ {t}[6][byte(xored>>8)] ^",
            f"            {t}[5][byte(xored>>16)] ^ {t}[4][byte(xored>>24)] ^",
            f"            {t}[3][byte(xored>>32)] ^ {t}[2][byte(xored>>40)] ^",
            f"            {t}[1][byte(xored>>48)] ^ {t}[0][byte(xored>>56)]",
            "        data = data[8:]",
            "    }",
            "    for _, b := range data {",
            f"        crc = {t}[0][byte(crc)^b] ^ (crc >> 8)",
            "    }",
        ]
    # Non-reflected w=64.  Same index convention as w=32.
    return [
        "    for len(data) >= 8 {",
        "        b := uint64(data[0])<<56 | uint64(data[1])<<48 | uint64(data[2])<<40 | uint64(data[3])<<32 |",
        "            uint64(data[4])<<24 | uint64(data[5])<<16 | uint64(data[6])<<8 | uint64(data[7])",
        "        xored := crc ^ b",
        f"        crc = {t}[7][byte(xored>>56)] ^ {t}[6][byte(xored>>48)] ^",
        f"            {t}[5][byte(xored>>40)] ^ {t}[4][byte(xored>>32)] ^",
        f"            {t}[3][byte(xored>>24)] ^ {t}[2][byte(xored>>16)] ^",
        f"            {t}[1][byte(xored>>8)] ^ {t}[0][byte(xored)]",
        "        data = data[8:]",
        "    }",
        "    for _, b := range data {",
        "        top := byte(crc >> 56)",
        f"        crc = {t}[0][top^b] ^ (crc << 8)",
        "    }",
    ]


def _update_loop_go(
    w: int,
    poly: int,
    refin: bool,
    mask: str,
    gtype: str,
    table: bool,
    fname: str,
) -> list[str]:
    """Emit the per-byte main-loop lines for the update function."""
    t = f"_{fname}_table"
    if table:
        if w == 8:
            # 8-bit: table lookup IS the algorithm (no shifts, and
            # ``uint8 << 8`` would overflow at compile time in Go's
            # constant evaluator anyway).
            return [
                "    for _, b := range data {",
                f"        crc = {t}[crc^b]",
                "    }",
            ]
        if refin:
            return [
                "    for _, b := range data {",
                f"        crc = {t}[{gtype}(byte(crc)^b)] ^ (crc >> 8)",
                "    }",
            ]
        return [
            "    for _, b := range data {",
            f"        crc = {t}[byte(crc>>{w - 8})^b] ^ ((crc << 8) & {mask})",
            "    }",
        ]
    if refin:
        ref_poly = _reflect(poly, w)
        return [
            "    for _, b := range data {",
            f"        crc ^= {gtype}(b)",
            "        for i := 0; i < 8; i++ {",
            "            if crc&1 != 0 {",
            f"                crc = (crc >> 1) ^ {_hex(ref_poly, w)}",
            "            } else {",
            "                crc >>= 1",
            "            }",
            "        }",
            "    }",
        ]
    if w < 8:
        # Sub-byte non-reflected: bit-by-bit, MSB first.  The byte-aligned
        # ``b << (w - 8)`` fold is a negative shift count for width < 8,
        # which Go rejects at compile time.
        return [
            "    for _, b := range data {",
            "        for j := 7; j >= 0; j-- {",
            f"            bit := {gtype}((b >> uint(j)) & 1)",
            f"            if (((crc >> {w - 1}) & 1) ^ bit) != 0 {{",
            f"                crc = ((crc << 1) ^ {_hex(poly, w)}) & {mask}",
            "            } else {",
            f"                crc = (crc << 1) & {mask}",
            "            }",
            "        }",
            "    }",
        ]
    return [
        "    for _, b := range data {",
        f"        crc ^= {gtype}(b) << {w - 8}",
        "        for i := 0; i < 8; i++ {",
        f"            if crc&{_hex(1 << (w - 1), w)} != 0 {{",
        f"                crc = (crc << 1) ^ {_hex(poly, w)}",
        "            } else {",
        "                crc <<= 1",
        "            }",
        f"            crc &= {mask}",
        "        }",
        "    }",
    ]


def _self_test_go(names, check, width, gtype, style, docs, goldens) -> list[str]:
    """Emit a Go self-test function returning true on success.

    For a catalogue algorithm ``goldens`` carries four independent
    reference CRCs; the two large inputs are reproduced with
    byte-at-a-time loops (no embedded array).  A custom polynomial
    (``goldens is None``) falls back to the single ``check`` assertion.
    """
    n = names
    if goldens is None:
        return [
            *style.doc_block(docs["self_test"]),
            f"func {n['self_test']}() bool {{",
            f'    return {n["oneshot"]}([]byte("123456789")) == {_hex(check, width)}',
            "}",
        ]
    g = goldens
    return [
        *style.doc_block(docs["self_test"]),
        f"func {n['self_test']}() bool {{",
        f'    if {n["oneshot"]}([]byte("")) != {_hex(g["empty"], width)} {{',
        "        return false",
        "    }",
        f'    if {n["oneshot"]}([]byte("123456789")) != {_hex(g["check"], width)} {{',
        "        return false",
        "    }",
        f"    s := {n['init']}()",
        "    for i := 0; i < 256; i++ {",
        f"        s = {n['update']}(s, []byte{{byte(i)}})",
        "    }",
        f"    if {n['finalize']}(s) != {_hex(g['all_bytes'], width)} {{",
        "        return false",
        "    }",
        f"    s = {n['init']}()",
        "    for i := 0; i < 1024; i++ {",
        f"        s = {n['update']}(s, []byte{{byte((i*167 + 13) & 0xFF)}})",
        "    }",
        f"    if {n['finalize']}(s) != {_hex(g['binary_1k'], width)} {{",
        "        return false",
        "    }",
        "    return true",
        "}",
    ]


def _is_package_doc(header: str) -> bool:
    """True for a header written as the package's doc comment.

    Go's convention: a package doc opens "Package <name>".  Such a header
    (the godoc style's) sits directly on the package clause; any other is
    set apart by a blank line, so it stays an ordinary comment.
    """
    return header.startswith("// Package ")


def combine_go(
    outputs: list[str], stem: str | None = None, header: str | None = None
) -> str:
    """Combine several Go outputs into one ``package crc`` file.

    Go allows exactly one ``package`` clause per file.  With a ``header``
    the file opens with it and the one ``package crc``, and each output
    follows as its banner (whatever precedes its ``package`` clause) and its
    body.  Without one, the first output is kept intact and only the body of
    the rest is appended, which dropped every header but the first (Fable
    2026-12-10 generated-comments review, Finding 3).  Per-symbol table names
    (``_<sym>_table``) keep the merged package collision-free.

    Args:
        outputs: Individual :func:`generate_go` results, one per algorithm.
        stem: Unused; present for signature parity with the C combiner.
        header: The bundle's own header (from
            :meth:`~crcglot.comments.base.CommentStyle.bundle_header`), placed
            ahead of the members; ``None`` for a plain concatenation.

    Returns:
        One valid ``package crc`` Go source string with all algorithms.

    Examples:
        >>> a = generate_go("crc32")
        >>> b = generate_go("crc16-modbus")
        >>> combine_go([a, b]).count("package crc")
        1
    """
    del stem
    if header is None:
        first = outputs[0]
        rest = [o.partition("package crc")[2] for o in outputs[1:]]
        return _gofmt_layout(first.rstrip("\n") + "\n" + "".join(rest))
    members = []
    for o in outputs:
        banner, _sep, body = o.partition("package crc\n")
        parts = [banner.strip("\n"), body.strip("\n")]
        members.append("\n\n".join(p for p in parts if p))
    sep = "\n" if _is_package_doc(header) else "\n\n"
    body = "\n\n".join(members)
    return _gofmt_layout(f"{header}{sep}package crc\n\n{body}")


def generate_go(
    name: str,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "pascal",
) -> str:
    """Look up a CRC algorithm by name and generate Go source for it.

    Thin wrapper around :func:`generate_go_from_entry`; use the latter
    directly when generating from a custom (non-catalogue) algorithm
    spec.

    Raises:
        UnknownAlgorithmError: ``name`` is not in the catalogue (also a
            ``ValueError``); the message suggests close names.
        ValueError: ``variant`` is not available at this width.
    """
    algo = ALGORITHMS.get(name)
    if algo is None:
        raise unknown_algorithm_error(name)
    return generate_go_from_entry(
        name,
        algo,
        symbol=symbol,
        variant=variant,
        comment_style=comment_style,
        naming=naming,
    )


def generate_go_from_entry(
    name: str,
    algo: AlgorithmInfo,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "pascal",
    stem: str | None = None,
    section: bool = False,
) -> str:
    """Generate a Go source file from an :class:`AlgorithmInfo`.

    Args:
        name: Algorithm name (used in comments and as the default
            function-name source).
        algo: Algorithm parameters as a typed :class:`AlgorithmInfo`.
        symbol: Optional override for the generated function name
            (default: ``_func_name(name)``).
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
        Go source code string declaring ``package crc``.
    """
    resolved = resolve_variant("go", algo.width, variant)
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

    naming = naming_convention_for("go", naming)
    base = symbol if symbol else _func_name(stem if stem is not None else name)
    names = crc_function_names(base, naming, is_override=symbol is not None)
    mask = _mask(w)

    if w <= 8:
        gtype = "uint8"
    elif w <= 16:
        gtype = "uint16"
    elif w <= 32:
        gtype = "uint32"
    else:
        gtype = "uint64"

    # Pre-loaded init state for streaming entry.
    init_state = _reflect(init, w) if refin else init

    style = comment_style_for("go", comment_style)
    if section:
        style = style.as_bundle_member()
    provenance = build_prov(
        algo=algo,
        algorithm=name,
        target="go",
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
            f"s := {names['init']}()",
            "for _, chunk := range chunks {  // in message order, e.g. from an io.Reader",
            f"    s = {names['update']}(s, chunk)",
            "}",
            f"crc := {names['finalize']}(s)",
        ),
        oneshot=f"{names['oneshot']}(data)",
        selftest=f"{names['self_test']}()",
        selftest_returns="returns true on success",
    )
    docs = standard_doc_blocks(
        names,
        state_type=gtype,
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
    header = style.file_header(meta, usage)
    lines += header
    if not _is_package_doc("\n".join(header)):
        lines.append("")
    lines.append(f"package crc")
    lines.append(f"")

    if slice8:
        slice_tables = _build_slice8_tables(w, poly, refin)
        lines.append(_format_slice8_tables_go(slice_tables, w, gtype, base))
        lines.append("")
    elif table:
        tbl = _build_table(w, poly, refin)
        lines.append(_format_table_go(tbl, w, gtype, base))
        lines.append("")

    # ----- <init>() -----
    lines += style.doc_block(docs["init"])
    lines.append(f"func {names['init']}() {gtype} {{")
    lines.append(f"    return {_hex(init_state, w)}")
    lines.append(f"}}")
    lines.append("")

    # ----- <update>(state, data) -----
    lines += style.doc_block(docs["update"])
    lines.append(f"func {names['update']}(state {gtype}, data []byte) {gtype} {{")
    lines.append(f"    crc := state")
    if slice8:
        lines.extend(_update_loop_go_slice8(w, refin, gtype, base))
    else:
        lines.extend(_update_loop_go(w, poly, refin, mask, gtype, table, base))
    lines.append(f"    return crc")
    lines.append(f"}}")
    lines.append("")

    # ----- <finalize>(state) -----
    lines += style.doc_block(docs["finalize"])
    lines.append(f"func {names['finalize']}(state {gtype}) {gtype} {{")
    if refout != refin:
        lines.append(f"    // reflect output (refout != refin)")
        lines.append(f"    var reflected {gtype} = 0")
        lines.append(f"    for k := 0; k < {w}; k++ {{")
        lines.append(f"        reflected |= ((state >> k) & 1) << ({w - 1} - k)")
        lines.append(f"    }}")
        lines.append(f"    state = reflected")
    if xorout:
        lines.append(f"    return state ^ {_hex(xorout, w)}")
    else:
        lines.append(f"    return state")
    lines.append(f"}}")
    lines.append("")

    # ----- one-shot wrapper -----
    lines += style.doc_block(docs["oneshot"])
    lines.append(f"func {names['oneshot']}(data []byte) {gtype} {{")
    lines.append(
        f"    return {names['finalize']}({names['update']}({names['init']}(), data))"
    )
    lines.append(f"}}")
    lines.append("")

    # ----- self-test -----
    lines.extend(_self_test_go(names, check, w, gtype, style, docs, goldens))

    return _gofmt_layout("\n".join(lines))
