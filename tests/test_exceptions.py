"""The ``CrcglotError`` hierarchy and the catalogue-aware "unknown algorithm" help.

crcglot answers a missed algorithm name with a suggestion, not "go read the whole
list": a bare width (``crc16``) names its variant family, a typo gets a "did you
mean", and the "where to look next" pointer fits the surface (python / cli / mcp).
Every deliberate error also subclasses the conventional stdlib type, so old
``except ValueError`` handlers keep working while ``except CrcglotError`` now
catches the whole family.

The well-known shortlist (``crc16-modbus`` ahead of ``crc16-cdma2000``) is curated
in ``crcglot.catalogue``; ``TestWellKnownIntegrity`` keeps it from drifting away
from the catalogue it indexes.
"""

from __future__ import annotations

import pytest

from crcglot import (
    ALGORITHMS,
    CrcglotError,
    UnknownAlgorithmError,
    compute,
    crc_stream,
    suggest_algorithms,
)
from crcglot.catalogue import _WELL_KNOWN, unknown_algorithm_error


class TestExceptionHierarchy:
    """Every deliberate error is catchable both as ``CrcglotError`` and as the
    stdlib type it has always been, so adopting the base breaks no caller."""

    def test_unknown_algorithm_is_both_crcglot_error_and_value_error(self):
        # Act
        err = unknown_algorithm_error("nope")

        # Assert -- the new base and the historical stdlib type both apply.
        assert isinstance(err, CrcglotError), "is a CrcglotError"
        assert isinstance(err, ValueError), "is still a ValueError (back-compat)"

    def test_subclass_relationships(self):
        # Assert
        assert issubclass(UnknownAlgorithmError, CrcglotError), (
            "UnknownAlgorithmError is a CrcglotError"
        )
        assert issubclass(UnknownAlgorithmError, ValueError), (
            "UnknownAlgorithmError is a ValueError"
        )


class TestSuggestAlgorithms:
    """``suggest_algorithms`` tiers: exact prefix, bare-width family (well-known
    first), then fuzzy typo match; empty when nothing is close."""

    def test_prefix_match_resolves_a_partial_name(self):
        # Act
        actual = suggest_algorithms("crc16-mod")

        # Assert
        assert actual == ["crc16-modbus"], f"prefix names one variant, got {actual}"

    def test_bare_width_lists_the_family_well_known_first(self):
        # Act
        actual = suggest_algorithms("crc16")

        # Assert -- the recognized variant leads, not the alphabetical head.
        assert actual[0] == "crc16-modbus", f"well-known leads, got {actual[0]!r}"
        assert "crc16-xmodem" in actual, "more well-known variants follow"

    def test_separator_forms_match_the_bare_width(self):
        # Assert -- 'crc-16' and 'crc 16' resolve like 'crc16'.
        expected = suggest_algorithms("crc16")
        assert suggest_algorithms("crc-16") == expected, "dash form matches"
        assert suggest_algorithms("crc 16") == expected, "space form matches"

    def test_fuzzy_match_recovers_a_typo(self):
        # Act
        actual = suggest_algorithms("crc16-modbsu")  # transposed 'modbus'

        # Assert -- the intended name is the top suggestion.
        assert actual[0] == "crc16-modbus", f"typo recovers modbus, got {actual}"

    def test_fuzzy_tier_is_capped_tighter_than_the_family_tier(self):
        # Assert -- past the top match, fuzzy results are noise; cap at 3.
        actual = suggest_algorithms("crc16-modbsu")
        assert len(actual) <= 3, f"fuzzy tier capped at 3, got {len(actual)}"

    def test_no_close_match_returns_empty(self):
        # Assert
        actual = suggest_algorithms("zzzz-not-a-crc")
        assert actual == [], f"nothing close yields no suggestions, got {actual}"

    def test_empty_input_returns_empty(self):
        # Assert
        assert suggest_algorithms("") == [], "empty name yields no suggestions"


