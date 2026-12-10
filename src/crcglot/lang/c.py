"""C / C++ CRC generator.

Emits a ``(header, source)`` tuple of complete, compilable files.
The header uses the standard ``#ifdef __cplusplus`` ``extern "C"``
guard so the same code drops into both C and C++ projects without
manual name-mangling fix-ups.  The source ``#include``s the header
and emits five functions:

  - ``<fname>_init(void)`` -- return the starting state
  - ``<fname>_update(state, data, len)`` -- feed bytes, return new state
  - ``<fname>_finalize(state)`` -- apply output reflection + xorout
  - ``<fname>(data, len)`` -- one-shot wrapper (init + update + finalize)
  - ``<fname>_self_test(void)`` -- returns 0 if the CRC reproduces its
    independent reference values, 1 otherwise

The streaming API (init / update / finalize) lets embedded firmware
compute a CRC over data that arrives in chunks (large files, network
streams, sensor logs over UART) without buffering everything in
memory.  The one-shot wrapper preserves the simple API for the
common case.  ``_self_test()`` is callable from a downstream test
framework, boot self-check, factory burn-in, or crcglot's CI runner
harness; no ``main()`` is emitted so the file links cleanly alongside
the user's own entry point.

Verified at build time by ``tests.test_c_gen.TestGeneratedCExecutes``
(one-shot path) and ``TestGeneratedCStreaming`` (streaming splittability
invariant) -- write the pair to a tmpdir, synthesize a runner, compile
with ``gcc -std=c99 -Wall -Werror``, assert exit 0.
"""

# ruff: noqa: F541  - f-strings without placeholders used for code alignment

from __future__ import annotations

from typing import Literal

from crcglot._helpers import (
    _build_slice8_tables,
    _build_table,
    _func_name,
    _hex,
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
    DocBlock,
    DocParam,
    ProvInfo,
    UsageExample,
    build_prov,
    comment_style_for,
    standard_doc_blocks,
)
from crcglot.comments.base import CommentStyle


def _c_lit(value: int, width: int) -> str:
    """A width-padded hex literal with the MISRA 7.2 unsigned suffix.

    ``U`` for widths that fit unsigned int on every C99 target (<= 32);
    ``ULL`` for 64-bit so the constant is in range on 32-bit ``long``
    platforms.  Code paths use this; comments keep the bare ``_hex`` form.
    """
    return _hex(value, width) + ("U" if width <= 32 else "ULL")


def _format_table_c(table: list[int], width: int, ctype: str) -> str:
    """Format a lookup table as a C ``static const`` array."""
    hex_w = (width + 3) // 4
    suf = "U" if width <= 32 else "ULL"
    lines = [f"static const {ctype} crc_table[256] = {{"]
    for row in range(0, 256, 8):
        vals = ", ".join(
            f"0x{table[i]:0{hex_w}X}{suf}" for i in range(row, min(row + 8, 256))
        )
        comma = "," if row + 8 < 256 else ""
        lines.append(f"    {vals}{comma}")
    lines.append("};")
    return "\n".join(lines)


def _format_slice8_tables_c(
    tables: list[list[int]],
    width: int,
    ctype: str,
) -> str:
    """Format the 8 slice-by-8 tables as a 2D C ``static const`` array."""
    hex_w = (width + 3) // 4
    suf = "U" if width <= 32 else "ULL"
    lines = [f"static const {ctype} crc_slice_tables[8][256] = {{"]
    for t_idx, table in enumerate(tables):
        lines.append(f"    {{ /* T{t_idx} */")
        for row in range(0, 256, 8):
            vals = ", ".join(
                f"0x{table[i]:0{hex_w}X}{suf}" for i in range(row, min(row + 8, 256))
            )
            comma = "," if row + 8 < 256 else ""
            lines.append(f"        {vals}{comma}")
        comma = "," if t_idx < 7 else ""
        lines.append(f"    }}{comma}")
    lines.append("};")
    return "\n".join(lines)


