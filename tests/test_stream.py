"""Tests for the streaming runtime engine (:mod:`crcglot.stream`).

The contract is that :class:`crcglot.CrcStream` is byte-identical to the
one-shot :func:`crcglot.generic_crc` and to the generated
``init/update/finalize`` triple, no matter how the input is chunked -- and
that this holds across all three backends (zlib fast-path, C extension,
pure-Python).  Mirrors ``tests/test_python_gen.py``'s
``TestGeneratedPythonStreaming`` splittability invariant for the library API.
"""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from crcglot import (
    ALGORITHMS,
    CrcStream,
    UnknownAlgorithmError,
    crc_stream,
    generic_crc,
)
from crcglot.stream import _CCrcStream, _PyBackend, _ZlibBackend

# The reveng check string and the four chunkings that must all agree: whole,
# split mid-message, empty-first, empty-last.  Any split must be transparent.
_DATA = b"123456789"
_CHUNKINGS = (
    [_DATA],
    [b"1234", b"56789"],
    [b"", _DATA],
    [_DATA, b""],
)

_NAMES = sorted(ALGORITHMS)


def _digest(stream: CrcStream, chunks: list[bytes]) -> int:
    """Feed ``chunks`` into ``stream`` and return the finalized digest."""
    for chunk in chunks:
        stream.update(chunk)
    return stream.digest()


# ── splittability via the public API (real backend dispatch) ──────────────


@pytest.mark.parametrize("name", _NAMES)
def test_stream_matches_check_for_every_chunking(name: str) -> None:
    """Every catalogue algorithm streams to its reveng check value, any split.

    Through ``crc_stream`` -- i.e. the real backend dispatch (zlib for
    crc32/jamcrc, the C extension when built, else pure-Python).
    """
    # Arrange
    expected = ALGORITHMS[name].check

    # Act / Assert
    for chunks in _CHUNKINGS:
        actual = _digest(crc_stream(name), chunks)
        assert actual == expected, (
            f"{name}: {chunks!r} gave {actual:#x}, expected {expected:#x}"
        )


@pytest.mark.parametrize("name", _NAMES)
def test_stream_matches_generic_crc(name: str) -> None:
    """Streaming agrees with the one-shot ``generic_crc`` for every algorithm."""
    # Arrange
    a = ALGORITHMS[name]
    expected = generic_crc(_DATA, a)

    # Act
    actual = _digest(crc_stream(name), [b"123", b"456", b"789"])

    # Assert
    assert actual == expected, (
        f"{name}: stream {actual:#x} != generic_crc {expected:#x}"
    )


# ── pure-Python backend forced across the whole catalogue ─────────────────