class TestUnknownAlgorithmMessage:
    """The built message: family framing for a bare width, "did you mean" for a
    typo, and a surface-appropriate pointer to look further."""

    def test_bare_width_names_the_family_with_a_count_and_example(self):
        # Act
        msg = str(unknown_algorithm_error("crc16"))

        # Assert -- explains the ambiguity (why bare crc16 has no default) and
        # leads with a recognized example.
        assert "CRC-16" in msg, f"names the width family, got {msg!r}"
        assert "31 variants" in msg, "states how many there are"
        assert "crc16-modbus" in msg, "shows a well-known example first"

    def test_typo_offers_did_you_mean(self):
        # Act
        msg = str(unknown_algorithm_error("crc16-modbsu"))

        # Assert
        assert "did you mean crc16-modbus" in msg, f"suggests the fix, got {msg!r}"

    @pytest.mark.parametrize(
        "surface,needle",
        [
            ("python", "crcglot.ALGORITHMS"),
            ("cli", "crcglot list"),
            ("mcp", "crc_list"),
        ],
        ids=["python", "cli", "mcp"],
    )
    def test_pointer_is_surface_specific(self, surface: str, needle: str):
        # Act
        msg = str(unknown_algorithm_error("crc16", surface=surface))

        # Assert -- each surface points at its own tool, not another's.
        assert needle in msg, f"{surface} surface points to {needle!r}; got {msg!r}"

    def test_unknown_surface_falls_back_to_python(self):
        # Assert -- a stray surface label does not crash; it uses the default.
        msg = str(unknown_algorithm_error("crc16", surface="bogus"))
        assert "crcglot.ALGORITHMS" in msg, "unknown surface falls back to python"


class TestWiring:
    """The public entry points raise the typed error, and a legacy
    ``except ValueError`` still catches it."""

    def test_compute_raises_unknown_algorithm_error(self):
        # Act / Assert
        with pytest.raises(UnknownAlgorithmError, match="unknown algorithm"):
            compute(b"123456789", "crc16")

    def test_crc_stream_raises_unknown_algorithm_error(self):
        # Act / Assert
        with pytest.raises(UnknownAlgorithmError, match="unknown algorithm"):
            crc_stream("crc16")

    def test_legacy_except_value_error_still_catches(self):
        # Assert -- the back-compat guarantee: old handlers keep working.
        with pytest.raises(ValueError):
            compute(b"123456789", "crc16")


class TestWellKnownIntegrity:
    """The curated shortlist must reference only real catalogue entries."""

    def test_every_well_known_name_exists_in_the_catalogue(self):
        # Assert -- guards against a rename/removal leaving a dangling example.
        missing = [name for name in _WELL_KNOWN if name not in ALGORITHMS]
        assert missing == [], (
            f"_WELL_KNOWN must reference catalogue entries; missing={missing}"
        )


# ---------------------------------------------------------------------------
# Error paths: every surface, one table (Fable 2026-12-10, text Finding 11)
# ---------------------------------------------------------------------------

#: Phrases from the stdlib or the interpreter that must never reach a user:
#: each one names a mechanism ("byteorder", "fromhex()") instead of the
#: parameter the caller actually passed.
_RAW_STDLIB = (
    "fromhex()",
    "byteorder must be",
    "Only base64 data",
    "has no attribute",
    "not supported between instances",
    "string argument without an encoding",
    "memoryview:",
    "unknown encoding:",
    "codec can't encode",
    "Traceback",
)


def _py(fn, *args, **kwargs):
    return lambda: fn(*args, **kwargs)