def _update_loop_c_slice8(w: int, refin: bool, ctype: str) -> list[str]:
    """Emit the per-8-byte slice-by-8 main loop + byte-by-byte tail.

    Variable ``crc`` (of type ``ctype``) is assumed to already hold
    the incoming state.  Processes ``data[0..len-1]`` 8 bytes at a
    time via 8 chained table lookups (the slice tables), then falls
    back to single-byte table-driven via ``crc_slice_tables[0]`` for
    any 1-7 trailing bytes.

    Only valid for w == 32 or w == 64 (only widths where slice-by-8
    has a meaningful equivalent of "fits in a uint64_t chunk").
    """
    if w == 32:
        if refin:
            # Reflected: input loaded little-endian, low byte of state
            # XOR'd with first 4 input bytes, table indices walk from
            # least-significant byte upward (T7..T0).
            return [
                "    while (len >= 8U) {",
                "        uint32_t b03 = (uint32_t)data[0]"
                " | (uint32_t)data[1] << 8"
                " | (uint32_t)data[2] << 16"
                " | (uint32_t)data[3] << 24;",
                "        uint32_t b47 = (uint32_t)data[4]"
                " | (uint32_t)data[5] << 8"
                " | (uint32_t)data[6] << 16"
                " | (uint32_t)data[7] << 24;",
                "        uint32_t xored = crc ^ b03;",
                "        crc = crc_slice_tables[7][ xored        & 0xFFU]"
                " ^ crc_slice_tables[6][(xored >>  8) & 0xFFU]",
                "            ^ crc_slice_tables[5][(xored >> 16) & 0xFFU]"
                " ^ crc_slice_tables[4][(xored >> 24) & 0xFFU]",
                "            ^ crc_slice_tables[3][ b47          & 0xFFU]"
                " ^ crc_slice_tables[2][(b47   >>  8) & 0xFFU]",
                "            ^ crc_slice_tables[1][(b47   >> 16) & 0xFFU]"
                " ^ crc_slice_tables[0][(b47   >> 24) & 0xFFU];",
                "        data += 8;",
                "        len -= 8U;",
                "    }",
                "    while (len > 0U) {",
                "        crc = crc_slice_tables[0][(crc ^ *data) & 0xFFU]"
                " ^ (crc >> 8);",
                "        data++;",
                "        len--;",
                "    }",
            ]
        # Non-reflected w=32: load big-endian, state's top XOR'd with
        # first 4 input bytes' top.  Table-index convention: byte at
        # position k in the chunk uses T[7-k] (k=0 is "most delayed",
        # i.e. the byte that has the most zero-bytes processed after
        # it to reach the end of the chunk).
        return [
            "    while (len >= 8U) {",
            "        uint32_t b03 = (uint32_t)data[0] << 24"
            " | (uint32_t)data[1] << 16"
            " | (uint32_t)data[2] << 8"
            " | (uint32_t)data[3];",
            "        uint32_t b47 = (uint32_t)data[4] << 24"
            " | (uint32_t)data[5] << 16"
            " | (uint32_t)data[6] << 8"
            " | (uint32_t)data[7];",
            "        uint32_t xored = crc ^ b03;",
            "        crc = crc_slice_tables[7][(xored >> 24) & 0xFFU]"
            " ^ crc_slice_tables[6][(xored >> 16) & 0xFFU]",
            "            ^ crc_slice_tables[5][(xored >>  8) & 0xFFU]"
            " ^ crc_slice_tables[4][ xored        & 0xFFU]",
            "            ^ crc_slice_tables[3][(b47   >> 24) & 0xFFU]"
            " ^ crc_slice_tables[2][(b47   >> 16) & 0xFFU]",
            "            ^ crc_slice_tables[1][(b47   >>  8) & 0xFFU]"
            " ^ crc_slice_tables[0][ b47          & 0xFFU];",
            "        data += 8;",
            "        len -= 8U;",
            "    }",
            "    while (len > 0U) {",
            "        uint32_t top = crc >> 24;",
            "        crc = crc_slice_tables[0][(top ^ *data) & 0xFFU] ^ (crc << 8);",
            "        data++;",
            "        len--;",
            "    }",
        ]
    # w == 64
    if refin:
        return [
            "    while (len >= 8U) {",
            "        uint64_t b = (uint64_t)data[0]"
            " | (uint64_t)data[1] << 8"
            " | (uint64_t)data[2] << 16"
            " | (uint64_t)data[3] << 24",
            "                   | (uint64_t)data[4] << 32"
            " | (uint64_t)data[5] << 40"
            " | (uint64_t)data[6] << 48"
            " | (uint64_t)data[7] << 56;",
            "        uint64_t xored = crc ^ b;",
            "        crc = crc_slice_tables[7][ xored        & 0xFFU]"
            " ^ crc_slice_tables[6][(xored >>  8) & 0xFFU]",
            "            ^ crc_slice_tables[5][(xored >> 16) & 0xFFU]"
            " ^ crc_slice_tables[4][(xored >> 24) & 0xFFU]",
            "            ^ crc_slice_tables[3][(xored >> 32) & 0xFFU]"
            " ^ crc_slice_tables[2][(xored >> 40) & 0xFFU]",
            "            ^ crc_slice_tables[1][(xored >> 48) & 0xFFU]"
            " ^ crc_slice_tables[0][(xored >> 56) & 0xFFU];",
            "        data += 8;",
            "        len -= 8U;",
            "    }",
            "    while (len > 0U) {",
            "        crc = crc_slice_tables[0][(crc ^ *data) & 0xFFU] ^ (crc >> 8);",
            "        data++;",
            "        len--;",
            "    }",
        ]
    # Non-reflected w=64.  Same index convention as w=32: byte at
    # position k uses T[7-k].
    return [
        "    while (len >= 8U) {",
        "        uint64_t b = (uint64_t)data[0] << 56"
        " | (uint64_t)data[1] << 48"
        " | (uint64_t)data[2] << 40"
        " | (uint64_t)data[3] << 32",
        "                   | (uint64_t)data[4] << 24"
        " | (uint64_t)data[5] << 16"
        " | (uint64_t)data[6] << 8"
        " | (uint64_t)data[7];",
        "        uint64_t xored = crc ^ b;",
        "        crc = crc_slice_tables[7][(xored >> 56) & 0xFFU]"
        " ^ crc_slice_tables[6][(xored >> 48) & 0xFFU]",
        "            ^ crc_slice_tables[5][(xored >> 40) & 0xFFU]"
        " ^ crc_slice_tables[4][(xored >> 32) & 0xFFU]",
        "            ^ crc_slice_tables[3][(xored >> 24) & 0xFFU]"
        " ^ crc_slice_tables[2][(xored >> 16) & 0xFFU]",
        "            ^ crc_slice_tables[1][(xored >>  8) & 0xFFU]"
        " ^ crc_slice_tables[0][ xored        & 0xFFU];",
        "        data += 8;",
        "        len -= 8U;",
        "    }",
        "    while (len > 0U) {",
        "        uint64_t top = crc >> 56;",
        "        crc = crc_slice_tables[0][(top ^ *data) & 0xFFU] ^ (crc << 8);",
        "        data++;",
        "        len--;",
        "    }",
    ]