@pytest.fixture
def force_pure_python(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``_make_backend`` fall through to ``_PyBackend`` for every algorithm.

    The C extension (when built) and the zlib fast-path would otherwise win, so
    the reference state machine would never be exercised through the public API.
    """
    monkeypatch.setattr("crcglot.stream._CCrcStream", None)
    monkeypatch.setattr("crcglot.stream._ZLIB_FAST_PATHS", {})


@pytest.mark.parametrize("name", _NAMES)
def test_pure_python_backend_matches_check(name: str, force_pure_python: None) -> None:
    """The pure-Python fallback reproduces every check value, any split."""
    # Arrange
    expected = ALGORITHMS[name].check

    # Act / Assert -- forced fallback means crc32/jamcrc run pure-Python too.
    stream = crc_stream(name)
    assert isinstance(stream._backend, _PyBackend), f"{name}: expected pure-Python"
    for chunks in _CHUNKINGS:
        actual = _digest(crc_stream(name), chunks)
        assert actual == expected, f"{name}: {chunks!r} gave {actual:#x}"


# ── segmentation: every split position, both backends ─────────────────────


@pytest.fixture(params=["default", "pure-python"])
def backend(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Run the test twice: real backend dispatch, then the pure-Python fallback.

    The forced case reuses the ``force_pure_python`` monkeypatching so the
    reference state machine is exercised through the public API even when the
    C extension and zlib fast-path are available.
    """
    if request.param == "pure-python":
        monkeypatch.setattr("crcglot.stream._CCrcStream", None)
        monkeypatch.setattr("crcglot.stream._ZLIB_FAST_PATHS", {})
    return request.param


class TestSegmentation:
    """Any segmentation of a message digests to the same CRC as the one-shot.

    Exhaustive over split positions, not just a few curated framings: every
    two-part split of the 9-byte check string, every two-part split of a
    33-byte message, and the fully segmented byte-at-a-time feed.  Runs across
    the whole catalogue (crc12-umts, the one ``refin != refout`` entry, rides
    along) on both the default backend dispatch and the forced pure-Python
    fallback.
    """

    _LONGER = bytes(range(1, 34))

    def _stream(self, name: str, backend: str) -> CrcStream:
        stream = crc_stream(name)
        if backend == "pure-python":
            assert isinstance(stream._backend, _PyBackend), (
                f"{name}: expected the forced pure-Python backend"
            )
        return stream

    @pytest.mark.parametrize("name", _NAMES)
    def test_every_split_position_of_check_string_matches_check(
        self, name: str, backend: str
    ) -> None:
        # Arrange
        expected = ALGORITHMS[name].check

        # Act / Assert -- all ten two-part splits, including the empty ends.
        for i in range(len(_DATA) + 1):
            actual = _digest(self._stream(name, backend), [_DATA[:i], _DATA[i:]])
            assert actual == expected, (
                f"{name} ({backend}) split at {i}: {actual:#x} != check {expected:#x}"
            )

    @pytest.mark.parametrize("name", _NAMES)
    def test_byte_at_a_time_updates_match_check(self, name: str, backend: str) -> None:
        # Arrange
        expected = ALGORITHMS[name].check

        # Act -- nine single-byte updates, the fully segmented feed.
        stream = self._stream(name, backend)
        for i in range(len(_DATA)):
            stream.update(_DATA[i : i + 1])
        actual = stream.digest()

        # Assert
        assert actual == expected, (
            f"{name} ({backend}) byte-at-a-time: {actual:#x} != check {expected:#x}"
        )

    @pytest.mark.parametrize("name", _NAMES)
    def test_every_split_position_of_longer_message_matches_one_shot(
        self, name: str, backend: str
    ) -> None:
        # Arrange -- the one-shot CRC is the reference; 33 bytes = 34 positions.
        algo = ALGORITHMS[name]
        expected = generic_crc(self._LONGER, algo)

        # Act / Assert
        for i in range(len(self._LONGER) + 1):
            actual = _digest(
                self._stream(name, backend), [self._LONGER[:i], self._LONGER[i:]]
            )
            assert actual == expected, (
                f"{name} ({backend}) split at {i}: {actual:#x} != "
                f"one-shot {expected:#x}"
            )


# ── chunking invariance over arbitrary n-way splits ───────────────────────


@st.composite
def _message_and_chunking(draw) -> tuple[bytes, list[bytes]]:
    """Draw a message and an arbitrary segmentation of it.

    Cut points are drawn independently and sorted, so duplicates fall out
    naturally as **empty chunks in mid-stream** -- a shape the curated
    framings only cover at the ends.  Messages run to 400 bytes because the
    C extension's slice-by-8 path consumes 8-byte blocks with a byte-wise
    tail: a many-chunk feed at that length crosses the block/tail transition
    dozens of times, where a two-part split of 33 bytes crosses it twice.
    """
    message = draw(st.binary(min_size=0, max_size=400))
    cuts = sorted(
        draw(st.lists(st.integers(min_value=0, max_value=len(message)), max_size=24))
    )
    bounds = [0, *cuts, len(message)]
    # Pairwise over bounds: N bounds yield N-1 chunks, so no strict= here.
    chunks = [message[a:b] for a, b in zip(bounds, bounds[1:])]
    return message, chunks


class TestChunkingInvarianceProperty:
    """Any segmentation of any message digests to the one-shot CRC.

    :class:`TestSegmentation` enumerates every *two-part* split of two fixed
    messages across the whole catalogue -- exhaustive on that axis, and kept
    for exactly that reason.  This searches the axis it cannot reach: the
    number of chunkings of an N-byte message grows exponentially in N, so
    n-way feeds with interspersed empty chunks are sampled, not enumerated.
    """

    # The ``backend`` fixture is function-scoped, so Hypothesis warns that it
    # is not re-run per example.  Safe here: it monkeypatches two static
    # module attributes to force the pure-Python path and holds no per-example
    # state, so every example in a run sees the same intended backend.
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(case=_message_and_chunking(), name=st.sampled_from(_NAMES))
    def test_any_chunking_matches_the_one_shot(self, case, name: str, backend: str):
        # Arrange
        message, chunks = case
        expected = generic_crc(message, ALGORITHMS[name])

        # Act
        actual = _digest(crc_stream(name), chunks)

        # Assert
        assert actual == expected, (
            f"{name} ({backend}): {len(chunks)} chunks of sizes "
            f"{[len(c) for c in chunks]} over a {len(message)}-byte message "
            f"digested {actual:#x}, one-shot is {expected:#x}"
        )


# ── backend selection ─────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["crc32", "crc32-jamcrc"])
def test_fast_path_uses_zlib_backend(name: str) -> None:
    """crc32 / jamcrc select the stdlib zlib backend and still match."""
    # Act
    stream = crc_stream(name)

    # Assert
    assert isinstance(stream._backend, _ZlibBackend), f"{name}: expected zlib backend"
    stream.update(_DATA)
    assert stream.digest() == ALGORITHMS[name].check, f"{name}: zlib digest mismatch"


@pytest.mark.skipif(_CCrcStream is None, reason="C extension not built")
@pytest.mark.parametrize("name", ["crc16-modbus", "crc8-bluetooth", "crc64-xz"])
def test_c_extension_backend_matches(name: str) -> None:
    """When built, non-fast-path algorithms run on the C extension backend."""
    # Act
    stream = crc_stream(name)

    # Assert
    assert isinstance(stream._backend, _CCrcStream), f"{name}: expected C backend"
    stream.update(_DATA)
    assert stream.digest() == ALGORITHMS[name].check, f"{name}: C digest mismatch"


# ── hashlib-style semantics ───────────────────────────────────────────────


def test_digest_is_non_destructive() -> None:
    """``digest`` may be called repeatedly without consuming state."""
    # Arrange
    s = crc_stream("crc32")
    s.update(_DATA)

    # Act / Assert
    first, second = s.digest(), s.digest()
    assert first == second == ALGORITHMS["crc32"].check, "digest must be repeatable"
    # ...and update can continue after a digest.
    s.update(b"more")
    assert s.digest() != first, "update after digest must extend the message"


def test_reset_reuses_the_stream() -> None:
    """``reset`` returns to the initial state, matching a fresh stream."""
    # Arrange
    s = crc_stream("crc16-modbus")
    s.update(b"garbage")

    # Act
    s.reset()
    s.update(_DATA)

    # Assert
    assert s.digest() == ALGORITHMS["crc16-modbus"].check, "reset must clear state"


def test_copy_is_independent() -> None:
    """``copy`` branches the state; mutating the copy never touches the original."""
    # Arrange -- both fed the same prefix.
    a = crc_stream("crc8")
    a.update(b"12345")
    b = a.copy()

    # Act -- feed both the same suffix, then diverge the copy.
    a.update(b"6789")
    b.update(b"6789")
    converged = a.digest() == b.digest() == ALGORITHMS["crc8"].check
    b.update(b"divergence")

    # Assert
    assert converged, "copy must share state at the branch point"
    assert a.digest() != b.digest(), "copy must be independent after divergence"


def test_hexdigest_is_zero_padded_to_width() -> None:
    """``hexdigest`` pads to the algorithm's nibble width."""
    # Act / Assert -- crc32 is 8 nibbles, crc8 is 2.
    s32 = crc_stream("crc32")
    s32.update(_DATA)
    assert s32.hexdigest() == "cbf43926", f"crc32 hexdigest: {s32.hexdigest()}"

    s8 = crc_stream("crc8")
    s8.update(_DATA)
    actual_len = len(s8.hexdigest())
    assert actual_len == 2, f"crc8 hexdigest should be 2 nibbles, got {actual_len}"


class TestCrcStreamKeywordValidation:
    """The keyword constructor validates its raw integers like a ``Crc``.

    Regression for Finding 1 of the Fable verification report
    (docs/verification/2026-07-02-fable.md): ``from_name`` / ``from_crc`` /
    ``from_info`` route through ``Crc`` and inherit its validation, but the
    keyword path took raw integers, so ``CrcStream(width=65, ...)`` silently
    computed a 65-bit CRC and ``width=0`` leaked a raw "negative shift
    count".  The constructor now applies the same checks with the same
    messages.
    """

    @pytest.mark.parametrize("bad_width", [0, -3, 65])
    def test_keyword_constructor_rejects_out_of_range_width(self, bad_width):
        # Act / Assert -- the Crc message, not "negative shift count".
        with pytest.raises(
            ValueError, match=f"width must be in 1..64, got {bad_width}"
        ):
            CrcStream(width=bad_width, poly=0x1, init=0)

    def test_keyword_constructor_rejects_out_of_range_poly(self):
        # Act / Assert -- the field validation applies to this door too.
        with pytest.raises(
            ValueError, match="poly must be in 0..0xFF for width 8, got -1"
        ):
            CrcStream(width=8, poly=-1, init=0)

    def test_keyword_constructor_still_accepts_sub_byte_widths(self):
        # Arrange -- CRC-5/USB parameters through the raw keyword door.
        s = CrcStream(
            width=5, poly=0x05, init=0x1F, refin=True, refout=True, xorout=0x1F
        )
        # Act
        s.update(_DATA)
        # Assert -- matches the catalogue's crc5-usb check value.
        actual = s.digest()
        expected = ALGORITHMS["crc5-usb"].check
        assert actual == expected, (
            f"width-5 keyword stream {actual:#x} != crc5-usb check {expected:#x}"
        )


# ── construction surfaces & errors ────────────────────────────────────────


def test_from_info_and_raw_constructor_agree() -> None:
    """``from_info`` and the raw keyword constructor match ``from_name``."""
    # Arrange
    algo = ALGORITHMS["crc16-modbus"]

    # Act
    by_info = _digest(CrcStream.from_info(algo), [_DATA])
    by_raw = _digest(
        CrcStream(
            width=algo.width,
            poly=algo.poly,
            init=algo.init,
            refin=algo.refin,
            refout=algo.refout,
            xorout=algo.xorout,
        ),
        [_DATA],
    )

    # Assert
    assert by_info == by_raw == algo.check, "all construction paths must agree"


def test_unknown_algorithm_raises() -> None:
    """An unknown catalogue name raises ``UnknownAlgorithmError`` (a ``ValueError``).

    Regression: this used to raise a bare ``KeyError``, which ``except ValueError``
    (the type every other unknown-name path uses) silently missed.
    """
    # Act / Assert
    with pytest.raises(UnknownAlgorithmError, match="unknown algorithm"):
        crc_stream("definitely-not-a-crc")


def test_dirty_xorout_is_masked_to_width() -> None:
    """A dirty ``xorout`` (bits above the width) is masked at digest by the
    raw pure-Python backend, matching the raw C engine's finalize.

    Guards the finalize-masking parity of the RAW engines, which take bare
    integers below the validation boundary: without the mask the pure-Python
    backend would leak the high xorout bits while the C/zlib backends would
    not.  The validated doors (``Crc``, ``CrcStream``) now reject a dirty
    xorout outright instead of masking it -- see ``TestCrcFieldValidation``
    and ``TestCrcStreamKeywordValidation`` (Fable report, Finding 4).
    """
    # Arrange -- crc16-modbus params with an xorout bit above width 16.
    from crcglot.catalogue import _generic_crc_python

    w, poly, init, refin, refout, xorout = 16, 0x8005, 0xFFFF, True, True, 1 << 20
    expected = _generic_crc_python(_DATA, w, poly, init, refin, refout, xorout)
    assert expected < (1 << w), "raw engine result must be masked to the width"

    # Act / Assert -- the pure-Python backend explicitly (the one that was lax).
    b = _PyBackend(w, poly, init, refin, refout, xorout)
    b.update(_DATA)
    assert b.digest() == expected, "pure-Python backend must mask to width too"

    # Act / Assert -- the validated public door rejects the dirty value.
    with pytest.raises(ValueError, match="xorout must be in 0..0xFFFF"):
        CrcStream(
            width=w,
            poly=poly,
            init=init,
            refin=refin,
            refout=refout,
            xorout=xorout,
        )