def _python_cases():
    import crcglot
    from crcglot import comments

    info = ALGORITHMS["crc32"]
    return [
        (
            "generic_crc-name",
            _py(crcglot.generic_crc, b"abc", "crc32"),
            TypeError,
            "ALGORITHMS['crc32']",
        ),
        (
            "generic_crc_many-name",
            _py(crcglot.generic_crc_many, [b"abc"], "crc32"),
            TypeError,
            "not an algorithm name",
        ),
        (
            "generic_crc-str-data",
            _py(crcglot.generic_crc, "abc", info),
            TypeError,
            "got str",
        ),
        ("compute-int-data", _py(crcglot.compute, 123, "crc32"), TypeError, "got int"),
        (
            "compute-bad-encoding",
            _py(crcglot.compute, "x", "crc32", encoding="utf-99"),
            ValueError,
            "unknown text encoding 'utf-99'",
        ),
        (
            "compute-unencodable",
            _py(crcglot.compute, "é", "crc32", encoding="ascii"),
            ValueError,
            "position 0",
        ),
        ("encode-str", _py(crcglot.encode, "x", "crc32"), TypeError, "encode_text()"),
        (
            "encode_text-bytes",
            _py(crcglot.encode_text, b"x", "crc32"),
            TypeError,
            "encode()",
        ),
        (
            "encode-endianness",
            _py(crcglot.encode, b"x", "crc32", endianness="middle"),
            ValueError,
            "endianness must be",
        ),
        (
            "encode_text-fmt",
            _py(crcglot.encode_text, "x", "crc32", fmt="{nope}"),
            ValueError,
            "unknown placeholder {nope}",
        ),
        (
            "verify-endianness",
            _py(crcglot.verify, b"abcde", "crc32", endianness="middle"),
            ValueError,
            "endianness must be",
        ),
        (
            "detect-endian",
            _py(crcglot.detect, b"abcd", endian="middle"),
            ValueError,
            "endian must be",
        ),
        (
            "detect-mode",
            _py(crcglot.detect, b"abc", mode="octal"),
            ValueError,
            "mode must be",
        ),
        (
            "detect-non-hex",
            _py(crcglot.detect, "zz11", mode="hex"),
            ValueError,
            "'zz11' is not a hex byte string",
        ),
        (
            "identify_trailer-endian",
            _py(crcglot.identify_trailer, b"abcd", endian="middle"),
            ValueError,
            "endian must be",
        ),
        (
            "reverse_packets-order",
            _py(crcglot.reverse_packets, [b"abcd"], crc_byte_order="middle"),
            ValueError,
            "crc_byte_order must be",
        ),
        (
            "Crc-str-width",
            _py(
                crcglot.Crc,
                width="8",
                poly=7,
                init=0,
                refin=False,
                refout=False,
                xorout=0,
            ),
            TypeError,
            "width must be an int",
        ),
        (
            "custom_algorithm-str-poly",
            _py(crcglot.custom_algorithm, width=8, poly="0x07"),
            TypeError,
            "without quotes",
        ),
        (
            "custom_algorithm-str-refin",
            _py(crcglot.custom_algorithm, width=8, poly=7, refin="false"),
            TypeError,
            "refin must be a bool",
        ),
        (
            "variant_info",
            _py(crcglot.variant_info, "fast"),
            crcglot.UnknownNameError,
            "valid: 'bitwise'",
        ),
        (
            "naming_info",
            _py(crcglot.naming_info, "kamel"),
            crcglot.UnknownNameError,
            "did you mean 'camel'",
        ),
        (
            "format_info",
            _py(crcglot.format_info, "x"),
            crcglot.UnknownNameError,
            "'crclink'",
        ),
        (
            "trailer_info",
            _py(crcglot.trailer_info, "crc32"),
            crcglot.UnknownNameError,
            "is a CRC",
        ),
        (
            "style_info",
            _py(comments.style_info, "x"),
            crcglot.UnknownNameError,
            "'plain'",
        ),
        (
            "generate_c-unknown",
            _py(crcglot.generate_c, "crc99"),
            UnknownAlgorithmError,
            "did you mean",
        ),
        (
            "generator-sub-byte-table",
            _py(crcglot.generate_rust, "crc5-usb", variant="table"),
            ValueError,
            "needs width 8 or more",
        ),
    ]


_CLI_CASES = [
    (
        "encode-fmt",
        ["encode", "crc32", "x", "--fmt", "{nope}"],
        "unknown placeholder {nope}",
    ),
    (
        "encode-encoding",
        ["encode", "crc32", "x", "--encoding", "utf-99"],
        "unknown text encoding",
    ),
    (
        "compute-encoding",
        ["compute", "crc32", "x", "--encoding", "utf-99"],
        "unknown text encoding",
    ),
    (
        "compute-unencodable",
        ["compute", "crc32", "é", "--encoding", "ascii"],
        "has no 'ascii' form",
    ),
    (
        "detect-text-encoding",
        ["detect", "--text", "abc 1234", "--encoding", "utf-99"],
        "unknown text encoding",
    ),
    (
        "reverse-crc-bytes",
        ["reverse", "--hex", "0102", "--crc-bytes", "99"],
        "too short for a 99-byte CRC",
    ),
    ("detect-non-hex", ["detect", "--hex", "zz11"], "'zz11' is not a hex byte string"),
    ("verify-unknown", ["verify", "crc99", "--hex", "31"], "crcglot list"),
    ("codegen-stray-custom-key", ["c", "crc32", "width=8"], "--custom parameter"),
    (
        "codegen-misspelled-key",
        ["c", "--custom", "width=8", "poly=7", "xor_out=1"],
        "did you mean xorout=",
    ),
]