def _update_loop_c(
    w: int,
    poly: int,
    refin: bool,
    mask: str,
    table: bool,
    ctype: str,
) -> list[str]:
    """Emit the per-byte main-loop lines for the update function.

    Variable ``crc`` (of the appropriate width type) is assumed to
    already hold the incoming state; this returns only the for-loop
    that consumes ``data[0..len-1]`` and updates ``crc`` in place.
    """
    if table:
        if refin:
            return [
                "    for (size_t i = 0; i < len; i++) {",
                "        crc = crc_table[(crc ^ data[i]) & 0xFFU] ^ (crc >> 8);",
                "    }",
            ]
        # Parenthesize the second operand fully -- gcc's -Wparentheses
        # (in -Wall) rejects ``a ^ b & c`` as ambiguous even though
        # C's precedence rules give the same result.  Embedded devs
        # routinely build with -Wall -Werror, so the generator must
        # produce code that survives that.  (Caught by the execution
        # tests in test_c_gen.py via the -Werror gcc flag.)
        return [
            "    for (size_t i = 0; i < len; i++) {",
            f"        crc = crc_table[((crc >> {w - 8}) ^ data[i]) & 0xFFU] ^ ((crc << 8) & {mask});",
            "    }",
        ]
    if refin:
        ref_poly = _reflect(poly, w)
        return [
            "    for (size_t i = 0; i < len; i++) {",
            "        crc ^= data[i];",
            "        for (int j = 0; j < 8; j++) {",
            "            if ((crc & 1U) != 0U) {",
            f"                crc = (crc >> 1) ^ {_c_lit(ref_poly, w)};",
            "            } else {",
            "                crc >>= 1;",
            "            }",
            "        }",
            "    }",
        ]
    if w < 8:
        # Sub-byte non-reflected: feed each byte bit-by-bit, MSB first.
        # The byte-aligned ``data[i] << (w - 8)`` fold shifts by a negative
        # amount for width < 8 (undefined behaviour in C).
        return [
            "    for (size_t i = 0; i < len; i++) {",
            "        for (int j = 7; j >= 0; j--) {",
            "            unsigned int bit = ((unsigned int)data[i] >> j) & 1U;",
            f"            if (((((unsigned int)(crc >> {w - 1})) & 1U) ^ bit) != 0U) {{",
            f"                crc = (crc << 1) ^ {_c_lit(poly, w)};",
            "            } else {",
            "                crc <<= 1;",
            "            }",
            f"            crc &= {mask};",
            "        }",
            "    }",
        ]
    # Cast to ``ctype`` (not uint8_t) before shifting: for w=64, shifting
    # a uint8_t (promoted to int) by 56 is undefined behaviour because
    # int is only 32 bits.  Casting to the destination type keeps the
    # promotion wide enough to be defined.
    return [
        "    for (size_t i = 0; i < len; i++) {",
        f"        crc ^= ({ctype})data[i] << {w - 8};",
        "        for (int j = 0; j < 8; j++) {",
        f"            if ((crc & {_c_lit(1 << (w - 1), w)}) != 0U) {{",
        f"                crc = (crc << 1) ^ {_c_lit(poly, w)};",
        "            } else {",
        "                crc <<= 1;",
        "            }",
        f"            crc &= {mask};",
        "        }",
        "    }",
    ]


