"""Reverse-engineer an unknown CRC's parameters from codewords.

Given a handful of ``(message, crc)`` pairs produced by some unknown CRC,
recover its Rocksoft/Williams parameters -- the capability ``detect``
(catalogue lookup) can't provide for a *custom* polynomial.

This is an **independent, clean-room implementation derived from the linearity
of CRCs over GF(2)** -- the same public mathematics CRC RevEng implements, but
written from first principles, NOT from reveng's source (reveng is GPLv3+;
crcglot is MIT).  It reuses only crcglot's own engine
(:func:`crcglot.generic_crc`).  The technique predates reveng and is not
ownable; we attribute it to Greg Cook / reveng as a courtesy, no more.

Two tiers:

1. **Catalogue tier** -- first check whether the codewords match a known
   catalogue algorithm (fast, the common case).  ``std_algo_only=True`` (the
   default) stops here, mirroring :func:`crcglot.detect`.
2. **Algebraic tier** (``std_algo_only=False``) -- when nothing in the
   catalogue fits, solve for the parameters:

   * **poly** = GCD over GF(2) of *equal-length difference codewords* (in a
     same-length difference, ``init``/``xorout`` cancel, leaving a multiple of
     the generator; the GCD of *enough* of them recovers it exactly).  Too few
     pairs leave the GCD a multiple of the true generator -- a wider model then
     also fits, which leave-one-out cross-validation catches and reports as
     ``underdetermined`` rather than guessing.
   * **init/xorout** = a GF(2) linear solve, using the engine as a black box to
     build the length-dependent contribution map (so it's reflection-agnostic).
   * **width / refin / refout** are searched, or fixed when you pass them.

Ambiguity: A CRC whose generator carries the ``(x+1)`` factor
(most well-made ones do -- it's what detects all odd-bit errors) admits several
``(init, xorout)`` labellings that produce **identical** output on every input.
That set is a coset of a null space, so it is *finite and completely
enumerable*: exactly ``2 ** ambiguity_bits`` members, where ``ambiguity_bits``
is the multiplicity of ``(x+1)`` in the generator.  :func:`reverse` returns the
**whole class** -- all observationally-identical sets -- with a canonical
representative first; ``status`` is ``"unique"`` (one set) or ``"equivalent"``
(several).  Optionally it also validates the recovered model against held-out
frames it didn't train on.

Scope: the CRC is the trailing field of each codeword; byte-aligned messages;
width <= 64.  A CRC bit-packed at an unknown offset mid-frame is out of scope.

:func:`reverse` takes the ``(message, crc)`` split directly.  When you instead
have whole captured frames with the CRC appended at the tail -- the same shape
:func:`detect` and :func:`verify` consume -- use :func:`reverse_packets`, which
splits the trailing CRC field off for you (searching the field size when you
don't know it).
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from crcglot._validate import check_choice, check_encoding
from crcglot.catalogue import ALGORITHMS, AlgorithmInfo, Crc, _reflect, generic_crc
from crcglot._trailers import TrailerResult, _identify_trailer_pairs
from crcglot._detect import _looks_like_hex, _parse_text, _read_hex_crc
from crcglot._terminators import (
    MIN_TRAIL_FRAMES,
    TerminatorInfo,
    common_terminators,
)

Codeword = tuple[bytes, int]
Status = Literal["catalogue", "unique", "equivalent", "underdetermined", "none"]

# Cap class enumeration so a pathological generator (many (x+1) factors) can't
# ask us to build an astronomically large coset.
_MAX_CLASS = 64

# Cap on leave-one-out cross-validation folds (rarest lengths first).  Thin data
# that doesn't pin the model fails on an early fold, so a small cap catches the
# overfits while bounding the per-call cost.
_MAX_VALIDATION_FOLDS = 8


# ---------------------------------------------------------------------------
# GF(2) polynomial arithmetic (bit i = coefficient of x**i)
# ---------------------------------------------------------------------------


def _deg(a: int) -> int:
    """Degree of a GF(2) polynomial (``-1`` for zero)."""
    return a.bit_length() - 1


def _polymod(a: int, m: int) -> int:
    """Remainder of ``a`` divided by ``m`` over GF(2)."""
    dm = _deg(m)
    while a and _deg(a) >= dm:
        a ^= m << (_deg(a) - dm)
    return a


def _polydiv(a: int, b: int) -> int:
    """Quotient of GF(2) polynomial division ``a / b`` (bit-packed polys)."""
    db = _deg(b)
    q = 0
    while a and _deg(a) >= db:
        shift = _deg(a) - db
        q |= 1 << shift
        a ^= b << shift
    return q


def _polygcd(a: int, b: int) -> int:
    """GCD of two GF(2) polynomials (Euclid)."""
    while b:
        a, b = b, _polymod(a, b)
    return a


def _gf2_solve(rows: list[int], nvars: int) -> tuple[int, int, list[int]] | None:
    """Solve a GF(2) linear system, returning the full solution structure.

    Each row packs ``nvars`` coefficient bits (0..nvars-1) and the right-hand
    side at bit ``nvars``.

    Returns:
        ``(particular, rank, null_basis)`` -- one particular solution (free
        variables set to 0), the system rank, and a basis for the null space
        (one vector per free variable).  The full solution set is
        ``particular`` XORed with every combination of ``null_basis`` vectors,
        i.e. ``2 ** (nvars - rank)`` solutions.  ``None`` if inconsistent.
    """
    pivots: dict[int, int] = {}  # pivot column -> reduced row (coeff + rhs)
    for row in rows:
        r = row
        for b in range(nvars):
            if (r >> b) & 1:
                if b in pivots:
                    r ^= pivots[b]
                else:
                    if r & ((1 << nvars) - 1):
                        pivots[b] = r
                    break
        else:
            if (r >> nvars) & 1:
                return None  # 0 == 1
    rank = len(pivots)
    free = [b for b in range(nvars) if b not in pivots]

    def back_substitute(seed: int, use_rhs: bool) -> int:
        sol = seed
        for b in sorted(pivots, reverse=True):
            r = pivots[b]
            val = (r >> nvars) & 1 if use_rhs else 0
            for b2 in range(b + 1, nvars):
                if (r >> b2) & 1:
                    val ^= (sol >> b2) & 1
            if val:
                sol |= 1 << b
        return sol

    particular = back_substitute(0, use_rhs=True)
    null_basis = [back_substitute(1 << f, use_rhs=False) for f in free]
    return particular, rank, null_basis


# ---------------------------------------------------------------------------
# Algebraic recovery for one fixed (width, refin, refout) candidate
# ---------------------------------------------------------------------------


def _recover_poly(
    codewords: Sequence[Codeword],
    width: int,
    refin: bool,
    refout: bool,
) -> int | None:
    """Recover the polynomial via GCD of equal-length difference codewords.

    Reflected algorithms reduce to the non-reflected case by bit-reflecting each
    input byte (``refin``) and the output CRC (``refout``); the polynomial then
    falls out directly.

    Returns:
        The ``width``-bit polynomial, or ``None`` if it can't be pinned (too few
        codewords, or all same-content/structured -> the GCD keeps a spurious
        factor and ``deg(g) != width``).
    """

    def tx_msg(m: bytes) -> int:
        if refin:
            m = bytes(_reflect(b, 8) for b in m)
        return int.from_bytes(m, "big")

    def tx_crc(c: int) -> int:
        return _reflect(c, width) if refout else c

    by_len: dict[int, list[Codeword]] = {}
    for msg, crc in codewords:
        by_len.setdefault(len(msg), []).append((msg, crc))

    g = 0
    for group in by_len.values():
        base_msg, base_crc = group[0]
        base_m, base_c = tx_msg(base_msg), tx_crc(base_crc)
        for msg, crc in group[1:]:
            diff = ((tx_msg(msg) ^ base_m) << width) | (tx_crc(crc) ^ base_c)
            g = _polygcd(g, diff)

    # A CRC generator is always odd (it has an x**0 term -- the polynomial's low
    # bit is set), so any factor of x the GCD picked up is spurious; strip it.
    while g and not (g & 1):
        g >>= 1
    if _deg(g) != width:
        return None
    return g ^ (1 << width)


def _recover_iox_class(
    codewords: Sequence[Codeword],
    width: int,
    poly: int,
    refin: bool,
    refout: bool,
) -> tuple[list[tuple[int, int]], int] | None:
    """Recover the complete ``(init, xorout)`` equivalence class.

    With the polynomial known, ``crc(M) ^ crc0(M)`` is linear in ``init`` plus a
    constant ``xorout``; the per-length contribution columns are measured by
    probing :func:`generic_crc` (so this is reflection-agnostic).  The solution
    set is a coset of the system's null space -- the full set of
    observationally-identical labellings -- which we enumerate.

    Returns:
        ``(members, ambiguity_bits)`` where ``members`` is every ``(init,
        xorout)`` in the class (capped at ``_MAX_CLASS``) and ``ambiguity_bits``
        is the class dimension (``0`` -> unique).  ``None`` if inconsistent.
    """
    mask = (1 << width) - 1
    col_cache: dict[int, list[int]] = {}

    def columns(n: int) -> list[int]:
        if n not in col_cache:
            z = b"\x00" * n
            base = generic_crc(z, Crc(width, poly, 0, refin, refout, 0))
            col_cache[n] = [
                generic_crc(z, Crc(width, poly, 1 << j, refin, refout, 0)) ^ base
                for j in range(width)
            ]
        return col_cache[n]

    def build_rows(cws: Sequence[Codeword]) -> list[int]:
        rows: list[int] = []
        for msg, crc in cws:
            cols = columns(len(msg))
            y = crc ^ generic_crc(msg, Crc(width, poly, 0, refin, refout, 0))
            for k in range(width):
                coeff = 0
                for j in range(width):
                    if (cols[j] >> k) & 1:
                        coeff |= 1 << j  # init bit j
                coeff |= 1 << (width + k)  # xorout bit k
                if (y >> k) & 1:
                    coeff |= 1 << (2 * width)  # rhs
                rows.append(coeff)
        return rows

    def split(v: int) -> tuple[int, int]:
        return v & mask, (v >> width) & mask

    solved = _gf2_solve(build_rows(codewords), 2 * width)
    if solved is None:
        return None
    particular, rank, null_basis = solved
    dim = 2 * width - rank

    # The observed frames pin (init, xorout) only up to agreement on the
    # lengths actually seen.  The true observational-equivalence class is the
    # set that agrees on EVERY input -- and two (init, xorout) pairs agree
    # everywhere iff they agree at two CONSECUTIVE lengths: advancing the
    # register by one byte is an invertible linear map, so a single fixed
    # point (L_n == L_{n+1}) forces equality at every length.  Re-solve with
    # synthetic frames at lengths 0 and 1 (targets are the representative's
    # own predictions, so the particular solution still fits) to get that
    # genuine class.  If the observed data left strictly MORE freedom than the
    # genuine class allows, the supplied lengths do not pin init/xorout:
    # report it (None) rather than a confident class whose members diverge off
    # the seen lengths -- the silent-wrong failure this guards against.
    rep_init, rep_xorout = split(particular)
    rep = Crc(width, poly, rep_init, refin, refout, rep_xorout)
    synth: list[Codeword] = [(z, generic_crc(z, rep)) for z in (b"", b"\x00")]
    genuine = _gf2_solve(build_rows([*codewords, *synth]), 2 * width)
    if genuine is None:
        return None  # unreachable in practice: rep satisfies every synthetic row
    genuine_dim = 2 * width - genuine[1]
    if dim > genuine_dim:
        return None  # init/xorout underdetermined by the supplied lengths

    if dim == 0:
        return [split(particular)], 0
    if (1 << dim) > _MAX_CLASS:
        # Too many to enumerate; return the representative only.
        return [split(particular)], dim
    members = set()
    for take in itertools.product((0, 1), repeat=dim):
        v = particular
        for t, bv in zip(take, null_basis):
            if t:
                v ^= bv
        members.add(split(v))
    return sorted(members), dim


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReverseResult:
    """Outcome of :func:`reverse`.

    Attributes:
        status: ``"catalogue"`` (matched a known algorithm), ``"unique"``
            (recovered, one parameter set), ``"equivalent"`` (recovered and
            verified, but several ``(init, xorout)`` labellings are
            observationally identical -- all returned), ``"underdetermined"``
            (couldn't pin the polynomial; supply more varied frames), or
            ``"none"`` (no model reproduces the codewords).
        candidates: Every model consistent with the codewords -- the full
            equivalence class, all observationally identical.  The first is the
            canonical representative (a catalogue match where one exists).
        catalogue_name: Name of the catalogue entry a member matches, if any.
        ambiguity_bits: ``log2`` of the class size (``0`` -> unique).
        validated_frames: How many held-out frames (not used for recovery) the
            model correctly predicted, or ``-1`` if held-out validation didn't
            run.  Empirical confidence, no math required.
        note: Human-readable summary and guidance.
        trailer_hint: When no CRC was found (status ``"none"`` /
            ``"underdetermined"``), a
            :class:`~crcglot._trailers.TrailerResult` if the codewords look
            like a non-CRC checksum (8-bit sum / LRC / XOR, Adler-32, Fletcher,
            Internet checksum); ``None`` otherwise.  A heads-up only -- crcglot
            does not generate code for these.
    """

    status: Status
    candidates: tuple[AlgorithmInfo, ...] = ()
    catalogue_name: str | None = None
    ambiguity_bits: int = 0
    validated_frames: int = -1
    note: str = ""
    trailer_hint: TrailerResult | None = None

    def __bool__(self) -> bool:
        return self.status not in ("none", "underdetermined")

    @property
    def info(self) -> AlgorithmInfo | None:
        """The canonical representative (first candidate), or ``None``."""
        return self.candidates[0] if self.candidates else None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _as_info(
    width: int,
    poly: int,
    init: int,
    refin: bool,
    refout: bool,
    xorout: int,
    desc: str,
    source: str,
) -> AlgorithmInfo:
    check = generic_crc(b"123456789", Crc(width, poly, init, refin, refout, xorout))
    return AlgorithmInfo(width, poly, init, refin, refout, xorout, check, desc, source)


def _catalogue_name(
    width: int, poly: int, init: int, refin: bool, refout: bool, xorout: int
) -> str | None:
    """The catalogue entry with exactly these parameters, if one exists."""
    for name, a in ALGORITHMS.items():
        if (a.width, a.poly, a.init, a.refin, a.refout, a.xorout) == (
            width,
            poly,
            init,
            refin,
            refout,
            xorout,
        ):
            return name
    return None


def _catalogue_match(codewords: Sequence[Codeword]) -> list[str]:
    """Names of catalogue algorithms that reproduce every codeword."""
    return [
        name
        for name, a in ALGORITHMS.items()
        if all(generic_crc(m, a) == c for m, c in codewords)
    ]


def _width_is_minimal(
    codewords: Sequence[Codeword], width: int, poly: int, refin: bool, refout: bool
) -> bool:
    """Whether the recovered width is the smallest that fits the codewords.

    Thin data can leave the polynomial GCD a *multiple* of the true generator,
    so a too-wide model reproduces every frame while a proper divisor (a
    smaller-width generator) does too -- the data cannot tell the two apart.
    Returns ``False`` when such a smaller-width model exists (the width is
    ambiguous).  The overshoot is tiny (the recovered width exceeds the widest
    observed CRC by only the spurious factor's degree), so the divisor search
    stays small.
    """
    g = (1 << width) | poly
    max_bits = max((c.bit_length() for _, c in codewords), default=1) or 1
    # Spurious cofactor degree = width - true_width <= width - max_bits.
    for dc in range(1, width - max_bits + 1):
        for s in range(1 << dc, 1 << (dc + 1)):  # every degree-dc polynomial
            if _polymod(g, s):
                continue  # s does not divide the generator
            d = _polydiv(g, s)
            wp = _deg(d)
            if wp < max_bits or not d & 1:
                continue  # too small, or not a valid (odd) generator
            got = _recover_iox_class(codewords, wp, d ^ (1 << wp), refin, refout)
            if got is None:
                continue
            mi, mx = got[0][0]
            if all(
                generic_crc(m, Crc(wp, d ^ (1 << wp), mi, refin, refout, mx)) == c
                for m, c in codewords
            ):
                return False  # a smaller-width model fits too: ambiguous
    return True


def _solve_dials(
    codewords: Sequence[Codeword],
    width: int | None,
    refin: bool | None,
    refout: bool | None,
    poly: int | None,
    init: int | None,
    xorout: int | None,
) -> tuple[int, int, bool, bool, list[tuple[int, int]], int] | None:
    """Search the cheap dials and solve; return the winning model + class.

    Returns ``(width, poly, refin, refout, members, ambiguity_bits)`` for the
    first ``(width, refin, refout)`` whose recovered model reproduces every
    codeword, preferring a fully-determined (``ambiguity_bits == 0``) solution.
    ``None`` if nothing fits.
    """
    max_bits = max(c.bit_length() for _, c in codewords)
    widths = [width] if width is not None else list(range(max(1, max_bits), 65))
    refin_opts = [refin] if refin is not None else [False, True]
    refout_opts = [refout] if refout is not None else [False, True]

    best: tuple[int, int, bool, bool, list[tuple[int, int]], int] | None = None
    for w in widths:
        if w < max_bits:
            continue
        for ri in refin_opts:
            for ro in refout_opts:
                p = poly if poly is not None else _recover_poly(codewords, w, ri, ro)
                if p is None:
                    continue
                got = _recover_iox_class(codewords, w, p, ri, ro)
                if got is None:
                    continue
                members, dim = got
                # Honour any fixed init/xorout by filtering the class.
                if init is not None:
                    members = [(i, x) for i, x in members if i == init]
                if xorout is not None:
                    members = [(i, x) for i, x in members if x == xorout]
                if not members:
                    continue
                # Final arbiter: the representative must reproduce every codeword.
                ri0, xo0 = members[0]
                if not all(
                    generic_crc(m, Crc(w, p, ri0, ri, ro, xo0)) == c
                    for m, c in codewords
                ):
                    continue
                dim = 0 if (init is not None or xorout is not None) else dim
                found = (w, p, ri, ro, members, dim)
                if dim == 0:
                    return found
                best = best or found
    return best


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def reverse(
    frames: Sequence[Codeword],
    *,
    std_algo_only: bool = True,
    width: int | None = None,
    refin: bool | None = None,
    refout: bool | None = None,
    poly: int | None = None,
    init: int | None = None,
    xorout: int | None = None,
    validate: bool = True,
) -> ReverseResult:
    """Recover the CRC parameters that produced a set of codewords.

    Args:
        frames: The codewords as ``(message_bytes, crc_int)`` pairs.  For the
            algebraic tier, supply at least **two frames of the same length**
            (their difference cancels ``init``/``xorout`` and is what pins the
            polynomial), each varied in *content*, **plus** some frames of
            *other lengths* (to separate ``init`` from ``xorout``).  Frames that
            are all distinct lengths cannot recover the polynomial -- a common
            surprise, since "more varied" intuitively suggests varying length.
            A single frame suffices only for a catalogue match.
        std_algo_only: When ``True`` (default), only attempt the catalogue match
            (identical to :func:`detect` on these pairs).  ``False`` falls
            through to algebraic recovery of a custom algorithm.
        width: Fix the CRC width, or ``None`` to search ``[1, 64]``.  A known
            parameter is a free constraint -- it reduces the codewords needed.
        refin: Fix input reflection, or ``None`` to try both.
        refout: Fix output reflection, or ``None`` to try both.
        poly: Fix the polynomial (skip its recovery), or ``None`` to solve it.
        init: Fix the initial value, or ``None`` to solve it.  Fixing it also
            resolves the ``(init, xorout)`` labelling ambiguity.
        xorout: Fix the final XOR, or ``None`` to solve it.
        validate: When ``True`` (default), additionally recover from all-but-one
            frame and confirm the model predicts the held-out frame -- an
            empirical generalisation check reported in ``validated_frames``.

    Returns:
        A :class:`ReverseResult`.  Truthy when a model was found.  For an
        ``"equivalent"`` result, ``candidates`` holds the *complete* set of
        observationally-identical models.

    Raises:
        ValueError: ``frames`` is empty, or an element is not a
            ``(message: bytes, crc: int)`` pair (raw packet bytes with the CRC
            still attached go to :func:`reverse_packets`).

    Examples:
        >>> from crcglot import Crc, generic_crc, reverse
        >>> msgs = [bytes((i * 37 + j * 53 + 17) & 0xFF for j in range(8))
        ...         for i in range(8)] + [b"a longer frame", b"and another one!!"]
        >>> cws = [(m, generic_crc(m, Crc(16, 0x1021, 0xFFFF, False, False, 0)))
        ...        for m in msgs]
        >>> r = reverse(cws, std_algo_only=False)
        >>> r.info.poly
        4129
    """
    # Validate the shape before unpacking: raw packet bytes (the CRC still
    # attached) are the single most likely wrong input here, and letting them
    # hit the tuple unpack leaks "too many values to unpack".  Same element
    # rules and message as reverse_packets' pairs form.
    codewords: list[Codeword] = []
    for i, frame in enumerate(frames):
        if (
            not isinstance(frame, tuple)
            or len(frame) != 2
            or not isinstance(frame[0], (bytes, bytearray))
            or not isinstance(frame[1], int)
            or isinstance(frame[1], bool)
        ):
            raise ValueError(
                f"frames[{i}] must be a (message: bytes, crc: int) pair; "
                f"got {frame!r}.  For raw packet bytes with the CRC still "
                f"attached, use reverse_packets()"
            )
        codewords.append((bytes(frame[0]), int(frame[1])))
    if not codewords:
        raise ValueError("reverse() needs at least one (message, crc) frame")

    # ----- Tier 1: catalogue -----
    names = _catalogue_match(codewords)
    if names:
        return ReverseResult(
            status="catalogue",
            candidates=tuple(
                _as_info(
                    a.width,
                    a.poly,
                    a.init,
                    a.refin,
                    a.refout,
                    a.xorout,
                    a.desc,
                    a.source,
                )
                for n in names
                for a in (ALGORITHMS[n],)
            ),
            catalogue_name=names[0],
            note=f"matched catalogue: {', '.join(names)}",
        )
    if std_algo_only:
        return ReverseResult(
            status="none",
            note="no catalogue algorithm matches; pass std_algo_only=False to "
            "attempt algebraic recovery of a custom algorithm",
            trailer_hint=_identify_trailer_pairs(codewords) or None,
        )

    # ----- Tier 2: algebraic recovery -----
    solved = _solve_dials(codewords, width, refin, refout, poly, init, xorout)
    if solved is None:
        # The polynomial step GCDs *same-length* difference codewords (a
        # same-length difference cancels init/xorout).  All-distinct lengths
        # therefore yield no usable pair -- the most common reason recovery
        # stalls, and counterintuitive because "more varied" reads as "vary the
        # length".  Name it precisely.  (When the caller fixed ``poly`` the GCD
        # step is skipped, so this guidance doesn't apply -- the solve that
        # failed was init/xorout.)
        lengths = [len(m) for m, _ in codewords]
        all_distinct = len(set(lengths)) == len(lengths)
        if poly is not None:
            note = (
                "could not solve init/xorout for the supplied polynomial -- "
                "supply more frames, varied in content and length."
            )
        elif len(codewords) == 1:
            note = (
                "could not pin the polynomial from a single frame: the "
                "polynomial step needs at least two frames of the SAME length "
                "-- their difference cancels init/xorout, leaving a multiple "
                "of the generator to GCD.  Capture a few frames at one "
                "length, then add other lengths to separate init from xorout."
            )
        elif all_distinct:
            note = (
                f"could not pin the polynomial: all {len(codewords)} frames have "
                "distinct lengths, but the polynomial step needs at least two "
                "frames of the SAME length -- their difference cancels "
                "init/xorout, leaving a multiple of the generator to GCD.  "
                "Capture a few frames at one length, then add other lengths to "
                "separate init from xorout."
            )
        else:
            note = (
                "could not pin a unique model from these frames.  With same-length "
                "frames present the polynomial is usually recoverable, so the "
                "likely gap is length DIVERSITY: frames that share a length leave "
                "init and xorout indistinguishable (they agree on the lengths seen "
                "but diverge on others).  Supply frames of more DIFFERENT lengths "
                "to separate init from xorout."
            )
        return ReverseResult(
            status="underdetermined",
            note=note,
            trailer_hint=_identify_trailer_pairs(codewords) or None,
        )
    w, p, ri, ro, members, dim = solved

    # Reject a width overfit: when the caller left the width free, a too-wide
    # generator can fit thin data while a smaller-width divisor fits too.  If
    # one does, the width is ambiguous -- report it rather than guess.
    if width is None and not _width_is_minimal(codewords, w, p, ri, ro):
        return ReverseResult(
            status="underdetermined",
            note=(
                "the supplied frames are reproduced by more than one width: the "
                "recovered generator is a multiple of a smaller-width one that "
                "also fits, so the width is not pinned.  Supply more same-length "
                "pairs (their differences' GCD converges on the true generator)."
            ),
            trailer_hint=_identify_trailer_pairs(codewords) or None,
        )

    # Canonical representative: prefer a member that names a catalogue entry.
    cat_name: str | None = None
    ordered = list(members)
    for idx, (mi, mx) in enumerate(members):
        nm = _catalogue_name(w, p, mi, ri, ro, mx)
        if nm:
            cat_name = nm
            ordered.insert(0, ordered.pop(idx))
            break

    # ----- cross-validation: is the recovered model actually pinned? -----
    # Thin data can fit more than one model: too few same-length pairs leave the
    # polynomial GCD a *multiple* of the true generator, so a slightly wider
    # model also reproduces every frame.  Detect that with leave-one-out --
    # rarest lengths first, since dropping the sole frame of a length is what
    # collapses an under-determined fit.  Each fold re-recovers with the
    # caller's ORIGINAL dials (a free width search can expose a width/poly
    # overfit) and must return the SAME (width, poly, refin, refout) and predict
    # the held-out frame.  If a fold disagrees, another model fits equally well:
    # report underdetermined rather than a confident answer that would diverge
    # on unseen data.
    validated = -1
    if validate and len(codewords) >= 4:
        counts: dict[int, int] = {}
        for m, _ in codewords:
            counts[len(m)] = counts.get(len(m), 0) + 1
        order = sorted(
            range(len(codewords)), key=lambda i: counts[len(codewords[i][0])]
        )[:_MAX_VALIDATION_FOLDS]
        passed = 0
        for i in order:
            subset = [cw for j, cw in enumerate(codewords) if j != i]
            sub = _solve_dials(subset, width, refin, refout, poly, init, xorout)
            agrees = sub is not None
            if agrees:
                sw, sp, sri, sro, sub_members, _ = sub
                hm, hc = codewords[i]
                hi, hx = sub_members[0]
                agrees = (sw, sp, sri, sro) == (w, p, ri, ro) and (
                    generic_crc(hm, Crc(sw, sp, hi, sri, sro, hx)) == hc
                )
            if not agrees:
                return ReverseResult(
                    status="underdetermined",
                    note=(
                        "a model reproduces the supplied frames, but they do not "
                        "pin it: leaving one frame out yields a different "
                        "width/polynomial or fails to predict the held-out "
                        "frame, so another model fits equally well and would "
                        "diverge on unseen data.  Supply more frames -- more of "
                        "one length to pin the polynomial, and more distinct "
                        "lengths to pin init/xorout."
                    ),
                    trailer_hint=_identify_trailer_pairs(codewords) or None,
                )
            passed += 1
        validated = passed

    candidates = tuple(
        _as_info(
            w,
            p,
            mi,
            ri,
            ro,
            mx,
            (f"matches {cat_name}" if i == 0 and cat_name else "recovered (custom)"),
            "recovered",
        )
        for i, (mi, mx) in enumerate(ordered)
    )
    status: Status = "unique" if dim == 0 else "equivalent"
    if status == "unique":
        note = "parameters fully determined"
    else:
        note = (
            f"{len(members)} (init, xorout) labellings reproduce all "
            f"codewords identically -- a complete (x+1)-factor equivalence "
            f"class ({dim} bit(s)). All predict the same CRC for every "
            f"input; supply a known init/xorout (or a catalogue match) to "
            f"pick the canonical one."
        )
    return ReverseResult(
        status=status,
        candidates=candidates,
        catalogue_name=cat_name,
        ambiguity_bits=dim,
        validated_frames=validated,
        note=note,
    )


# Trailing CRC field sizes to try when ``crc_bytes`` is unknown -- one per
# common width (8, 16, 24, 32, 48, 64 bits).
_CRC_FIELD_SIZES: tuple[int, ...] = (1, 2, 3, 4, 6, 8)

# When several cuts fit, rank by confidence: a catalogue hit beats a bare
# algebraic recovery, and a unique recovery beats an ambiguous class.
_CONFIDENT_RANK = {"catalogue": 0, "unique": 1, "equivalent": 2}


def _reverse_binary_frames(
    pkts: Sequence[bytes],
    *,
    crc_bytes: int | None,
    orders: Sequence[Literal["big", "little"]],
    searching: bool,
    solve: "Callable[[Sequence[Codeword]], ReverseResult]",
) -> ReverseResult:
    """Split a trailing CRC field off binary frames and recover the model.

    Args:
        pkts: The frames, CRC last.
        crc_bytes: Field size in bytes, or ``None`` to search ``1..8``.
        orders: CRC field byte orders to try.
        searching: Whether to annotate the result with what the search settled
            on (suppressed when the caller pinned both size and order).
        solve: Runs :func:`reverse` with the caller's constraints.

    Returns:
        The best result found, or a ``"none"`` result naming what to supply.

    Raises:
        ValueError: ``crc_bytes`` was given and a frame is too short for it.
    """
    sizes = (crc_bytes,) if crc_bytes is not None else _CRC_FIELD_SIZES
    byte_fallback: ReverseResult | None = None
    too_wide: tuple[int, ReverseResult] | None = None
    # Largest field first: CRC register feedback can make a *smaller* cut look
    # consistent too (a 16-bit reflected CRC's low byte algebraically predicts
    # its high byte), so the true field is the largest cut that still fits.
    for n in sorted(sizes, reverse=True):
        short = next((p for p in pkts if len(p) <= n), None)
        if short is not None:
            if crc_bytes is not None:
                raise ValueError(
                    f"packet of length {len(short)} is too short for a {n}-byte "
                    f"CRC plus a message"
                )
            continue  # this size can't apply to every packet; skip in a search
        hits: list[tuple[Literal["big", "little"], ReverseResult]] = []
        for order in orders:
            byte_frames = [(p[:-n], int.from_bytes(p[-n:], order)) for p in pkts]
            res = solve(byte_frames)
            if res.status in _CONFIDENT_RANK:
                # A model wider than the cut cannot be what the frame carries,
                # however well it fits: a reflected CRC run over the message
                # plus its own low byte leaves the high byte in the register,
                # so a one-byte cut of a little-endian CRC-16 frame satisfies
                # crc16-modbus exactly.  Reporting that as "1 byte(s)" sends
                # the caller off to build the wrong frame (Fable 2026-12-10,
                # text review Finding 5).  It is not a fallback either, being
                # confident; the search just moves on.
                if all(c.width <= 8 * n for c in res.candidates):
                    hits.append((order, res))
                else:
                    too_wide = too_wide or (n, res)
            else:
                byte_fallback = byte_fallback or res
        if hits:
            order, res = min(hits, key=lambda h: _CONFIDENT_RANK[h[1].status])
            if searching:
                res = replace(
                    res, note=f"{res.note}  [CRC field: {n} byte(s), {order}-endian]"
                )
            return res
    if byte_fallback is not None:
        return byte_fallback
    if crc_bytes is not None:
        note = (
            f"no consistent model with a {crc_bytes}-byte CRC field; try another "
            "crc_bytes (None searches 1..8) or crc_byte_order, or supply more "
            "varied frames."
        )
    else:
        note = (
            "no CRC field size in 1..8 bytes yielded a consistent model; "
            "specify crc_bytes / crc_byte_order, or supply more varied frames."
        )
    if too_wide is not None:
        n, res = too_wide
        width = max(c.width for c in res.candidates)
        name = f" ({res.catalogue_name})" if res.catalogue_name else ""
        note += (
            f"  A {width}-bit model{name} fit a {n}-byte cut, which cannot hold "
            f"it, so it was set aside; the CRC field is probably "
            f"{(width + 7) // 8} bytes."
        )
    return ReverseResult(status="none", note=note)


def _reverse_with_trail(
    pkts: Sequence[bytes],
    *,
    crc_bytes: int | None,
    orders: Sequence[Literal["big", "little"]],
    searching: bool,
    solve: "Callable[[Sequence[Codeword]], ReverseResult]",
) -> ReverseResult:
    """Recover from binary frames, reconsidering trailing delimiter bytes.

    The frames are tried **exactly as given** first, and that reading wins
    whenever it holds.  This is not only cheaper: frames-as-given *is* the
    hypothesis that any delimiter sits inside the CRC span (the ``STX payload
    ETX BCC`` framings), which is the reading that must not be broken by
    guessing.

    Only when that fails are delimiter bytes reconsidered as sitting *after*
    the CRC, and only sequences that end every frame and appear in
    :data:`~crcglot._terminators.TERMINATORS` are tried.  See
    :func:`~crcglot._terminators.common_terminators` for why that intersection
    cannot strip back into the message.

    Args:
        pkts: The frames, as raw bytes.
        crc_bytes: Forwarded to :func:`_reverse_binary_frames`.
        orders: Forwarded.
        searching: Forwarded.
        solve: Forwarded.

    Returns:
        The as-given result when it is confident; else the first confident
        reading found by setting a terminator aside, with the terminator named
        in the note; else the as-given result unchanged.
    """
    as_given = _reverse_binary_frames(
        pkts, crc_bytes=crc_bytes, orders=orders, searching=searching, solve=solve
    )
    if as_given.status in _CONFIDENT_RANK:
        return as_given
    if len(pkts) < MIN_TRAIL_FRAMES:
        return replace(as_given, note=as_given.note + _too_few_frames_note(pkts))

    for term in common_terminators(pkts):
        stripped = [p[: -len(term.value)] for p in pkts]
        res = _reverse_binary_frames(
            stripped,
            crc_bytes=crc_bytes,
            orders=orders,
            searching=searching,
            solve=solve,
        )
        if res.status in _CONFIDENT_RANK:
            return replace(res, note=f"{res.note}{_trail_note(term)}")
    return as_given


def _with_order_hint(
    result: ReverseResult,
    pkts: Sequence[bytes],
    *,
    crc_bytes: int | None,
    pinned: Literal["big", "little", "both"],
    solve: "Callable[[Sequence[Codeword]], ReverseResult]",
) -> ReverseResult:
    """Say so when a pinned byte order found nothing but the other one fits.

    Only runs on the failure path of a caller who pinned ``"big"`` or
    ``"little"``, so the default search pays nothing for it.  The result keeps
    its status: the caller asked for one order, and the hint is advice, not a
    substitute answer.
    """
    if pinned == "both" or result.status in _CONFIDENT_RANK:
        return result
    other: Literal["big", "little"] = "little" if pinned == "big" else "big"
    alt = _reverse_with_trail(
        pkts, crc_bytes=crc_bytes, orders=(other,), searching=True, solve=solve
    )
    if alt.status not in _CONFIDENT_RANK:
        return result
    return replace(
        result,
        note=f"{result.note}  The frames do fit a {other}-endian CRC field "
        f"({alt.note.strip()}); pass crc_byte_order={other!r} or 'both' to use it.",
    )


def _reverse_text_frames(
    strs: Sequence[str],
    *,
    encoding: str,
    orders: Sequence[Literal["big", "little"]],
    searching_order: bool,
    solve: "Callable[[Sequence[Codeword]], ReverseResult]",
) -> ReverseResult | None:
    """Recover from ``"data <sep> hexcrc"`` frames, where the field is delimited.

    Args:
        strs: The frames.
        encoding: How to bytes-encode the data portion.
        orders: CRC field byte orders to try.
        searching_order: Whether to name the order that won in the note.
        solve: Runs :func:`reverse` with the caller's constraints.

    Returns:
        ``None`` when any frame is not of this shape, so the caller can try
        another reading; otherwise the best result found.
    """
    parsed: list[tuple[bytes, str]] = []
    for text in strs:
        pr = _parse_text(text, encoding)
        if pr is None:
            return None
        data, _tf, _hex_len, hex_str = pr
        parsed.append((data, hex_str))

    fallback: ReverseResult | None = None
    for order in orders:
        frames: list[Codeword] = []
        applies = True
        for data, hex_str in parsed:
            crc = _read_hex_crc(hex_str, order)
            if crc is None:  # little-endian asked of an odd-nibble field
                applies = False
                break
            frames.append((data, crc))
        if not applies:
            continue
        res = solve(frames)
        if res.status in _CONFIDENT_RANK:
            if searching_order:
                res = replace(
                    res, note=f"{res.note}  [CRC field: {order}-endian text hex]"
                )
            return res
        fallback = fallback or res
    if fallback is not None:
        return fallback
    return ReverseResult(
        status="none",
        note="no consistent model for these text frames; try crc_byte_order, "
        "or supply more varied frames.",
    )


def _too_few_frames_note(pkts: Sequence[bytes]) -> str:
    """Say what more frames would buy, when there are too few to spend them on.

    Only fires when the frames actually share a known delimiter, so it names a
    concrete thing that could not be tested rather than asking for more data on
    principle.  Phrased as an instruction because the caller driving a live
    link can execute it: send another command, capture the reply, re-run.

    "Different payloads" is not padding.  Identical frames are one observation
    repeated, so capturing the same reply three times buys nothing.
    """
    candidates = common_terminators(pkts)
    if not candidates:
        return ""
    longest = candidates[-1]
    shown = " ".join(f"{b:02X}" for b in longest.value)
    return (
        f"  [all {len(pkts)} frames end {longest.label} ({shown}), which may be a "
        f"terminator sitting after the CRC rather than data; that needs "
        f"{MIN_TRAIL_FRAMES} or more frames with DIFFERENT payloads to test, so "
        f"capture {MIN_TRAIL_FRAMES - len(pkts)} more and re-run]"
    )


def _trail_note(term: TerminatorInfo) -> str:
    """Describe a terminator that had to be set aside for the model to fit.

    Phrased as a fact about the frame layout rather than as a diagnostic: the
    caller needs to know the CRC is followed by these bytes in order to write
    the other end of the protocol.
    """
    shown = " ".join(f"{b:02X}" for b in term.value)
    return (
        f"  [frame terminator: {term.label} ({shown}) follows the CRC on every "
        f"frame and is not covered by it]"
    )


def reverse_packets(
    packets: Sequence[bytes | str | Codeword],
    *,
    crc_bytes: int | None = None,
    crc_byte_order: Literal["big", "little", "both"] = "both",
    encoding: str = "utf-8",
    std_algo_only: bool = True,
    width: int | None = None,
    refin: bool | None = None,
    refout: bool | None = None,
    poly: int | None = None,
    init: int | None = None,
    xorout: int | None = None,
    validate: bool = True,
) -> ReverseResult:
    """Recover a CRC from whole packets, or from ``(message, crc)`` pairs.

    The packet-oriented entry to :func:`reverse`.  Supply one of three shapes,
    not a mix:

    - **binary** frames (``bytes``: the CRC is the trailing ``crc_bytes`` bytes),
    - **text** frames (``str`` ``"data <sep> hexcrc"``: the trailing hex field is
      peeled structurally), or
    - **``(message: bytes, crc: int)`` pairs**, for the out-of-band case where you
      hold the message and the CRC value separately.  The CRC is a plain integer,
      so there is nothing to encode: no field width or endianness to get wrong,
      which matters because those are among the things reverse is solving for.
      ``crc_bytes`` / ``crc_byte_order`` do not apply to pairs.

    Frame forms are split into ``(message, crc)`` pairs; all three shapes are then
    handed to :func:`reverse`.

    For binary frames, when ``crc_bytes`` is ``None`` the field size is unknown,
    so each plausible size (1-8 bytes) is tried -- largest first, since CRC
    register feedback can make a smaller cut look consistent too -- and the
    first that yields a confident recovery wins.  A model wider than the cut
    it fit is set aside, since that field could not hold it.  When a pinned
    ``crc_byte_order`` finds nothing and the other order fits, the note says
    so.  The default
    ``crc_byte_order="both"`` also tries each byte order at each size,
    big-endian first; pass ``"big"`` or ``"little"`` when you know it.
    Supplying ``crc_bytes`` (you usually know "it's the last two bytes") is
    faster.  Text frames need no size
    search: the hex field is already delimited; ``crc_bytes`` is ignored.

    Args:
        packets: The frames -- all binary (``bytes``), all text (``str``), or all
            ``(message: bytes, crc: int)`` pairs.  Supply several varied frames
            for the algebraic tier (see :func:`reverse`).
        crc_bytes: Binary frames only -- size of the trailing CRC field in
            bytes, or ``None`` to search ``1..8``.
        crc_byte_order: Byte order of the CRC field -- ``"big"``,
            ``"little"``, or ``"both"`` (default) to try each.  For text frames this reads
            the hex digits big-endian or byte-swapped.
        encoding: Text frames only -- encoding for the data portion.  Default
            ``"utf-8"``.
        std_algo_only: Forwarded to :func:`reverse` (catalogue-only when True).
        width: Forwarded to :func:`reverse`.
        refin: Forwarded to :func:`reverse`.
        refout: Forwarded to :func:`reverse`.
        poly: Forwarded to :func:`reverse`.
        init: Forwarded to :func:`reverse`.
        xorout: Forwarded to :func:`reverse`.
        validate: Forwarded to :func:`reverse`.

    Returns:
        A :class:`ReverseResult`, exactly as :func:`reverse` returns.  When the
        field size or byte order was searched, the winning split is appended to
        ``note`` so you can confirm the boundary it chose.

    Raises:
        ValueError: ``packets`` is empty, mixes shapes, a pair is not
            ``(bytes, int)``, a binary packet is too short for the given
            ``crc_bytes``, a text frame isn't ``"data <sep> hexcrc"``, or
            ``crc_byte_order`` / ``encoding`` is not a valid value.

    Examples:
        >>> from crcglot import Crc, generic_crc, reverse_packets
        >>> msgs = [bytes((i * 37 + j * 53 + 17) & 0xFF for j in range(8))
        ...         for i in range(8)] + [b"a longer frame", b"and one more!!!"]
        >>> pkts = [m + generic_crc(m, Crc(16, 0x1021, 0xFFFF, False, False, 0))
        ...                .to_bytes(2, "big") for m in msgs]
        >>> r = reverse_packets(pkts, crc_bytes=2, std_algo_only=False)
        >>> r.info.poly
        4129
        >>> # Out-of-band: message bytes + the CRC as an integer (no field to peel)
        >>> pairs = [(m, generic_crc(m, Crc(16, 0x1021, 0xFFFF, False, False, 0)))
        ...          for m in msgs]
        >>> reverse_packets(pairs, std_algo_only=False).info.poly
        4129
    """
    check_choice("crc_byte_order", crc_byte_order, ("big", "little", "both"))
    check_encoding(encoding)
    items = list(packets)
    if not items:
        raise ValueError("reverse_packets() needs at least one packet")

    orders: tuple[Literal["big", "little"], ...] = (
        ("big", "little") if crc_byte_order == "both" else (crc_byte_order,)
    )
    searching_order = crc_byte_order == "both"

    def solve(frames: Sequence[Codeword]) -> ReverseResult:
        return reverse(
            frames,
            std_algo_only=std_algo_only,
            width=width,
            refin=refin,
            refout=refout,
            poly=poly,
            init=init,
            xorout=xorout,
            validate=validate,
        )

    # ----- (message, crc) pairs: the CRC is given as a value, so there is no
    # trailing field to peel and no byte order to search.  The most direct form,
    # for an out-of-band CRC where the message and the integer arrive separately;
    # identical to calling reverse() on the pairs.  crc_bytes / crc_byte_order
    # do not apply here.
    if any(isinstance(p, tuple) for p in items):
        if not all(isinstance(p, tuple) for p in items):
            raise ValueError(
                "packets must be all (message, crc) pairs or all frames, not a mix"
            )
        pairs: list[Codeword] = []
        for i, p in enumerate(cast("list[tuple[object, ...]]", items)):
            if (
                len(p) != 2
                or not isinstance(p[0], (bytes, bytearray))
                or not isinstance(p[1], int)
                or isinstance(p[1], bool)
            ):
                raise ValueError(
                    f"packets[{i}] must be a (message: bytes, crc: int) pair; got {p!r}"
                )
            pairs.append((bytes(p[0]), int(p[1])))
        return solve(pairs)

    # ----- str frames: two readings, tried in this order -----
    #
    # A str frame is either ``"data <sep> hexcrc"`` (the hex field is already
    # delimited, so no size search) or a hex byte string for the whole frame.
    # ``detect`` accepts both, and reverse is exactly where a caller lands when
    # detect misses, so rejecting the hex form here threw an exception at the
    # step the workflow moves to next.  Text is tried first so no input that
    # resolves today resolves differently; the hex reading only picks up cases
    # that previously raised or came back empty.
    if any(isinstance(p, str) for p in items):
        if not all(isinstance(p, str) for p in items):
            raise ValueError("packets must be all text or all binary frames, not a mix")
        strs = cast("list[str]", items)

        text_result = _reverse_text_frames(
            strs,
            encoding=encoding,
            orders=orders,
            searching_order=searching_order,
            solve=solve,
        )
        if text_result is not None and text_result.status in _CONFIDENT_RANK:
            return text_result

        decoded = [_looks_like_hex(s) for s in strs]
        if all(d is not None for d in decoded):
            hex_frames = [d[0] for d in decoded if d is not None]
            hex_result = _with_order_hint(
                _reverse_with_trail(
                    hex_frames,
                    crc_bytes=crc_bytes,
                    orders=orders,
                    searching=(crc_bytes is None or searching_order),
                    solve=solve,
                ),
                hex_frames,
                crc_bytes=crc_bytes,
                pinned=crc_byte_order,
                solve=solve,
            )
            if hex_result.status in _CONFIDENT_RANK or text_result is None:
                return hex_result

        if text_result is not None:
            return text_result
        bad = next(
            i
            for i, d in enumerate(decoded)
            if d is None and _parse_text(strs[i], encoding) is None
        )
        raise ValueError(
            f"packets[{bad}] is neither a text frame ('data <sep> hexcrc') nor a "
            f"hex byte string: {strs[bad]!r}"
        )

    # ----- binary frames: split the trailing CRC field off (size search) -----
    frames = [bytes(p) for p in cast("list[bytes]", items)]
    return _with_order_hint(
        _reverse_with_trail(
            frames,
            crc_bytes=crc_bytes,
            orders=orders,
            searching=(crc_bytes is None or searching_order),
            solve=solve,
        ),
        frames,
        crc_bytes=crc_bytes,
        pinned=crc_byte_order,
        solve=solve,
    )