_MCP_CASES = [
    (
        "compute-encoding",
        "crc_compute",
        {"algorithm": "crc32", "data_text": "x", "encoding": "utf-99"},
        "unknown text encoding",
    ),
    (
        "encode-fmt",
        "crc_encode",
        {"algorithm": "crc32", "data_text": "x", "fmt": "{nope}"},
        "unknown placeholder",
    ),
    (
        "reverse-non-hex",
        "crc_reverse",
        {"packets": ["zz"]},
        "packets[0] is not a hex string: got 'zz'",
    ),
    (
        "compute-bad-b64",
        "crc_compute",
        {"algorithm": "crc32", "data_b64": "not base64!!"},
        "got 'not base64!!'",
    ),
    (
        "custom-refin-maybe",
        "crc_compute",
        {"custom_params": {"width": 8, "poly": 7, "refin": "maybe"}, "data_text": "x"},
        "must be true or false",
    ),
    (
        "custom-unknown-key",
        "crc_compute",
        {"custom_params": {"width": 8, "poly": 7, "xor_out": 1}, "data_text": "x"},
        "did you mean 'xorout'",
    ),
    ("detect-nothing", "crc_detect", {}, "supply 'packets'"),
]


class TestErrorPathsSpeakTheCallersLanguage:
    """Every bad input gets a message that names the parameter and echoes it.

    The Fable 2026-12-10 text review (Finding 11) found tracebacks on the CLI,
    empty MCP errors, raw stdlib text ("byteorder must be either 'little' or
    'big'" for a parameter called ``endianness``) and bare ``KeyError`` /
    ``None`` from lookups.  One table per surface: each row is a bad call, the
    error it must raise, and a phrase the message must carry; ``_RAW_STDLIB``
    lists phrases no message may carry.  A new public parameter gets a row here.
    """

    @pytest.mark.parametrize(
        ("call", "exc", "needle"),
        [pytest.param(c, e, n, id=i) for i, c, e, n in _python_cases()],
    )
    def test_python_api(self, call, exc, needle):
        # Act
        with pytest.raises(exc) as info:
            call()
        message = str(info.value)

        # Assert
        assert needle in message, f"message must say {needle!r}; got {message!r}"
        leaked = [r for r in _RAW_STDLIB if r in message]
        assert leaked == [], f"raw stdlib text {leaked} in {message!r}"

    @pytest.mark.parametrize(
        ("argv", "needle"), [pytest.param(a, n, id=i) for i, a, n in _CLI_CASES]
    )
    def test_cli_exits_2_with_a_message(self, capsys, argv, needle):
        from crcglot.cli import main

        # Act -- an uncaught exception here is the traceback the user saw.
        rc = main(argv)
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, f"{argv} must exit 2 (input error); got {rc}, stderr {err!r}"
        assert err.startswith("Error:"), f"CLI errors start with 'Error:': {err!r}"
        assert needle in err, f"stderr must say {needle!r}; got {err!r}"
        leaked = [r for r in _RAW_STDLIB if r in err]
        assert leaked == [], f"raw stdlib text {leaked} in {err!r}"

    def test_cli_detect_with_no_input_is_an_input_error(self, capsys, monkeypatch):
        """``crcglot detect`` with nothing on stdin printed "No match." and
        exited 1, the code for a real non-match."""
        import io

        from crcglot.cli import main

        # Arrange -- an empty, non-terminal stdin.
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b"")))

        # Act
        rc = main(["detect"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, f"no input must exit 2; got {rc}"
        assert "no input" in err, f"stderr must say there was no input: {err!r}"

    @pytest.mark.parametrize(
        ("tool", "args", "needle"),
        [pytest.param(t, a, n, id=i) for i, t, a, n in _MCP_CASES],
    )
    def test_mcp_tool_error_carries_the_message(self, tool, args, needle):
        pytest.importorskip("mcp")
        import asyncio

        from crcglot.mcp.server import build_server

        # Act
        with pytest.raises(Exception) as info:
            asyncio.run(build_server().call_tool(tool, args))
        message = str(info.value)

        # Assert
        assert needle in message, f"{tool} error must say {needle!r}; got {message!r}"
        leaked = [r for r in _RAW_STDLIB if r in message]
        assert leaked == [], f"raw stdlib text {leaked} in {message!r}"