def _self_test_c(names, check: int, width: int, ctype: str, goldens) -> str:
    """Emit a C self-test function returning 0 on success, 1 on failure.

    Designed to be called from a downstream test framework, firmware
    boot self-check, or crcglot's CI runner harness.  We deliberately
    do NOT emit a ``main()`` so the file drops into firmware without
    a symbol collision.

    For a catalogue algorithm ``goldens`` carries four independent
    reference CRCs (see :func:`crcglot._vectors.goldens_for`); the two
    large inputs are reproduced with byte-at-a-time loops so no big array
    is embedded.  For a custom polynomial (``goldens is None``) it falls
    back to the single ``check``-string assertion.
    """
    n = names
    if goldens is None:
        lines = [
            f"int {n['self_test']}(void) {{",
            '    static const uint8_t kCheckInput[] = "123456789";',
            f"    return ({n['oneshot']}(kCheckInput, 9) == {_c_lit(check, width)}) ? 0 : 1;",
            "}",
        ]
        return "\n".join(lines)
    g = goldens
    lines = [
        f"int {n['self_test']}(void) {{",
        '    static const uint8_t kCheckInput[] = "123456789";',
        "    int failed = 0;",
        f"    if ({n['oneshot']}(kCheckInput, 0) != {_c_lit(g['empty'], width)}) {{",
        "        failed = 1;",
        "    }",
        f"    if ({n['oneshot']}(kCheckInput, 9) != {_c_lit(g['check'], width)}) {{",
        "        failed = 1;",
        "    }",
        "    {",
        f"        {ctype} s = {n['init']}();",
        "        for (unsigned int i = 0U; i < 256U; i++) {",
        "            uint8_t b = (uint8_t)i;",
        f"            s = {n['update']}(s, &b, 1);",
        "        }",
        f"        if ({n['finalize']}(s) != {_c_lit(g['all_bytes'], width)}) {{",
        "            failed = 1;",
        "        }",
        "    }",
        "    {",
        f"        {ctype} s = {n['init']}();",
        "        for (unsigned int i = 0U; i < 1024U; i++) {",
        "            uint8_t b = (uint8_t)(((i * 167U) + 13U) & 0xFFU);",
        f"            s = {n['update']}(s, &b, 1);",
        "        }",
        f"        if ({n['finalize']}(s) != {_c_lit(g['binary_1k'], width)}) {{",
        "            failed = 1;",
        "        }",
        "    }",
        "    return (failed != 0) ? 1 : 0;",
        "}",
    ]
    return "\n".join(lines)


