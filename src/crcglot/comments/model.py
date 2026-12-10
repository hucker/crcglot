"""Structured documentation model shared by every comment style.

The generators describe their output as data -- algorithm parameters
(:class:`AlgoMeta`), a usage example (:class:`UsageExample`), and a doc block
per function (:class:`DocBlock`) -- and a style renders it.  The invariant
prose (what the five functions' docs *say*) is authored once in
:func:`standard_doc_blocks`, so every language reads identically in spirit and
a new style reuses the wording verbatim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from crcglot.catalogue import AlgorithmInfo


@dataclass(frozen=True)
class ProvInfo:
    """How to regenerate a file: the producing release and the exact command.

    ``command`` is the ``crcglot`` invocation that reproduces the file, every
    choice spelled out so a later release's defaults cannot change it: the
    resolved variant as its flag (``--small`` / ``--table`` / ``--slice8``,
    never ``--fast``), ``--comment`` and ``--naming`` always, ``name=`` /
    ``symbol=`` only when the request set them, and a custom polynomial as
    ``--custom width=... xorout=...``.  It replaced a list of ``key: value``
    fields whose ``symbol:`` held a base name rather than what the CLI's
    ``symbol=`` means, so feeding the block back produced a different file.

    ``version`` is the crcglot release that produced the file (``crcglot
    .__version__``).  It is included deliberately: generators change between
    releases (a fixed reflection bug, a new variant), so without it a reader
    cannot tell which crcglot emitted a given file or whether regenerating
    would change it.  The cost is that bumping crcglot re-diffs the block in
    every generated file and EXAMPLES cell, which is the truthful record that
    the producing version moved.
    """

    version: str
    command: str


def _tool_version() -> str:
    """The installed crcglot version, for the provenance block.

    Read lazily (function-local import) so building the model never triggers a
    package-import cycle, and resolved through ``crcglot.__version__`` so there
    is a single source of truth shared with ``crcglot version``.
    """
    import crcglot

    return crcglot.__version__


#: The CLI flag that selects each resolved variant.
_VARIANT_FLAG = {"bitwise": "--small", "table": "--table", "slice8": "--slice8"}

#: Characters a command token may carry without quoting in bash, zsh,
#: PowerShell or cmd.
_PLAIN_TOKEN = re.compile(r"[A-Za-z0-9_.,:/=+-]+")


def _shell_token(token: str) -> str:
    """``token``, quoted only when a shell would otherwise split or expand it.

    Double quotes when that is safe in every common shell; POSIX single quotes
    for the rare value that carries a quote, ``$``, backtick, backslash or
    ``!``.
    """
    if _PLAIN_TOKEN.fullmatch(token):
        return token
    if not any(c in token for c in '"$`\\!'):
        return f'"{token}"'
    return "'" + token.replace("'", "'\"'\"'") + "'"


def _custom_tokens(algo: AlgorithmInfo) -> list[str]:
    """The ``--custom`` parameter tokens that rebuild ``algo``.

    ``desc=`` is added only when the description is not the one
    :func:`~crcglot.custom_algorithm` derives from the parameters, because the
    CLI derives the same one when ``desc=`` is absent.
    """
    from crcglot._helpers import _hex
    from crcglot.catalogue import custom_algorithm

    w = algo.width
    tokens = [
        "--custom",
        f"width={w}",
        f"poly={_hex(algo.poly, w)}",
        f"init={_hex(algo.init, w)}",
        f"refin={str(algo.refin).lower()}",
        f"refout={str(algo.refout).lower()}",
        f"xorout={_hex(algo.xorout, w)}",
    ]
    derived = custom_algorithm(
        width=w,
        poly=algo.poly,
        init=algo.init,
        refin=algo.refin,
        refout=algo.refout,
        xorout=algo.xorout,
    ).desc
    if algo.desc != derived:
        tokens.append(f"desc={algo.desc}")
    return tokens


def reproduce_command(
    *,
    algo: AlgorithmInfo,
    algorithm: str,
    target: str,
    variant: str,
    comment: str,
    naming: str,
    name: str | None = None,
    symbol: str | None = None,
) -> str:
    """The ``crcglot`` command that regenerates one file.

    Args:
        algo: The algorithm generated: a catalogue entry or a custom record.
        algorithm: The name the generator was given (the catalogue name, or
            the display name of a custom).
        target: The target language code.
        variant: The canonical resolved variant (``bitwise`` / ``table`` /
            ``slice8``), never ``"auto"``.
        comment: The comment style.
        naming: The resolved naming convention.
        name: The ``name=`` stem the request set, if any.
        symbol: The verbatim ``symbol=`` identifier the request set, if any.

    Returns:
        One shell line, e.g. ``crcglot c crc32 --table --comment=plain
        --naming=snake``.

    Examples:
        >>> from crcglot import ALGORITHMS
        >>> reproduce_command(algo=ALGORITHMS["crc32"], algorithm="crc32",
        ...                   target="go", variant="slice8", comment="plain",
        ...                   naming="pascal", symbol="crc32")
        'crcglot go crc32 --slice8 --comment=plain --naming=pascal symbol=crc32'
    """
    from crcglot._helpers import _func_name
    from crcglot.catalogue import ALGORITHMS

    if ALGORITHMS.get(algorithm) == algo:
        tokens = ["crcglot", target, algorithm]
    else:
        tokens = ["crcglot", target, *_custom_tokens(algo)]
        # A custom's display name is its identifier base unless name= says
        # otherwise; "crc_custom" is what the CLI uses when given none.
        if name is None and algorithm != "crc_custom":
            name = algorithm
    tokens += [_VARIANT_FLAG[variant], f"--comment={comment}", f"--naming={naming}"]
    if name is not None:
        tokens.append(f"name={_func_name(name)}")
    if symbol is not None:
        tokens.append(f"symbol={symbol}")
    return " ".join(_shell_token(t) for t in tokens)


def bundle_command(
    *,
    target: str,
    algorithms: list[str],
    variants: list[str],
    comment: str,
    naming: str,
    name: str | None = None,
) -> str:
    """The ``crcglot`` command that regenerates a multi-CRC file (a bundle).

    One variant flag covers the bundle.  When every member resolved to the
    same variant that flag is named; when they differ (``auto`` picking
    slice-by-8 for a 32-bit member and a table for an 8-bit one) only
    ``--fast`` asks for the same mix, so the command says ``--fast``.

    Args:
        target: The target language code.
        algorithms: The catalogue names, in file order.
        variants: Each member's resolved variant, in the same order.
        comment: The comment style.
        naming: The resolved naming convention.
        name: The ``name=`` stem the request set, if any.

    Returns:
        One shell line.

    Examples:
        >>> bundle_command(target="rust", algorithms=["crc32", "crc8"],
        ...                variants=["slice8", "table"], comment="plain",
        ...                naming="snake")
        'crcglot rust crc32 crc8 --fast --comment=plain --naming=snake'
    """
    from crcglot._helpers import _func_name

    flags = {_VARIANT_FLAG[v] for v in variants}
    flag = flags.pop() if len(flags) == 1 else "--fast"
    tokens = ["crcglot", target, *algorithms, flag]
    tokens += [f"--comment={comment}", f"--naming={naming}"]
    if name is not None:
        tokens.append(f"name={_func_name(name)}")
    return " ".join(_shell_token(t) for t in tokens)


def build_prov(
    *,
    algo: AlgorithmInfo,
    algorithm: str,
    target: str,
    variant: str,
    comment: str,
    naming: str,
    name: str | None = None,
    symbol: str | None = None,
    version: str | None = None,
) -> ProvInfo:
    """Build the :class:`ProvInfo` for a generation.

    Every generator calls this with its own request, so the command is built
    in one place.  Provenance is always built (the block is always on).

    Args:
        algo: The algorithm generated: a catalogue entry or a custom record.
        algorithm: The name the generator was given.
        target: The target language code.
        variant: The canonical resolved variant (``bitwise`` / ``table`` /
            ``slice8``), never the raw flag or ``"auto"``.
        comment: The comment style.
        naming: The resolved naming convention.
        name: The ``name=`` stem the request set (the generator's ``stem``).
        symbol: The verbatim ``symbol=`` identifier the request set.
        version: The crcglot version to stamp; defaults to the installed
            ``crcglot.__version__``.  Pass an explicit value only to pin the
            stamp (e.g. in a test).

    Returns:
        A populated :class:`ProvInfo`.
    """
    return ProvInfo(
        version=version if version is not None else _tool_version(),
        command=reproduce_command(
            algo=algo,
            algorithm=algorithm,
            target=target,
            variant=variant,
            comment=comment,
            naming=naming,
            name=name,
            symbol=symbol,
        ),
    )


@dataclass(frozen=True)
class AlgoMeta:
    """Algorithm parameters, for the file-header overview."""

    name: str
    desc: str
    width: int
    poly: int
    init: int
    refin: bool
    refout: bool
    xorout: int
    check: int
    variant: str
    #: Resolved generation provenance, emitted as a block when ``--prov`` /
    #: ``prov=True`` is requested; ``None`` (the default) emits nothing, so
    #: existing output is byte-unchanged.
    provenance: ProvInfo | None = None
    #: True for a custom (non-catalogue) polynomial.  Drives the header's
    #: origin line: a custom's parameters come from the caller, so it gets a
    #: scoped line instead of a catalogue source.
    custom: bool = False
    #: Where a catalogue entry's parameters come from (``AlgorithmInfo.source``).
    #: The origin line names it, so an entry reveng does not list is never
    #: credited to reveng.
    source: str = "reveng"


#: When to run the self-test and what it catches, for a compiled target.  A
#: generator for any other kind of target passes its own: the header's Verify
#: line and the self-test's doc comment both print it, so the two cannot
#: disagree (Fable 2026-12-10 generated-comments review, Finding 11, found
#: "toolchain ... compiler / endianness" in the Python, Lua and TypeScript
#: headers).
DEFAULT_SELFTEST_ADVICE = (
    "run it once on your toolchain to catch a compiler / endianness / width mismatch."
)


@dataclass(frozen=True)
class UsageExample:
    """Language-specific usage snippets for the file header.

    ``streaming`` is a list of code lines (no comment prefix) showing the
    init -> update -> finalize sequence, with ``update`` inside a loop over
    the message's chunks: a single ``update`` call would read as "pass the
    whole message once", which is the one thing streaming exists to avoid.
    The same lines are the ``update`` doc block's example.  ``oneshot`` /
    ``selftest`` are the call expressions; ``caveats`` are extra notes
    (signed-int, one-byte update, ...).  ``per_byte`` marks a target whose
    ``update`` takes exactly one byte (Verilog), so the header describes
    bytes, not chunks.  ``selftest_advice`` says when to run the self-test
    and what that catches on this target (see
    :data:`DEFAULT_SELFTEST_ADVICE`).
    """

    streaming: tuple[str, ...]
    oneshot: str
    selftest: str
    selftest_returns: str
    caveats: tuple[str, ...] = ()
    per_byte: bool = False
    selftest_advice: str = ""

    def __post_init__(self) -> None:
        if not self.selftest_advice:
            object.__setattr__(self, "selftest_advice", DEFAULT_SELFTEST_ADVICE)


@dataclass(frozen=True)
class DocParam:
    name: str
    text: str


@dataclass(frozen=True)
class DocBlock:
    """Documentation for one generated function.

    ``symbol`` is the function's own emitted name (e.g. ``crc32_update``).
    Most styles ignore it; godoc needs it because Go's convention is that a
    doc comment opens with the identifier it documents.

    ``predicate`` is the summary rewritten to follow the function's name
    ("returns the initial CRC state ..."), for styles whose convention opens
    a doc with the identifier.  Lowercasing the imperative ``summary`` there
    reads "Crc32Init return ...", so the third-person form is authored
    beside it.

    ``example`` is code lines (no comment prefix) that each style renders as
    its native example block, after the notes.  Only ``update`` carries one:
    it is the function whose use, a loop, the signature cannot show.

    ``returns_type`` is the return type as the target language spells it, for
    styles that state it in prose (numpydoc's Returns entry); empty when the
    generator does not supply one.
    """

    summary: str
    params: tuple[DocParam, ...] = ()
    returns: str | None = None
    returns_type: str = ""
    notes: tuple[str, ...] = ()
    symbol: str = ""
    example: tuple[str, ...] = ()
    predicate: str = ""


# The invariant wording, authored once.  Generators supply only the
# language-specific param names / notes via ``standard_doc_blocks``.
_CALL_ORDER = (
    "For each message, call init once, then update once per chunk in message "
    "order (passing in the state the previous call returned), then finalize "
    "once.  How the message is split into chunks does not change the result: "
    "it equals the one-shot over the whole message."
)

#: The same contract for a target whose ``update`` takes exactly one byte
#: (Verilog): there are no chunks and no choice of split.
_CALL_ORDER_PER_BYTE = (
    "For each message, call init once, then update once per message byte in "
    "order (passing in the state the previous call returned), then finalize once."
)


#: ``finalize``'s wording per ``(reflects, xors)`` shape: the imperative
#: summary, then the same sentence as a predicate that follows the function's
#: name (see :attr:`DocBlock.predicate`).
_FINALIZE_WORDING: dict[tuple[bool, bool], tuple[str, str]] = {
    (True, True): (
        "Reflect the CRC and apply the final XOR to produce the result.",
        "reflects the CRC and applies the final XOR to produce the result.",
    ),
    (True, False): (
        "Reflect the CRC to produce the final result.",
        "reflects the CRC to produce the final result.",
    ),
    (False, True): (
        "Apply the final XOR to produce the CRC.",
        "applies the final XOR to produce the CRC.",
    ),
    (False, False): (
        "Return the finished CRC; this algorithm applies no final transform.",
        "returns the finished CRC; this algorithm applies no final transform.",
    ),
}


def _finalize_wording(refin: bool, refout: bool, xorout: int) -> tuple[str, str]:
    """Describe what ``finalize`` actually does for these parameters.

    The body emitted by every generator reflects only ``if refout != refin``
    and XORs only ``if xorout != 0``, so a single hardcoded summary mislabels
    the common cases (almost no catalogue algorithm reflects in finalize, and
    most have ``xorout == 0``, making finalize a no-op).  This selects wording
    matching the four possible shapes.

    Args:
        refin: Whether input bytes are reflected.
        refout: Whether the output is reflected.
        xorout: The final XOR mask (``0`` means no final XOR).

    Returns:
        ``(summary, predicate)`` for the ``finalize`` doc block.

    Examples:
        >>> _finalize_wording(refin=True, refout=True, xorout=0)[0]
        'Return the finished CRC; this algorithm applies no final transform.'
        >>> _finalize_wording(refin=True, refout=True, xorout=0xFFFFFFFF)[1]
        'applies the final XOR to produce the CRC.'
    """
    return _FINALIZE_WORDING[(refout != refin, xorout != 0)]


#: Default self-test ``inputs`` note: the four-vector regime the
#: table-driven / software targets use.  The two large inputs exercise
#: the byte lookup table, so they only make sense where a table exists.
#: Table-less targets (Verilog / VHDL, bitwise) override this via
#: ``selftest_inputs_note`` -- there is no table to corrupt, so the big
#: vectors add no coverage and only the empty edge case is worth adding.
DEFAULT_SELFTEST_INPUTS_NOTE = (
    "Catalogue algorithms check four fixed inputs (the empty string, "
    '"123456789", all 256 byte values, and a 1 KiB pattern); the two '
    "large inputs are regenerated with a byte-at-a-time loop, so no "
    "big array is embedded.  The references come from two independent "
    "engines that had to agree."
)

#: Self-test ``inputs`` note for the bitwise, table-less targets (Verilog /
#: VHDL).  They check two fixed inputs -- the empty string and the reveng
#: check value.  The all-bytes and 1 KiB vectors are a table-coverage tool,
#: so they are dropped here; the empty input is kept because it exercises a
#: distinct path (init then finalize, no update iterations).
HDL_SELFTEST_INPUTS_NOTE = (
    'Checks two fixed inputs -- the empty string and "123456789" -- against '
    "references from two independent engines that had to agree.  These targets "
    "are bitwise with no lookup table, so the larger table-coverage vectors the "
    "software targets use are omitted; the empty input still exercises the "
    "init-then-finalize path with no message bytes."
)

#: Self-test ``inputs`` note for a custom (non-catalogue) polynomial, on any
#: target.  A custom has no independently-generated goldens (the independent
#: engines only cover the catalogue), so its self-test checks a single value
#: crcglot computed itself -- say exactly that instead of the catalogue
#: wording, which would overclaim independence.
CUSTOM_SELFTEST_INPUTS_NOTE = (
    "A custom polynomial has no independent reference, so this checks a "
    'single "123456789" value computed by crcglot itself.  That still '
    "catches a mismatch on your platform, but unlike a catalogue algorithm "
    "it cannot catch an error shared by the generator and this code."
)


def standard_doc_blocks(
    names: dict[str, str],
    *,
    state_type: str,
    data_params: tuple[DocParam, ...],
    selftest_returns: str,
    refin: bool,
    refout: bool,
    xorout: int,
    extra_notes: dict[str, tuple[str, ...]] | None = None,
    oneshot_params: tuple[DocParam, ...] | None = None,
    selftest_inputs_note: str = DEFAULT_SELFTEST_INPUTS_NOTE,
    independent_refs: bool = True,
    update_example: tuple[str, ...] = (),
    per_byte: bool = False,
    return_types: dict[str, str] | None = None,
    selftest_advice: str = DEFAULT_SELFTEST_ADVICE,
) -> dict[str, DocBlock]:
    """Build the five standard :class:`DocBlock`s for a generated algorithm.

    Args:
        names: The emitted identifier for each role, keyed
            ``oneshot|init|update|finalize|self_test`` (already cased per the
            target's naming convention -- see
            :func:`crcglot._helpers.crc_function_names`).
        state_type: How to name the running-CRC type in prose (e.g.
            ``"uint32_t"``, ``"int"``).
        data_params: The non-``state`` parameters of ``update``, in order
            (e.g. C ``(data, len)``; Verilog ``(byte_in,)``), described as
            one chunk of the message, not the whole of it.
        selftest_returns: e.g. ``"0 on success, 1 on failure"`` /
            ``"true on success"``.
        refin: Whether input bytes are reflected -- selects the ``finalize``
            summary wording (see :func:`_finalize_wording`).
        refout: Whether the output is reflected.
        xorout: The final XOR mask (``0`` means finalize applies no XOR).
        extra_notes: Optional per-function extra ``notes`` keyed by
            ``init|update|finalize|oneshot|self_test``.
        oneshot_params: The one-shot's parameters, which take the whole
            message where ``update`` takes one chunk of it.  Defaults to
            ``data_params``.
        independent_refs: True (default) when the self-test values are the
            independently-generated catalogue goldens.  Pass False for a
            custom polynomial: its single check value is crcglot-computed, so
            the self-test wording must not claim independent references, and
            ``selftest_inputs_note`` is replaced with the scoped custom note.
        update_example: Code lines for ``update``'s example block; pass the
            generator's :attr:`UsageExample.streaming` so the doc block and
            the file header show the same loop.
        per_byte: True when ``update`` takes exactly one byte (Verilog), so
            the calling contract and the one-shot describe bytes, not chunks.
        return_types: Each function's return type as the language spells it,
            keyed like the result, for styles that state it in prose
            (numpydoc's Returns entry).
        selftest_advice: When to run the self-test and what it catches; pass
            the generator's :attr:`UsageExample.selftest_advice` so the
            self-test's doc and the file header agree.

    Returns:
        Dict keyed by ``init|update|finalize|oneshot|self_test``.
    """
    notes = extra_notes or {}
    call_order = _CALL_ORDER_PER_BYTE if per_byte else _CALL_ORDER
    oneshot_steps = (
        "init, one update per byte, finalize."
        if per_byte
        else "init + a single update + finalize."
    )
    if oneshot_params is None:
        oneshot_params = data_params
    selftest_against = (
        "independent reference CRCs" if independent_refs else "its embedded check value"
    )
    if independent_refs:
        selftest_reproduces = "every embedded reference value"
    else:
        selftest_reproduces = "the embedded check value"
        selftest_inputs_note = CUSTOM_SELFTEST_INPUTS_NOTE
    finalize_summary, finalize_predicate = _finalize_wording(refin, refout, xorout)
    state_param = DocParam(
        "state", f"running {state_type} state (from init or a prior update)."
    )
    blocks = {
        "init": DocBlock(
            summary="Return the initial CRC state to begin a computation.",
            predicate="returns the initial CRC state to begin a computation.",
            returns=f"the starting {state_type} state.",
            notes=notes.get("init", ()),
            symbol=names["init"],
        ),
        "update": DocBlock(
            summary="Fold input into the running CRC state and return the new state.",
            predicate="folds input into the running CRC state and returns the new "
            "state.",
            params=(state_param,) + data_params,
            returns=f"the updated {state_type} state (not yet finalized).",
            notes=(call_order,) + notes.get("update", ()),
            symbol=names["update"],
            example=update_example,
        ),
        "finalize": DocBlock(
            summary=finalize_summary,
            predicate=finalize_predicate,
            params=(DocParam("state", f"accumulated {state_type} state from update."),),
            returns="the finished CRC value.",
            notes=("Do not feed the finalized value back into update.",)
            + notes.get("finalize", ()),
            symbol=names["finalize"],
        ),
        "oneshot": DocBlock(
            summary=f"One-shot convenience: {oneshot_steps}",
            predicate=f"is the one-shot convenience: {oneshot_steps}",
            params=oneshot_params,
            returns="the finished CRC value.",
            notes=notes.get("oneshot", ()),
            symbol=names["oneshot"],
        ),
        "self_test": DocBlock(
            summary=f"Self-test the implementation against {selftest_against}.",
            predicate=f"checks the implementation against {selftest_against}.",
            returns=f"{selftest_returns} iff the generated CRC reproduces "
            f"{selftest_reproduces}.",
            notes=(
                selftest_inputs_note,
                selftest_advice[0].upper() + selftest_advice[1:],
            )
            + notes.get("self_test", ()),
            symbol=names["self_test"],
        ),
    }
    types = return_types or {}
    return {
        role: replace(block, returns_type=types.get(role, ""))
        for role, block in blocks.items()
    }