#: Opt-out macro: define it to omit the linkable provenance record on a
#: toolchain that lacks section garbage collection (so the bytes would
#: otherwise always ship).  See :func:`_provenance_decl_c`.
_PROV_GUARD = "CRCGLOT_NO_PROVENANCE"

#: Field order of the emitted ``crcglot_provenance_t`` (mirrors ProvInfo).
_PROV_FIELDS = ("version", "command")

_PROV_TYPE_DOC = "Where generated CRC code came from, as linkable strings."
_PROV_FIELD_DOCS = {
    "version": "The crcglot release that generated the code.",
    "command": "The crcglot command that regenerates the file.",
}


def _c_string(value: str) -> str:
    """``value`` as a C string literal (a custom's ``desc=`` may carry quotes)."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _provenance_decl_c(base: str, style: CommentStyle) -> list[str]:
    """The ``.h`` side of the linkable provenance record.

    Emits the shared ``crcglot_provenance_t`` struct type (behind a one-shot
    guard so a bundle of concatenated headers defines it once) and this
    symbol's ``extern`` declaration.  The whole thing is wrapped in
    ``CRCGLOT_NO_PROVENANCE`` so a toolchain without section GC can compile it
    out.  Because the record is a *public* symbol, it never trips
    ``-Wunused-const-variable`` (the compiler must emit it); a linker with
    ``--gc-sections`` drops it when nothing references it.  Each part is
    documented in the requested style, like the functions: undocumented, the
    record was ten doxygen warnings per file (Fable 2026-12-10
    generated-comments review, Finding 9).
    """
    members: list[str] = []
    for field in _PROV_FIELDS:
        members += style.doc_block(DocBlock(_PROV_FIELD_DOCS[field]), indent=4)
        members.append(f"    const char *{field};")
    record_doc = DocBlock(
        f"Provenance of this file's {base} functions: the crcglot release and "
        f"command that generated them. Define {_PROV_GUARD} to omit it."
    )
    return [
        f"#ifndef {_PROV_GUARD}",
        "#ifndef CRCGLOT_PROVENANCE_T_DEFINED",
        "#define CRCGLOT_PROVENANCE_T_DEFINED",
        *style.doc_block(DocBlock(_PROV_TYPE_DOC)),
        "typedef struct {",
        *members,
        "} crcglot_provenance_t;",
        "#endif",
        *style.doc_block(record_doc),
        f"extern const crcglot_provenance_t {base}_provenance;",
        "#endif",
    ]


def _provenance_def_c(base: str, prov: ProvInfo) -> list[str]:
    """The ``.c`` side: the ``const`` definition, designated-initializer style.

    The same version and command the comment block shows, so firmware that
    reports the record over a diagnostic channel reports the exact request.
    Guarded by ``CRCGLOT_NO_PROVENANCE`` to match the declaration.
    """
    values = {"version": prov.version, "command": prov.command}
    width = max(len(field) for field in _PROV_FIELDS)
    body = [
        f"    .{field:<{width}} = {_c_string(values[field])}," for field in _PROV_FIELDS
    ]
    return [
        f"#ifndef {_PROV_GUARD}",
        f"const crcglot_provenance_t {base}_provenance = {{",
        *body,
        "};",
        "#endif",
    ]


def _header_c(base, names, ctype, style, meta, usage, docs) -> str:
    """Emit the ``.h`` header: file overview + per-prototype doc comments.

    Pulls in ``<stdint.h>`` and ``<stddef.h>`` so the implementation ``.c``
    only needs ``#include "<base>.h"``.  The full API documentation lives
    here (above the prototypes, where a C consumer reads it); the ``.c``
    carries only the file overview.  The include guard derives from
    ``base`` (the snake stem) so it stays stable regardless of the
    function-naming convention.
    """
    guard = f"{base.upper()}_H"
    lines: list[str] = []
    lines += style.file_header(meta, usage)
    lines += [
        f"#ifndef {guard}",
        f"#define {guard}",
        f"",
        f"#include <stdint.h>",
        f"#include <stddef.h>",
        f"",
        f"#ifdef __cplusplus",
        f'extern "C" {{',
        f"#endif",
        f"",
    ]
    lines += style.doc_block(docs["init"])
    lines.append(f"{ctype} {names['init']}(void);")
    lines.append("")
    lines += style.doc_block(docs["update"])
    lines.append(
        f"{ctype} {names['update']}({ctype} state, const uint8_t *data, size_t len);"
    )
    lines.append("")
    lines += style.doc_block(docs["finalize"])
    lines.append(f"{ctype} {names['finalize']}({ctype} state);")
    lines.append("")
    lines += style.doc_block(docs["oneshot"])
    lines.append(f"{ctype} {names['oneshot']}(const uint8_t *data, size_t len);")
    lines.append("")
    lines += style.doc_block(docs["self_test"])
    lines.append(f"int {names['self_test']}(void);")
    lines.append("")
    lines += _provenance_decl_c(base, style)
    lines += [
        f"",
        f"#ifdef __cplusplus",
        f"}}",
        f"#endif",
        f"",
        f"#endif /* {guard} */",
    ]
    return "\n".join(lines)


def combine_c(
    outputs: list[tuple[str, str]],
    stem: str | None = None,
    header: str | None = None,
) -> tuple[str, str]:
    """Combine several C ``(header, source)`` outputs into one .h + one .c.

    The combined header concatenates each algorithm's header verbatim --
    each carries its own ``#ifndef <SYM>_H`` guard, and duplicate
    ``<stdint.h>`` / ``<stddef.h>`` includes (themselves guarded) and
    sequential ``extern "C"`` blocks are harmless.

    The combined source is the catch: each generated source begins with
    ``#include "<fname>.h"`` naming ITS OWN per-symbol header, which is not
    written in combined mode (only the one merged ``<stem>.h`` is).  So
    strip that self-include from each source and prepend a single
    ``#include "<stem>.h"``.  Per-symbol table names
    (``crcglot_table_<symbol>``) and symbol-qualified functions mean the
    merged translation unit has no name collisions.

    Args:
        outputs: ``(header, source)`` pairs from :func:`generate_c`, one
            per algorithm.
        stem: Output file stem; the combined ``.c`` does
            ``#include "<stem>.h"``.  Defaults to ``"crcglot"`` (used for
            stdout, where no file stem is supplied).
        header: The bundle's own header (from
            :meth:`~crcglot.comments.base.CommentStyle.bundle_header`), placed
            at the top of both files; ``None`` for a plain concatenation.

    Returns:
        ``(combined_header, combined_source)``.

    Examples:
        >>> a = generate_c("crc32")
        >>> b = generate_c("crc16-modbus")
        >>> assert a is not None and b is not None
        >>> _h, src = combine_c([a, b], stem="bundle")
        >>> src.count('#include "bundle.h"')
        1
    """
    stem = stem or "crcglot"
    lead = [header] if header else []
    combined_header = "\n\n".join([*lead, *(h for h, _ in outputs)])
    bodies = []
    for _header, source in outputs:
        kept = [
            ln
            for ln in source.split("\n")
            if not (ln.startswith('#include "') and ln.endswith('.h"'))
        ]
        bodies.append("\n".join(kept).strip("\n"))
    include = f'#include "{stem}.h"'
    combined_source = "\n\n".join([*lead, include, *bodies]) + "\n"
    return combined_header, combined_source


def generate_c(
    name: str,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
) -> tuple[str, str]:
    """Look up a CRC algorithm by name and generate a C .h + .c pair.

    Thin wrapper around :func:`generate_c_from_entry`; use the latter
    directly when generating from a custom (non-catalogue) algorithm spec.

    Raises:
        UnknownAlgorithmError: ``name`` is not in the catalogue (also a
            ``ValueError``); the message suggests close names.
        ValueError: ``variant`` is not available at this width.
    """
    algo = ALGORITHMS.get(name)
    if algo is None:
        raise unknown_algorithm_error(name)
    return generate_c_from_entry(
        name,
        algo,
        symbol=symbol,
        variant=variant,
        comment_style=comment_style,
        naming=naming,
    )


def generate_c_from_entry(
    name: str,
    algo: AlgorithmInfo,
    symbol: str | None = None,
    variant: Literal["auto", "bitwise", "table", "slice8"] = "auto",
    comment_style: str = "plain",
    naming: str = "snake",
    stem: str | None = None,
    section: bool = False,
) -> tuple[str, str]:
    """Generate a C ``.h`` + ``.c`` pair from an :class:`AlgorithmInfo`.

    Returns a ``(header, source)`` tuple of complete, compilable files.
    The source emits the streaming triple (init / update / finalize),
    a one-shot wrapper, and a self-test -- see module docstring for
    details.

    Args:
        name: Algorithm name (used in comments + ``_self_test`` input
            data; pass a meaningful descriptor when generating from
            custom params).
        algo: Algorithm parameters as a typed :class:`AlgorithmInfo`.
        symbol: Optional override for the generated function name
            (default: ``_func_name(name)``).  Header filename and
            include guard derive from the symbol so the generated
            header references match.
        stem: Optional identifier-base override (cased per ``naming``,
            unlike the verbatim ``symbol``); ``name`` still labels the code.
        variant: Implementation shape -- ``"auto"`` (default -- fastest valid), ``"bitwise"``
            (smallest code, generally slowest), ``"table"`` (one 256-entry
            table, in between), or ``"slice8"`` (8 tables, generally
            fastest on large buffers; requires ``algo.width`` to be 32 or
            64).  Speed varies with compiler and processor.
        section: Render the file header as a plain section banner with no
            reproduce block: this CRC is one member of a bundle, whose own
            header (set by the combiner) covers the file.

    Returns:
        ``(header_source, impl_source)`` tuple of strings.
    """
    resolved = resolve_variant("c", algo.width, variant)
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

    naming = naming_convention_for("c", naming)
    base = symbol if symbol else _func_name(stem if stem is not None else name)
    names = crc_function_names(base, naming, is_override=symbol is not None)
    mask = _c_lit((1 << w) - 1, w)

    if w <= 8:
        ctype = "uint8_t"
    elif w <= 16:
        ctype = "uint16_t"
    elif w <= 32:
        ctype = "uint32_t"
    else:
        ctype = "uint64_t"

    # Pre-loaded init state: matches the value the main loop expects
    # on entry.  Reflected algorithms enter the loop with the reflection
    # of the textbook init; non-reflected use the textbook init directly.
    init_state = _reflect(init, w) if refin else init

    style = comment_style_for("c", comment_style)
    if section:
        style = style.as_bundle_member()
    provenance = build_prov(
        algo=algo,
        algorithm=name,
        target="c",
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
            "uint8_t buf[256];",
            "size_t n;",
            f"{ctype} s = {names['init']}();",
            "while ((n = fread(buf, 1, sizeof buf, fp)) > 0) {",
            f"    s = {names['update']}(s, buf, n);",
            "}",
            f"{ctype} crc = {names['finalize']}(s);",
        ),
        oneshot=f"{names['oneshot']}(data, len)",
        selftest=f"{names['self_test']}()",
        selftest_returns="returns 0 on success",
    )
    docs = standard_doc_blocks(
        names,
        state_type=ctype,
        data_params=(
            DocParam("data", "pointer to the next chunk of message bytes."),
            DocParam("len", "number of bytes in this chunk."),
        ),
        oneshot_params=(
            DocParam("data", "pointer to the message bytes."),
            DocParam("len", "number of bytes available at data."),
        ),
        selftest_returns="0",
        refin=refin,
        refout=refout,
        xorout=xorout,
        independent_refs=goldens is not None,
        update_example=usage.streaming,
    )

    lines: list[str] = []
    lines += style.file_header(meta, usage)
    lines.append(f'#include "{base}.h"')
    lines.append(f"")
    if slice8:
        slice_tables = _build_slice8_tables(w, poly, refin)
        lines.append(_format_slice8_tables_c(slice_tables, w, ctype))
        lines.append("")
    elif table:
        tbl = _build_table(w, poly, refin)
        lines.append(_format_table_c(tbl, w, ctype))
        lines.append("")

    # ----- <init>() -----
    lines.append(f"{ctype} {names['init']}(void) {{")
    lines.append(f"    return {_c_lit(init_state, w)};")
    lines.append(f"}}")
    lines.append("")

    # ----- <update>(state, data, len) -----
    lines.append(
        f"{ctype} {names['update']}({ctype} state, const uint8_t *data, size_t len) {{"
    )
    lines.append(f"    {ctype} crc = state;")
    if slice8:
        lines.extend(_update_loop_c_slice8(w, refin, ctype))
    else:
        lines.extend(_update_loop_c(w, poly, refin, mask, table, ctype))
    lines.append(f"    return crc;")
    lines.append(f"}}")
    lines.append("")

    # ----- <finalize>(state) -----
    lines.append(f"{ctype} {names['finalize']}({ctype} state) {{")
    if refout != refin:
        lines.append(f"    /* reflect output (refout != refin) */")
        lines.append(f"    {ctype} reflected = 0U;")
        lines.append(f"    for (int k = 0; k < {w}; k++) {{")
        lines.append(f"        reflected |= ((state >> k) & 1U) << ({w - 1} - k);")
        lines.append("    }")
        lines.append(f"    state = reflected;")
    if xorout:
        lines.append(f"    return state ^ {_c_lit(xorout, w)};")
    else:
        lines.append(f"    return state;")
    lines.append(f"}}")
    lines.append("")

    # ----- one-shot wrapper -----
    lines.append(f"{ctype} {names['oneshot']}(const uint8_t *data, size_t len) {{")
    lines.append(
        f"    return {names['finalize']}({names['update']}({names['init']}(), data, len));"
    )
    lines.append(f"}}")
    lines.append("")

    # ----- self-test -----
    lines.append(_self_test_c(names, check, w, ctype, goldens))
    lines.append("")

    # ----- linkable provenance record (stripped by --gc-sections if unused) -----
    lines += _provenance_def_c(base, provenance)

    header = _header_c(base, names, ctype, style, meta, usage, docs)
    source = "\n".join(lines)
    # Namespace the lookup tables per symbol so multiple generated units
    # (different algorithms, or one algorithm in several variants) link
    # into one program without colliding.  The emitters use the fixed
    # placeholders ``crc_table`` / ``crc_slice_tables``; rewrite them to
    # ``crcglot_table_<symbol>`` / ``crcglot_slice_<symbol>`` at this single
    # assembly point.  (The tables are file-static, so distinct .c units
    # already don't clash at link time -- but a unique name keeps the
    # symbols unambiguous in a debugger / single-TU build too.)  Slice
    # first; ``crc_table`` is not a substring of ``crc_slice_tables``.
    source = source.replace("crc_slice_tables", f"crcglot_slice_{base}")
    source = source.replace("crc_table", f"crcglot_table_{base}")
    return header, source
