"""Tests for the crcglot CLI.

Strategy: call ``crcglot.cli.main(argv)`` directly with an explicit
argv list -- no subprocess.  ``capsys`` captures stdout/stderr;
``monkeypatch.chdir(tmp_path)`` isolates filesystem writes for the
``file=STEM`` output path.

Coverage targets the public surface (subcommands, options, error
paths, both output modes) plus the small helpers (_parse_int,
_parse_bool, _parse_kv_tokens) which are unit-tested directly because
their behavior is the contract for every codegen invocation.  Filename
/ identifier sanitizing now lives in crcglot (LanguageInfo.validate_symbol),
exercised here and in test_generate_files.py.

All tests are fast (no toolchain calls); the CRC generators are
already execution-verified in test_{c,rust,vhdl,python}_gen.py.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from crcglot import LANGUAGES
from crcglot.cli import (
    _hex_to_bytes,
    _parse_bool,
    _parse_int,
    _parse_kv_tokens,
    build_parser,
    main,
)


# ─────────────────────────────────────────────────────────────────────
# Helper functions -- unit tested directly.
# ─────────────────────────────────────────────────────────────────────


class TestParseInt:
    """``_parse_int`` accepts hex (0x...) or decimal; case-insensitive on prefix."""

    @pytest.mark.parametrize(
        "value,expected",
        [
            ("0", 0),
            ("42", 42),
            ("0xFF", 255),
            ("0xff", 255),
            ("0X10", 16),
            ("  0x1234  ", 0x1234),
            ("65535", 65535),
        ],
    )
    def test_valid(self, value, expected):
        assert _parse_int(value) == expected

    @pytest.mark.parametrize("value", ["", "abc", "0xZZ", "12.5", "0x"])
    def test_invalid_raises(self, value):
        with pytest.raises(ValueError):
            _parse_int(value)

    def test_invalid_message_echoes_the_input(self):
        # Assert -- the message shows what the user typed, not a raw int() error.
        with pytest.raises(ValueError, match=r"got 'nope'"):
            _parse_int("nope")


class TestHexToBytes:
    """``_hex_to_bytes`` decodes hex, and on failure echoes the bad input rather
    than leaking the raw ``bytes.fromhex`` message."""

    def test_valid_decode(self):
        # Act
        actual = _hex_to_bytes("48656c6c6f")

        # Assert
        assert actual == b"Hello", f"decodes hex digits, got {actual!r}"

    def test_invalid_echoes_input_and_hides_fromhex(self):
        # Act / Assert -- the message names the bad input and the rule.
        with pytest.raises(ValueError, match=r"invalid hex string '12g4'"):
            _hex_to_bytes("12g4")

        # Assert -- the raw stdlib phrasing does not leak through.
        with pytest.raises(ValueError) as excinfo:
            _hex_to_bytes("12g4")
        assert "fromhex" not in str(excinfo.value), (
            f"raw fromhex message must not leak; got {excinfo.value!r}"
        )

    def test_cli_identify_hex_error_is_clean(self, capsys):
        # Act -- a non-hex --hex argument to a real command (identify/reverse/
        # verify decode at the CLI boundary, unlike detect which parses hex
        # internally and just reports no match).
        rc = main(["identify", "--hex", "12g4"])
        _out, err = capsys.readouterr()

        # Assert -- exit 2, the input echoed, no raw fromhex leak.
        assert rc == 2, f"bad hex exits 2, got {rc}"
        assert "12g4" in err, f"echoes the bad input; got {err!r}"
        assert "fromhex" not in err, f"no raw stdlib message; got {err!r}"


class TestParseBool:
    """``_parse_bool`` is permissive: true/false/1/0/yes/no/on/off, any case."""

    @pytest.mark.parametrize(
        "value",
        [
            "true",
            "True",
            "TRUE",
            "1",
            "yes",
            "YES",
            "on",
            "ON",
            "  true  ",
        ],
    )
    def test_truthy(self, value):
        assert _parse_bool(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            "false",
            "False",
            "FALSE",
            "0",
            "no",
            "NO",
            "off",
            "OFF",
            "  false  ",
        ],
    )
    def test_falsy(self, value):
        assert _parse_bool(value) is False

    @pytest.mark.parametrize("value", ["maybe", "", "2", "y", "n"])
    def test_invalid_raises(self, value):
        with pytest.raises(ValueError, match="expected true/false"):
            _parse_bool(value)


class TestValidateSymbol:
    """``LanguageInfo.validate_symbol`` sanitizes a stem to a valid identifier
    base (basename, ``-`` / ``.`` -> ``_``).  crcglot owns this now -- the CLI's
    private ``_symbol_from_stem`` moved here.  Strict (filename == class)
    targets additionally reject a stem that can't be a legal class name."""

    @pytest.mark.parametrize(
        "stem,expected",
        [
            ("mycrc", "mycrc"),
            ("my-crc", "my_crc"),
            ("crc16.modbus", "crc16_modbus"),
            ("path/to/my-file", "my_file"),
            ("a-b.c-d", "a_b_c_d"),
        ],
    )
    def test_basenames_and_substitutions(self, stem, expected):
        assert LANGUAGES["rust"].validate_symbol(stem) == expected

    def test_pascal_target_rejects_illegal_class(self):
        # Java's file == class, so a stem that PascalCases to an illegal
        # identifier (leading digit) is rejected up front.
        with pytest.raises(ValueError, match="not a legal"):
            LANGUAGES["java"].validate_symbol("3bad")


class TestParseKvTokens:
    """``_parse_kv_tokens`` splits CLI tokens into recognized key=value
    pairs vs bare positional tokens.  Only keys in the allowlist
    (width/poly/init/refin/refout/xorout/name/desc/file/symbol) are
    captured as kv; everything else stays bare."""

    def test_only_known_keys_are_kv(self):
        kv, bare = _parse_kv_tokens(
            ["width=16", "poly=0x8005", "crc32", "unknown=val"],
        )
        assert kv == {"width": "16", "poly": "0x8005"}
        assert bare == ["crc32", "unknown=val"]

    def test_file_and_symbol_are_kv(self):
        kv, bare = _parse_kv_tokens(["file=out", "symbol=my_func", "crc32"])
        assert kv == {"file": "out", "symbol": "my_func"}
        assert bare == ["crc32"]

    def test_empty_tokens_yields_empty(self):
        kv, bare = _parse_kv_tokens([])
        assert kv == {}
        assert bare == []

    def test_value_can_contain_equals(self):
        # desc=foo=bar -- split on first '='
        kv, bare = _parse_kv_tokens(["desc=foo=bar"])
        assert kv == {"desc": "foo=bar"}
        assert bare == []


# ─────────────────────────────────────────────────────────────────────
# `crcglot list`
# ─────────────────────────────────────────────────────────────────────


class TestListCommand:
    def test_list_all(self, capsys):
        rc = main(["list"])
        out, _err = capsys.readouterr()
        assert rc == 0
        # At least crc32 and crc16-modbus should appear.
        assert "crc32" in out
        assert "crc16-modbus" in out
        assert "width=" in out

    def test_list_with_glob(self, capsys):
        rc = main(["list", "crc16-*"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crc16-modbus" in out
        assert "crc16-xmodem" in out
        # crc32 should NOT match crc16-*
        for line in out.splitlines():
            algo = line.strip().split()[0] if line.strip() else ""
            if algo:
                assert algo.startswith("crc16-"), (
                    f"glob 'crc16-*' leaked non-matching {algo!r}"
                )

    def test_list_no_match_returns_1(self, capsys):
        rc = main(["list", "nonexistent-*"])
        _out, err = capsys.readouterr()
        assert rc == 1
        assert "No algorithms match" in err

    def test_list_json_contains_full_params(self, capsys):
        rc = main(["list", "crc32", "--json"])
        out, _err = capsys.readouterr()
        assert rc == 0
        payload = json.loads(out)
        assert payload["count"] == 1
        actual = payload["algorithms"][0]
        assert actual["name"] == "crc32"
        assert actual["width"] == 32
        assert actual["poly_hex"] == "0x04C11DB7"
        assert actual["check_hex"] == "0xCBF43926"

    def test_list_json_respects_glob_filter(self, capsys):
        rc = main(["list", "crc16-*", "--json"])
        out, _err = capsys.readouterr()
        assert rc == 0
        payload = json.loads(out)
        names = [entry["name"] for entry in payload["algorithms"]]
        assert names, "expected at least one crc16-* algorithm"
        assert all(name.startswith("crc16-") for name in names)


# ─────────────────────────────────────────────────────────────────────
# `crcglot info`
# ─────────────────────────────────────────────────────────────────────


class TestInfoCommand:
    def test_info_known_algorithm(self, capsys):
        rc = main(["info", "crc32"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crc32" in out
        assert "width:" in out
        assert "poly:" in out
        assert "0x04C11DB7" in out
        assert "check:" in out

    def test_info_includes_desc_when_present(self, capsys):
        # crc16-modbus has a desc in the catalogue.
        rc = main(["info", "crc16-modbus"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "desc:" in out

    def test_info_unknown_algorithm_returns_2(self, capsys):
        # Act
        rc = main(["info", "totally-fake-crc"])
        _out, err = capsys.readouterr()

        # Assert -- exit 2 (unknown input), now matching the other commands that
        # reject a bad algorithm, with the name echoed in the message.
        assert rc == 2, f"unknown algorithm exits 2, got {rc}"
        assert "unknown algorithm 'totally-fake-crc'" in err, (
            f"the message echoes the bad name; got {err!r}"
        )


# ─────────────────────────────────────────────────────────────────────
# `crcglot vectors`
# ─────────────────────────────────────────────────────────────────────


class TestHelpNamesEveryLanguage:
    """The top-level help and the generator subcommands name every target.

    Regression for Finding 7 of the 2026-12-10 Fable review of crcglot's own
    text (docs/verification/2026-12-10-fable-text.md): ``crcglot --help``
    opened with nine languages, missing Lua and Zig, and the subcommand list
    read "Generate CSHARP source code".  Both now come from ``LANGUAGES``.
    """

    def test_description_lists_every_display_name(self):
        # Arrange
        from crcglot.cli import build_parser

        # Act -- argparse rewraps the text, so compare with whitespace folded.
        actual = " ".join((build_parser().description or "").split())

        # Assert
        missing = [
            i.display_name for i in LANGUAGES.values() if i.display_name not in actual
        ]
        assert missing == [], f"--help description omits {missing}: {actual!r}"

    def test_generator_subcommands_use_the_display_name(self):
        # Arrange
        import argparse

        from crcglot.cli import build_parser

        subs = next(
            a
            for a in build_parser()._actions
            if isinstance(a, argparse._SubParsersAction)
        )
        helps = {c.dest: c.help for c in subs._choices_actions}

        # Act
        actual = {code: helps.get(code) for code in LANGUAGES}

        # Assert
        expected = {
            code: f"Generate {info.display_name} source code"
            for code, info in LANGUAGES.items()
        }
        assert actual == expected, f"subcommand help {actual} != {expected}"


class TestVectorsCommand:
    """`crcglot vectors <name>` surfaces the four self-test goldens."""

    def test_human_output_lists_the_four_inputs(self, capsys):
        # Act
        rc = main(["vectors", "crc32"])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 0, f"vectors crc32 should exit 0, got {rc}"
        for name in ("empty", "check", "all_bytes", "binary_1k"):
            assert name in out, f"human output should list input {name!r}; got {out!r}"
        assert "0xCBF43926" in out, "the check golden should appear in the output"

    def test_json_carries_runnable_input_and_expected(self, capsys):
        # Act
        rc = main(["vectors", "crc32", "--json"])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 0, f"vectors --json should exit 0, got {rc}"
        payload = json.loads(out)
        assert payload["algorithm"] == "crc32", "algorithm name echoed"
        by_input = {v["input"]: v for v in payload["vectors"]}
        actual_check = by_input["check"]["expected_hex"]
        assert actual_check == "0xCBF43926", (
            f"check expected_hex {actual_check} != 0xCBF43926"
        )
        # The check input bytes are the ASCII of "123456789".
        assert by_input["check"]["input_hex"] == b"123456789".hex(), (
            "check input_hex should be the runnable input bytes"
        )

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("crc32", "check anchored to reveng"),
            (
                "crc8-bacnet",
                "parameters from ietf:draft-lynn-6lo-rfc8163-bis-01, "
                "not a reveng catalogue entry",
            ),
        ],
        ids=["reveng-entry", "non-reveng-entry"],
    )
    def test_provenance_names_the_entry_source(self, capsys, name, expected):
        """Regression for Finding 1 of both 2026-12-10 Fable reviews: the line
        said "check anchored to reveng" for crc8-bacnet too, which reveng does
        not list."""
        # Act
        rc = main(["vectors", name, "--json"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, f"vectors {name} should exit 0, got {rc}"
        actual = json.loads(out)["provenance"]
        assert actual.endswith(expected), (
            f"{name}: provenance should end {expected!r}; got {actual!r}"
        )

    def test_unknown_algorithm_returns_2(self, capsys):
        # Act
        rc = main(["vectors", "totally-fake-crc"])
        _out, err = capsys.readouterr()
        # Assert
        assert rc == 2, f"unknown algorithm exits 2, got {rc}"
        assert "unknown algorithm 'totally-fake-crc'" in err, (
            f"the message echoes the bad name; got {err!r}"
        )


# ─────────────────────────────────────────────────────────────────────
# `crcglot compute`
# ─────────────────────────────────────────────────────────────────────


class TestComputeCommand:
    def test_compute_defaults_to_hex(self, capsys):
        rc = main(["compute", "crc32", "123456789"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert out.strip() == "0xCBF43926"

    def test_compute_dec_override(self, capsys):
        rc = main(["compute", "crc32", "123456789", "--dec"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert out.strip() == "3421780262"


class TestVersionCommand:
    """``crcglot version`` prints ``crcglot.__version__`` -- the same string the
    generated ``Reproduce with crcglot`` block stamps, so the two never drift."""

    def test_version_prints_installed_version(self, capsys):
        # Arrange
        import crcglot

        # Act
        rc = main(["version"])
        out, _err = capsys.readouterr()

        # Assert
        actual = out.strip()
        expected = crcglot.__version__
        assert rc == 0, "version command should exit 0"
        assert actual == expected, f"printed version {actual!r} != {expected!r}"


# ─────────────────────────────────────────────────────────────────────
# Codegen -- stdout path.
# ─────────────────────────────────────────────────────────────────────


class TestCodegenStdout:
    """Without file=STEM, generator output goes to stdout.  C emits
    header + source separated by a blank line; the rest emit a single
    body."""

    def test_python_stdout(self, capsys):
        rc = main(["python", "crc16-modbus"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "def crc16_modbus(" in out

    def test_rust_stdout(self, capsys):
        rc = main(["rust", "crc16-modbus"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "fn crc16_modbus" in out
        assert "u16" in out

    def test_vhdl_stdout(self, capsys):
        rc = main(["vhdl", "crc16-modbus"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "package crc16_modbus_pkg" in out

    def test_c_stdout_emits_header_and_source(self, capsys):
        rc = main(["c", "crc16-modbus"])
        out, _err = capsys.readouterr()
        assert rc == 0
        # Both header bits (extern "C") and source bits (#include) present.
        assert 'extern "C"' in out
        assert '#include "crc16_modbus.h"' in out

    def test_algorithm_name_is_case_insensitive(self, capsys):
        """The codegen path lowercases the algorithm name before lookup."""
        rc = main(["python", "CRC32"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "def crc32(" in out


class TestCodegenProvenance:
    """Provenance is always present: a 'Reproduce with crcglot' comment block
    in every language, plus a linkable const record in C."""

    def test_comment_block_always_present(self, capsys):
        # Act -- no flag; the block is unconditional.
        rc = main(["python", "crc16-xmodem", "--comment", "google"])
        out, _err = capsys.readouterr()

        # Assert
        import crcglot

        assert rc == 0, "codegen should succeed"
        assert f"Reproduce with crcglot {crcglot.__version__}:" in out, (
            "comment block present, stamped with the producing crcglot version"
        )

    def test_c_emits_linkable_record(self, capsys):
        # Act
        rc = main(["c", "crc16-xmodem"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, "C codegen should succeed"
        assert "crcglot_provenance_t crc16_xmodem_provenance" in out, (
            "C output should carry the linkable const provenance record"
        )
        assert "#ifndef CRCGLOT_NO_PROVENANCE" in out, "record is macro-guarded"

    def test_no_prov_flag_exists(self):
        """The provenance is unconditional, so there is no --prov flag."""
        # Act / Assert -- argparse rejects the removed flag with a nonzero exit.
        with pytest.raises(SystemExit) as exc:
            main(["c", "crc16-xmodem", "--prov"])
        assert exc.value.code != 0, "--prov should no longer be a recognised flag"


# ─────────────────────────────────────────────────────────────────────
# Codegen -- file= output path.
# ─────────────────────────────────────────────────────────────────────


class TestCodegenFile:
    """With file=STEM, generators write files (relative to cwd) and
    print 'Wrote <path>' for each.  C writes .h + .c; others one file."""

    def test_python_file(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        rc = main(["python", "crc16-modbus", "file=mycrc"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert (tmp_path / "mycrc.py").exists()
        # file=mycrc derives symbol from stem -> def mycrc(...).
        assert "def mycrc(" in (tmp_path / "mycrc.py").read_text()
        assert "Wrote" in out and "mycrc.py" in out

    def test_rust_file(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        rc = main(["rust", "crc16-modbus", "file=mycrc"])
        assert rc == 0
        assert (tmp_path / "mycrc.rs").exists()
        out, _err = capsys.readouterr()
        assert "mycrc.rs" in out

    def test_vhdl_file(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        rc = main(["vhdl", "crc16-modbus", "file=mycrc"])
        assert rc == 0
        assert (tmp_path / "mycrc.vhd").exists()

    def test_c_file_writes_both_h_and_c(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "crc16-modbus", "file=mycrc"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert (tmp_path / "mycrc.h").exists()
        assert (tmp_path / "mycrc.c").exists()
        # Wrote line appears for each file.
        assert out.count("Wrote") == 2

    def test_file_with_dash_in_stem(self, tmp_path, monkeypatch):
        """file= is sanitized to a valid identifier (- and . become _) for
        BOTH the filename and the in-code symbol, so they match (a dashed
        Python file name wouldn't be importable as a module anyway)."""
        monkeypatch.chdir(tmp_path)
        rc = main(["python", "crc16-modbus", "file=my-crc"])
        assert rc == 0
        body = (tmp_path / "my_crc.py").read_text()
        assert "def my_crc(" in body

    def test_empty_file_value_returns_2(self, capsys):
        rc = main(["python", "crc16-modbus", "file="])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "file= requires a value" in err

    def test_empty_symbol_value_returns_2(self, capsys):
        rc = main(["python", "crc16-modbus", "symbol="])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "symbol= requires a value" in err

    def test_written_file_ends_with_newline(self, tmp_path, monkeypatch):
        """The file= write terminates the file with a newline, matching the
        stdout path (regression: file= dropped the trailing newline)."""
        # Act
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "crc16-modbus", "file=mycrc"])

        # Assert -- both members of the pair end with a newline.
        assert rc == 0, "codegen should succeed"
        for ext in (".h", ".c"):
            text = (tmp_path / f"mycrc{ext}").read_text()
            assert text.endswith("\n"), f"mycrc{ext} should end with a newline"

    def test_file_stem_does_not_relabel_the_algorithm(self, tmp_path, monkeypatch):
        """file= renames the file + identifier but keeps the algorithm label
        (regression: the stem leaked into the reproduce-with ``algorithm`` and
        the C record).  The command names both: the algorithm, and name=."""
        # Act -- the user's exact case: catalogue name vs a distinct file stem.
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "crc16-xmodem", "file=mycrc"])

        # Assert
        assert rc == 0, "codegen should succeed"
        src = (tmp_path / "mycrc.c").read_text()
        command = (
            "crcglot c crc16-xmodem --table --comment=plain --naming=snake name=mycrc"
        )
        assert command in src, "block names the catalogue algorithm and the stem"
        assert f'.command = "{command}"' in src, "record carries the same command"
        assert "mycrc(" in src, "the identifier still follows the file stem"

    @pytest.mark.parametrize(
        ("token", "stem"),
        [
            ("file=sub/dir/mycrc", "mycrc"),
            ("file=../mycrc", "mycrc"),
            ("file=C:/out/mycrc", "mycrc"),
            ("file=out\\mycrc", "mycrc"),
            ("name=out/mycrc", "mycrc"),
        ],
        ids=["subfolder", "parent", "absolute", "backslash", "name"],
    )
    def test_a_path_is_refused_not_stripped(
        self, token, stem, tmp_path, monkeypatch, capsys
    ):
        """Regression for Fable 2026-12-10, generated Finding 11: the folder
        was dropped silently, so ``file=sub/dir/mycrc`` wrote ./mycrc.h."""
        # Arrange
        monkeypatch.chdir(tmp_path)
        key, _, value = token.partition("=")

        # Act
        rc = main(["c", "crc16-xmodem", token])
        _out, err = capsys.readouterr()
        written = sorted(p.name for p in tmp_path.rglob("*"))

        # Assert
        assert rc == 2, f"{token}: exit {rc}, expected 2"
        assert written == [], f"{token}: wrote {written}"
        assert f"got {value!r}" in err, f"{token}: the value is not echoed: {err}"
        assert f"pass {key}={stem!r}" in err, f"{token}: no fix suggested: {err}"


# ─────────────────────────────────────────────────────────────────────
# Codegen -- multiple algorithms bundled into one output file.
# ─────────────────────────────────────────────────────────────────────


class TestCodegenMultiAlgorithm:
    """Passing >1 catalogue name emits every algorithm into one file (or
    one .h/.c pair for C).  Per-symbol table names make the bundle
    collision-free; single-algorithm output is unchanged."""

    def test_python_bundle_one_file_all_symbols(self, tmp_path, monkeypatch, capsys):
        # Arrange / Act
        monkeypatch.chdir(tmp_path)
        rc = main(["python", "crc32", "crc16-modbus", "crc8", "file=multi"])
        out, _err = capsys.readouterr()

        # Assert -- one file with all three functions.
        body = (tmp_path / "multi.py").read_text()
        assert rc == 0, "bundle exits 0"
        for fn in ("def crc32(", "def crc16_modbus(", "def crc8("):
            assert fn in body, f"{fn} present in bundle"
        actual_files = sorted(p.name for p in tmp_path.iterdir())
        expected_files = ["multi.py"]
        assert actual_files == expected_files, "exactly one output file"

    def test_c_bundle_combined_header_and_source(self, tmp_path, monkeypatch, capsys):
        # Act
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "crc32", "crc16-modbus", "crc8", "file=multi"])
        _out, _err = capsys.readouterr()

        # Assert -- one .h + one .c; combined .c includes ONLY the merged
        # header (each source's own per-symbol include was rewritten away).
        assert rc == 0, "bundle exits 0"
        source = (tmp_path / "multi.c").read_text()
        header = (tmp_path / "multi.h").read_text()
        actual_includes = source.count('#include "')
        assert actual_includes == 1, "exactly one quoted include in combined .c"
        assert '#include "multi.h"' in source, "combined .c includes the merged header"
        for guard in ("CRC32_H", "CRC16_MODBUS_H", "CRC8_H"):
            assert f"#ifndef {guard}" in header, f"{guard} guard present"

    def test_go_bundle_one_package_clause(self, tmp_path, monkeypatch, capsys):
        # Act
        monkeypatch.chdir(tmp_path)
        rc = main(["go", "crc32", "crc16-modbus", "file=multi"])
        _out, _err = capsys.readouterr()

        # Assert -- Go allows exactly one package clause per file.
        body = (tmp_path / "multi.go").read_text()
        actual_pkg = body.count("package crc")
        assert rc == 0, "bundle exits 0"
        assert actual_pkg == 1, "exactly one package clause"

    def test_csharp_bundle_one_using_directive(self, tmp_path, monkeypatch, capsys):
        # Act
        monkeypatch.chdir(tmp_path)
        rc = main(["csharp", "crc32", "crc16-modbus", "crc8", "file=multi"])
        _out, _err = capsys.readouterr()

        # Assert -- the bundle file is named after its PascalCase class
        # (file=multi -> Multi.cs, the C# convention), with one hoisted
        # `using System;` (a second, following a type, would not compile) and a
        # distinct class per algorithm.  The filename assertion is load-bearing:
        # reading "multi.cs" passed on case-insensitive Windows but is a real
        # file on case-sensitive Linux, so the wrong case must fail here.
        actual_files = sorted(p.name for p in tmp_path.iterdir())
        assert actual_files == ["Multi.cs"], (
            f"C# names the file after its PascalCase class, not the literal "
            f"stem; got {actual_files}"
        )
        body = (tmp_path / "Multi.cs").read_text()
        actual_using = body.count("using System;")
        actual_classes = body.count("public static class")
        assert rc == 0, "bundle exits 0"
        assert actual_using == 1, "exactly one using directive"
        assert actual_classes == 3, "one class per algorithm"

    def test_duplicate_names_deduped(self, capsys):
        # Act -- the same algorithm twice collapses to one copy.  (No file=,
        # so the symbol stays the algorithm name rather than a stem rename.)
        rc = main(["python", "crc32", "crc32"])
        out, _err = capsys.readouterr()

        # Assert
        actual_defs = out.count("def crc32(")
        assert rc == 0, "dedup exits 0"
        assert actual_defs == 1, "duplicate name emitted once"

    def test_bundle_to_stdout(self, capsys):
        # Act -- no file= bundles to stdout.
        rc = main(["rust", "crc32", "crc16-modbus"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, "stdout bundle exits 0"
        assert "fn crc32(" in out and "fn crc16_modbus(" in out, "both functions"

    def test_symbol_with_multiple_is_error(self, capsys):
        # Act
        rc = main(["c", "crc32", "crc16-modbus", "symbol=foo"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "symbol= with >1 algorithm is rejected"
        assert "symbol=" in err and "single function" in err, "explains why"

    def test_unknown_name_in_bundle_fails_fast(self, tmp_path, monkeypatch, capsys):
        # Act -- one bad name aborts the whole bundle, nothing written.
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "crc32", "bogus", "crc8", "file=multi"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "unknown name in list exits 2"
        assert "bogus" in err, "names the offending algorithm"
        actual_files = list(tmp_path.iterdir())
        assert actual_files == [], "nothing written on error"


# ─────────────────────────────────────────────────────────────────────
# Codegen -- options (--table, --slice8, mutual exclusion, fallbacks).
# ─────────────────────────────────────────────────────────────────────


class TestCodegenOptions:
    def test_table_python(self, capsys):
        rc = main(["python", "crc16-modbus", "--table"])
        out, _err = capsys.readouterr()
        assert rc == 0
        # Table-driven Python embeds a per-symbol module-level table.
        assert "_crcglot_table_crc16_modbus = (" in out

    def test_table_c(self, capsys):
        rc = main(["c", "crc16-modbus", "--table"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_table_crc16_modbus[256]" in out

    def test_slice8_c_crc32(self, capsys):
        rc = main(["c", "crc32", "--slice8"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_slice_crc32[8][256]" in out

    def test_slice8_rust_crc32(self, capsys):
        rc = main(["rust", "crc32", "--slice8"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "CRCGLOT_SLICE_CRC32: [[u32; 256]; 8]" in out

    def test_slice8_and_table_mutually_exclusive(self, capsys):
        rc = main(["c", "crc32", "--slice8", "--table"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "mutually exclusive" in err

    def test_slice8_python_falls_back_to_table(self, capsys):
        """Python has no slice8 (CPython's per-integer overhead cancels its
        gain), so the CLI downgrades it to --table and says why on stderr."""
        rc = main(["python", "crc32", "--slice8"])
        out, err = capsys.readouterr()
        assert rc == 0, f"python --slice8 should fall back and exit 0, got {rc}"
        assert "Python has no --slice8" in err, f"fallback note missing: {err!r}"
        # Table-driven output emitted (per-symbol module-level table).
        assert "_crcglot_table_crc32 = (" in out

    def test_slice8_narrow_width_falls_back_to_table(self, capsys):
        # Act
        rc = main(["c", "crc8", "--slice8"])
        out, err = capsys.readouterr()

        # Assert -- the fallback is announced and is what gets stamped.
        assert rc == 0, f"fallback should succeed; stderr {err!r}"
        assert "--slice8 needs width 32 or 64, and crc8 is 8-bit" in err, err
        assert " --table --comment=" in out, "the stamped variant must be table"


class TestGenerationAdvisories:
    """The CLI surfaces faster-path advisories on stderr -- stdout stays a
    clean source file (pipe-safe)."""

    def test_crc32_hints_the_stdlib_on_stderr(self, capsys):
        rc = main(["rust", "crc32"])
        _out, err = capsys.readouterr()
        assert rc == 0
        assert "crc32fast" in err, "rust crc32 should hint the crc32fast crate"

    def test_non_crc32_is_silent(self, capsys):
        rc = main(["c", "crc16-modbus"])
        _out, err = capsys.readouterr()
        assert rc == 0
        assert err == "", "no advisory for a non-crc32 algorithm"

    def test_python_target_warns_to_use_the_package(self, capsys):
        rc = main(["python", "crc8"])
        _out, err = capsys.readouterr()
        assert rc == 0
        assert "package itself" in err, "python target -> 'use the crcglot package'"

    def test_advisory_never_pollutes_stdout(self, capsys):
        main(["rust", "crc32"])
        out, _err = capsys.readouterr()
        assert "Faster CRC-32" not in out, "advisory must stay off stdout"

    def test_custom_crc32_equivalent_is_advised(self, capsys):
        # The CLI has the full params, so a custom CRC that IS crc32 still warns.
        rc = main(
            [
                "c",
                "--custom",
                "width=32",
                "poly=0x04C11DB7",
                "init=0xFFFFFFFF",
                "refin=true",
                "refout=true",
                "xorout=0xFFFFFFFF",
            ]
        )
        _out, err = capsys.readouterr()
        assert rc == 0
        assert "Faster CRC-32" in err, "custom crc32-equivalent should still advise"


class TestCodegenIntentFlags:
    """``--small`` / ``--fast`` are the intent front door: the user says
    what they want and crcglot picks the implementation for the
    (language, width).  ``--table`` / ``--slice8`` remain expert overrides."""

    def test_fast_c_crc32_picks_slice8(self, capsys):
        # width 32 + a slice8-capable language -> slice-by-8.
        rc = main(["c", "crc32", "--fast"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_slice_crc32[8][256]" in out, "fast crc32 should be slice-by-8"

    def test_fast_rust_crc64_picks_slice8(self, capsys):
        # width 64 also gets slice-by-8.
        rc = main(["rust", "crc64-xz", "--fast"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "CRCGLOT_SLICE_CRC64_XZ" in out, "fast crc64 should be slice-by-8"

    def test_fast_narrow_width_picks_table(self, capsys):
        # width 16 can't use slice-by-8, so --fast falls to table-driven --
        # and must NOT error (unlike an explicit --slice8 on width 16).
        rc = main(["c", "crc16-modbus", "--fast"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_table_crc16_modbus[256]" in out, (
            "fast crc16 should be table-driven"
        )
        assert "crcglot_slice" not in out, "width 16 has no slice-by-8"

    def test_fast_python_picks_table(self, capsys):
        # Python lists no slice8 variant, so --fast is table-driven without a
        # fallback note (--fast never asks for an unsupported variant).  stderr
        # still carries the always-on Python-runtime advisory, which is separate.
        rc = main(["python", "crc32", "--fast"])
        out, err = capsys.readouterr()
        assert rc == 0
        assert "_crcglot_table_crc32 = (" in out, "fast python should be table-driven"
        assert "slower than --table" not in err, "no --slice8 fallback note for --fast"

    def test_small_is_bit_by_bit(self, capsys):
        rc = main(["c", "crc32", "--small"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_table" not in out and "crcglot_slice" not in out, (
            "--small should be bit-by-bit, no tables"
        )

    def test_fast_matches_default(self, capsys):
        # The default is now the fastest variant: no flag must be byte-identical
        # to --fast (it flipped from --small in the fast-by-default change).
        rc1 = main(["c", "crc32", "--fast"])
        fast_out, _ = capsys.readouterr()
        rc2 = main(["c", "crc32"])
        default_out, _ = capsys.readouterr()
        assert rc1 == 0 and rc2 == 0
        assert fast_out == default_out, (
            "no flag must equal --fast (fastest is the default)"
        )

    def test_default_is_no_longer_bit_by_bit(self, capsys):
        # Document the flip: a width-32 CRC defaults to a table/slice impl now,
        # not bit-by-bit. --small remains the explicit opt-in to smallest.
        rc = main(["c", "crc32"])
        default_out, _ = capsys.readouterr()
        assert rc == 0
        actual_has_table = (
            "crcglot_table" in default_out or "crcglot_slice" in default_out
        )
        assert actual_has_table, (
            "default should now be fast (table/slice), not bit-by-bit"
        )

    @pytest.mark.parametrize(
        "flags",
        [
            ["--small", "--fast"],
            ["--small", "--table"],
            ["--fast", "--slice8"],
            ["--fast", "--table"],
            ["--small", "--fast", "--table", "--slice8"],
        ],
    )
    def test_selectors_mutually_exclusive(self, flags, capsys):
        rc = main(["c", "crc32", *flags])
        _out, err = capsys.readouterr()
        assert rc == 2, f"{flags} should be rejected"
        assert "mutually exclusive" in err

    def test_fast_custom_width32_picks_slice8(self, capsys):
        # --fast resolves off the custom width= token too.
        rc = main(
            [
                "c",
                "--custom",
                "--fast",
                "width=32",
                "poly=0x04C11DB7",
                "init=0xFFFFFFFF",
                "refin=true",
                "refout=true",
                "xorout=0xFFFFFFFF",
            ]
        )
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "crcglot_slice_crc_custom[8][256]" in out


class TestCodegenSymbolOverride:
    def test_symbol_overrides_function_name(self, capsys):
        rc = main(["python", "crc16-modbus", "symbol=my_check"])
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "def my_check(" in out
        assert "def crc16_modbus(" not in out

    def test_symbol_default_from_file_stem(self, tmp_path, monkeypatch):
        """When file= is given and symbol= is not, symbol is derived
        from the file stem."""
        monkeypatch.chdir(tmp_path)
        rc = main(["python", "crc16-modbus", "file=renamed"])
        assert rc == 0
        body = (tmp_path / "renamed.py").read_text()
        assert "def renamed(" in body


class TestCodegenNaming:
    def test_go_defaults_to_pascal(self, capsys):
        """Go emits PascalCase methods out of the box (no --naming)."""
        # Act
        rc = main(["go", "crc16-modbus"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, "go generation succeeds"
        assert "func Crc16ModbusUpdate(" in out, "default Go naming is PascalCase"
        assert "func crc16_modbus_update(" not in out, "no snake methods"

    def test_naming_flag_overrides_default(self, capsys):
        """``--naming camel`` re-cases the public functions."""
        # Act -- C defaults to snake but offers camel.
        rc = main(["c", "crc16-modbus", "--naming", "camel"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, "c generation with --naming succeeds"
        assert "crc16ModbusUpdate(" in out, "--naming camel cases the functions"

    def test_unsupported_naming_rejected_by_argparse(self, capsys):
        """A convention a language doesn't offer is rejected (exit 2)."""
        # Act / Assert -- Rust is snake-only; argparse rejects the choice.
        with pytest.raises(SystemExit) as exc:
            main(["rust", "crc32", "--naming", "pascal"])
        assert exc.value.code == 2, "argparse rejects an invalid choice with code 2"
        _out, err = capsys.readouterr()
        assert "--naming" in err, "the error names the offending argument"


# ─────────────────────────────────────────────────────────────────────
# Codegen -- catalogue lookup errors.
# ─────────────────────────────────────────────────────────────────────


class TestCodegenCatalogueErrors:
    def test_missing_algorithm_name_returns_2(self, capsys):
        rc = main(["python"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "usage:" in err

    def test_unknown_algorithm_returns_2(self, capsys):
        rc = main(["python", "totally-fake-crc"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "unknown algorithm" in err
        assert "crcglot list" in err


# ─────────────────────────────────────────────────────────────────────
# Codegen -- --custom Rocksoft/Williams parameters.
# ─────────────────────────────────────────────────────────────────────


class TestCodegenCustom:
    """The --custom path takes raw Rocksoft/Williams params instead of
    looking up a name in the catalogue.  Required: width=, poly=.
    Optional: init=, refin=, refout=, xorout=, name=, desc=."""

    def test_custom_python_minimal(self, capsys):
        # Minimal valid invocation -- defaults init=0, refin/refout=false,
        # xorout=0, name=crc_custom.
        rc = main(
            [
                "python",
                "--custom",
                "width=16",
                "poly=0x8005",
            ]
        )
        out, _err = capsys.readouterr()
        assert rc == 0
        # Default name when no name= and no file=.
        assert "def crc_custom(" in out

    def test_custom_python_with_all_params(self, tmp_path, monkeypatch, capsys):
        """Mirror crc16-modbus via --custom -- the generated code should
        compute the canonical 0x4B37 check on b'123456789'."""
        monkeypatch.chdir(tmp_path)
        rc = main(
            [
                "python",
                "--custom",
                "width=16",
                "poly=0x8005",
                "init=0xFFFF",
                "refin=true",
                "refout=true",
                "xorout=0x0000",
                "name=mymodbus",
                "desc=mirror of crc16-modbus",
                "file=mymodbus",
            ]
        )
        assert rc == 0
        body = (tmp_path / "mymodbus.py").read_text()
        ns: dict = {}
        exec(body, ns)
        # mymodbus stem -> mymodbus symbol (no - or . to sanitize).
        assert ns["mymodbus"](b"123456789") == 0x4B37

    def test_custom_c_writes_header_and_source(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        rc = main(
            [
                "c",
                "--custom",
                "width=32",
                "poly=0x04C11DB7",
                "init=0xFFFFFFFF",
                "refin=true",
                "refout=true",
                "xorout=0xFFFFFFFF",
                "file=mycrc",
            ]
        )
        assert rc == 0
        assert (tmp_path / "mycrc.h").exists()
        assert (tmp_path / "mycrc.c").exists()

    def test_custom_missing_width_returns_2(self, capsys):
        rc = main(["c", "--custom", "poly=0x8005"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "width=N and poly=X" in err

    def test_custom_with_algorithm_name_returns_2(self, tmp_path, monkeypatch, capsys):
        # Act -- --custom builds one CRC from params; a stray catalogue name
        # is rejected (not silently dropped) since custom makes one function.
        monkeypatch.chdir(tmp_path)
        rc = main(["c", "--custom", "width=16", "poly=0x8005", "crc32", "file=x"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "--custom with an algorithm name exits 2"
        assert "crc32" in err, "names the offending token"
        actual_files = list(tmp_path.iterdir())
        assert actual_files == [], "nothing written on error"

    def test_custom_missing_poly_returns_2(self, capsys):
        rc = main(["c", "--custom", "width=16"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "width=N and poly=X" in err

    def test_custom_bad_int_returns_2(self, capsys):
        rc = main(["c", "--custom", "width=notanumber", "poly=0x8005"])
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "custom CRC param" in err

    def test_custom_bad_bool_returns_2(self, capsys):
        rc = main(
            [
                "c",
                "--custom",
                "width=16",
                "poly=0x8005",
                "refin=maybe",
            ]
        )
        _out, err = capsys.readouterr()
        assert rc == 2
        assert "custom CRC param" in err

    def test_custom_sub_byte_width_generates(self, tmp_path, monkeypatch):
        """The CLI accepts every width the generators support (1..64); the old
        8/16/32/64-only pre-check rejected sub-byte and non-byte widths the
        Python API and MCP already generated (Fable report, Finding 2)."""
        # Arrange
        monkeypatch.chdir(tmp_path)

        # Act -- CRC-5/USB parameters through --custom
        rc = main(
            [
                "c",
                "--custom",
                "width=5",
                "poly=0x05",
                "init=0x1F",
                "refin=true",
                "refout=true",
                "xorout=0x1F",
                "file=w5",
            ]
        )

        # Assert
        assert rc == 0, "width=5 custom generation exits 0"
        actual = (tmp_path / "w5.c").read_text(encoding="utf-8")
        assert "width=5" in actual, "generated source records the width"

    def test_custom_width_out_of_range_returns_2(self, capsys):
        rc = main(
            [
                "c",
                "--custom",
                "width=65",
                "poly=0x3",
            ]
        )
        _out, err = capsys.readouterr()
        assert rc == 2, "width=65 exits 2"
        assert "width must be in 1..64, got 65" in err, (
            "reports the same 1..64 message as the Python API"
        )

    def test_custom_poly_wider_than_width_returns_2(self, capsys):
        """A poly with bits above the width is rejected, not silently masked
        into a CRC no real algorithm has (Fable report, Finding 4)."""
        rc = main(
            [
                "c",
                "--custom",
                "width=12",
                "poly=0x8005",
            ]
        )
        _out, err = capsys.readouterr()
        assert rc == 2, "out-of-range poly exits 2"
        assert "poly must be in 0..0xFFF for width 12, got 32773" in err, (
            "echoes the field, the valid range, and the offending value"
        )

    def test_custom_slice8_narrow_width_falls_back_to_table(self, capsys):
        # Act
        rc = main(["c", "--custom", "--slice8", "width=16", "poly=0x8005"])
        out, err = capsys.readouterr()

        # Assert
        assert rc == 0, f"fallback should succeed; stderr {err!r}"
        assert "and the custom CRC is 16-bit; using --table instead" in err, err
        assert " --table --comment=" in out, "the stamped variant must be table"

    def test_custom_symbol_overrides_file_derived_name(self, tmp_path, monkeypatch):
        """symbol= wins for the function while file= sets the filename -- the
        file/identifier divergence escape hatch (name= + symbol=)."""
        monkeypatch.chdir(tmp_path)
        rc = main(
            [
                "python",
                "--custom",
                "width=16",
                "poly=0x8005",
                "file=outname",
                "symbol=explicit_sym",
            ]
        )
        assert rc == 0
        body = (tmp_path / "outname.py").read_text()
        assert "def explicit_sym(" in body, "function follows symbol="

    def test_name_and_file_conflict_rejected(self, tmp_path, monkeypatch):
        """name= and file= both name the output (the one knob), so giving both
        with different values is rejected -- use file= + symbol= to diverge."""
        monkeypatch.chdir(tmp_path)
        rc = main(
            [
                "python",
                "--custom",
                "width=16",
                "poly=0x8005",
                "name=mycrc",
                "file=from_file",
            ]
        )
        assert rc == 2, "conflicting name= and file= should be rejected"

    def test_custom_symbol_from_name_when_no_file(self, capsys):
        """No file= and no symbol=: symbol falls back to the custom name=."""
        rc = main(
            [
                "python",
                "--custom",
                "width=16",
                "poly=0x8005",
                "name=from_name",
            ]
        )
        out, _err = capsys.readouterr()
        assert rc == 0
        assert "def from_name(" in out


# ─────────────────────────────────────────────────────────────────────
# Top-level main() -- argparse-driven error paths.
# ─────────────────────────────────────────────────────────────────────


class TestMain:
    def test_no_args_exits_via_argparse(self, capsys):
        """argparse with required=True on subparsers SystemExits 2 on
        missing command -- main() never returns in that case."""
        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code == 2

    def test_unknown_subcommand_exits_via_argparse(self):
        """Unknown subcommand -> argparse SystemExit 2."""
        with pytest.raises(SystemExit) as exc:
            main(["bogus-command"])
        assert exc.value.code == 2

    def test_build_parser_returns_parser(self):
        """``build_parser`` is the public seam for embedding the CLI;
        verify it returns something argparse-shaped."""
        parser = build_parser()
        assert hasattr(parser, "parse_args")
        assert parser.prog == "crcglot"


class TestChecksumCommand:
    """``crcglot checksum`` identifies a non-CRC checksum; ``detect`` prints it
    as a hint when no CRC matches."""

    def _lrc_frame_hex(self) -> str:
        from crcglot._trailers import _lrc8

        d = b"123456789"
        return (d + bytes([_lrc8(d)])).hex()

    def test_identify_command_names_lrc(self, capsys):
        # Act
        rc = main(["identify", "--hex", self._lrc_frame_hex()])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 0, "identify command should match an LRC frame"
        assert "lrc8" in out, f"expected lrc8 in stdout, got {out!r}"

    def test_detect_prints_trailer_hint_on_no_match(self, capsys):
        # Act
        rc = main(["detect", "--hex", self._lrc_frame_hex()])
        _out, err = capsys.readouterr()
        # Assert
        assert rc == 1, "no catalogue CRC matches this LRC frame"
        assert "lrc8" in err, f"detect should print the checksum hint, got {err!r}"


class TestDetectForm:
    """``crcglot detect`` prints the input representation (``form=``) on every
    line: binary / hex / text / json, never the form protocol name."""

    def test_hex_input_reports_form_hex(self, capsys):
        # Arrange / Act -- "123456789" + crc32 0xCBF43926 as a hex packet.
        rc = main(["detect", "--hex", "313233343536373839cbf43926"])
        out, _err = capsys.readouterr()

        # Assert
        assert rc == 0, "the hex packet should detect"
        assert "crc32" in out, f"expected crc32, got {out!r}"
        assert "form=hex" in out, f"every detect line reports its form, got {out!r}"

    def test_crclink_frame_reports_form_json_not_name(self, capsys):
        # Act
        rc = main(["detect", "--text", '{"t":1234,"v":42,"crc":"1352"}'])
        out, _err = capsys.readouterr()

        # Assert -- the representation is json; the protocol name is not shown.
        assert rc == 0, "the crclink frame should detect"
        assert "form=json" in out, f"json form expected, got {out!r}"
        assert "crclink" not in out, f"the form name is not surfaced, got {out!r}"


class TestVerifyCommand:
    """``crcglot verify``: VALID/INVALID per frame, with expected vs actual."""

    _FRAME_HEX = "31323334353637383931c3"  # "123456789" + crc16-xmodem (0x31C3)

    def test_valid_frame_exits_zero(self, capsys):
        # Act
        rc = main(["verify", "crc16-xmodem", "--hex", self._FRAME_HEX])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 0, "a valid frame must exit 0"
        assert "VALID" in out and "0x31C3" in out, (
            f"expected a VALID line with the CRC value, got {out!r}"
        )

    def test_corrupted_frame_exits_one_with_diagnosis(self, capsys):
        # Arrange -- flip a payload byte so expected != actual.
        bad = "32" + self._FRAME_HEX[2:]
        # Act
        rc = main(["verify", "crc16-xmodem", "--hex", bad])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 1, "a corrupted frame must exit 1"
        assert "INVALID" in out, f"expected INVALID, got {out!r}"
        assert "expected=" in out and "actual=" in out, (
            f"diagnosis must show expected vs actual, got {out!r}"
        )

    def test_unknown_algorithm_exits_two(self, capsys):
        # Act
        rc = main(["verify", "not-a-crc", "--hex", self._FRAME_HEX])
        _out, err = capsys.readouterr()
        # Assert
        assert rc == 2, "an unknown algorithm is invalid input (exit 2)"
        assert err, "the error must be reported on stderr"


class TestReverseCommand:
    """``crcglot reverse``: catalogue identification, custom recovery with
    ready-to-paste --custom tokens, and the underdetermined path.

    The custom frames are built with ``custom_algorithm`` + ``compute`` (the
    same engine the recovery is independent of -- recovery is algebra over the
    frames, it never consults the constructing engine)."""

    @staticmethod
    def _vendor_frames() -> list[str]:
        from crcglot import compute, custom_algorithm

        spec = custom_algorithm(
            width=16, poly=0xA097, init=0x1D0F, refin=True, refout=True
        )
        payloads = [
            b"PWR:12.40V",
            b"TMP:48.1C",
            b"RPM:001450",
            b"STA:OK",
            b"PWR:12.38V",
            b"TMP:48.3C",
            b"RPM:001448",
            b"STA:RUN",
            b"PWR:12.41V",
            b"ERR:NONE",
        ]
        return [(m + compute(m, spec).to_bytes(2, "little")).hex() for m in payloads]

    def test_catalogue_frames_identified(self, capsys):
        # Arrange -- two crc16-xmodem frames of different payloads.
        frames = ["31323334353637383931c3"]
        from crcglot import compute

        frames.append(
            (b"hello" + compute(b"hello", "crc16-xmodem").to_bytes(2, "big")).hex()
        )
        # Act
        rc = main(["reverse", "--hex", frames[0], "--hex", frames[1]])
        out, _err = capsys.readouterr()
        # Assert
        assert rc == 0, "catalogue frames must exit 0"
        assert "status=catalogue" in out, f"expected catalogue status, got {out!r}"
        assert "crc16-xmodem" in out, f"expected the catalogue name, got {out!r}"

    def test_custom_frames_recovered_with_paste_ready_tokens(self, capsys):
        # Act -- ten vendor frames with a non-catalogue polynomial.
        argv = ["reverse"]
        for f in self._vendor_frames():
            argv += ["--hex", f]
        rc = main(argv)
        out, _err = capsys.readouterr()
        # Assert -- recovered, and the tokens round-trip into --custom.
        assert rc == 0, "recoverable custom frames must exit 0"
        assert "--custom width=16 poly=0xA097 init=0x1D0F" in out, (
            f"expected paste-ready --custom tokens, got {out!r}"
        )

    def test_underdetermined_exits_one_with_guidance(self, capsys):
        # Arrange -- two frames of different lengths: the polynomial step
        # cannot run.
        frames = self._vendor_frames()[:2]
        # Act
        rc = main(
            [
                "reverse",
                "--hex",
                frames[0],
                "--hex",
                frames[1],
                "--byte-order",
                "little",
            ]
        )
        _out, err = capsys.readouterr()
        # Assert
        assert rc == 1, "underdetermined input must exit 1"
        assert "No recovery" in err, f"guidance belongs on stderr, got {err!r}"

    def test_std_only_suppresses_escalation(self, capsys):
        # Act -- recoverable custom frames, but catalogue-only requested.
        argv = ["reverse", "--std-only"]
        for f in self._vendor_frames():
            argv += ["--hex", f]
        rc = main(argv)
        _out, err = capsys.readouterr()
        # Assert -- no catalogue match and no escalation: failure.
        assert rc == 1, "--std-only must not silently escalate to recovery"


class TestVariantFlagFallback:
    """An expert flag that cannot apply falls back, says why, and stamps the truth.

    ``crcglot verilog crc32 --slice8`` used to print "using --table instead"
    and then fail because Verilog has no table either; ``--small --fast``
    called bit-by-bit the default (Fable 2026-12-10, text Finding 9).
    """

    @pytest.mark.parametrize(
        ("argv", "note", "stamped"),
        [
            (["verilog", "crc32", "--slice8"], "Verilog has no --slice8", "bitwise"),
            (["vhdl", "crc32", "--table"], "VHDL has no --table", "bitwise"),
            (["python", "crc32", "--slice8"], "Python has no --slice8", "table"),
            (
                ["c", "crc5-usb", "--table"],
                "--table needs width 8 or more, and crc5-usb is 5-bit",
                "bitwise",
            ),
            (
                ["rust", "crc32", "crc16-xmodem", "--slice8"],
                "--slice8 needs width 32 or 64, and crc16-xmodem is 16-bit",
                "table",
            ),
        ],
        ids=[
            "verilog-slice8",
            "vhdl-table",
            "python-slice8",
            "sub-byte-table",
            "bundle-slice8",
        ],
    )
    def test_fallback_note_matches_the_stamped_variant(
        self, capsys, argv, note, stamped
    ):
        # Act
        rc = main(argv)
        out, err = capsys.readouterr()

        # Assert
        assert rc == 0, f"{argv} should fall back, not fail; stderr {err!r}"
        assert note in err, f"note must give the reason; got {err!r}"
        flag = re.search(r" (--small|--table|--slice8) --comment=", out)
        assert flag is not None, f"{argv}: no reproduce command in the output"
        actual = {"--small": "bitwise", "--table": "table", "--slice8": "slice8"}[
            flag.group(1)
        ]
        assert actual == stamped, f"{argv}: stamped {actual!r}, expected {stamped!r}"
        assert f"using {'--small' if stamped == 'bitwise' else '--table'}" in err, err

    def test_small_with_fast_names_fast_as_the_default(self, capsys):
        # Act
        rc = main(["c", "crc32", "--small", "--fast"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "two selectors must be refused"
        assert "default, --fast" in err, f"must name --fast as the default: {err!r}"
        assert "bit-by-bit" not in err, f"bit-by-bit is not the default: {err!r}"


class TestGeneratorTokenErrors:
    """Generator usage and ``key=value`` mistakes are named, with the fix.

    The usage line omitted --small, --fast and name=; a misspelled
    ``--custom`` key was called an algorithm name; a stray ``width=8``
    without ``--custom`` was ignored; ``verify`` gave the Python hint
    (Fable 2026-12-10, text Finding 9).
    """

    def test_usage_names_every_selector_and_naming_key(self, capsys):
        # Act
        rc = main(["c"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "no algorithm must be a usage error"
        for needle in ("--small", "--fast", "--table", "--slice8", "name=", "--custom"):
            assert needle in err, f"usage must mention {needle}: {err!r}"

    def test_misspelled_custom_key_is_named_with_a_suggestion(self, capsys):
        # Act
        rc = main(["c", "--custom", "width=8", "poly=7", "xor_out=1"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "an unknown key must be refused"
        assert "unknown parameter 'xor_out'" in err, err
        assert "did you mean xorout=" in err, err
        assert "algorithm names" not in err, f"a key is not a name: {err!r}"

    def test_custom_parameter_without_custom_is_refused(self, capsys):
        # Act
        rc = main(["c", "crc32", "width=8"])
        out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "a stray width= must not be ignored"
        assert out == "", "nothing must be generated"
        assert "width= is a --custom parameter" in err, err

    def test_verify_unknown_algorithm_gives_the_cli_hint(self, capsys):
        # Act
        rc = main(["verify", "crc99", "--hex", "31"])
        _out, err = capsys.readouterr()

        # Assert
        assert rc == 2, "unknown algorithm exits 2"
        assert "crcglot list" in err, f"must point at the CLI: {err!r}"
        assert "crcglot.ALGORITHMS" not in err, f"Python hint leaked: {err!r}"


_ROOT = Path(__file__).resolve().parents[1]
_EVERY_SUBCOMMAND = re.compile(r"every subcommand \(([^)]*)\)")


def _non_generator_subcommands() -> list[str]:
    sub = next(
        a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction)
    )
    return [name for name in sub.choices if name not in LANGUAGES]


class TestDocsListEverySubcommand:
    """The docs' "every subcommand (...)" lists name every subcommand there is.

    Regression for Finding 16 of the Fable 2026-12-10 text review
    (docs/verification/2026-12-10-fable-text.md): llms.txt left out
    ``vectors``, and docs/index.md left out ``vectors``, ``reverse``,
    ``verify``, ``version`` and ``credits``, while both said "every".  The
    generators are covered once, as "one generator per target language", so
    a new language needs no doc edit here.
    """

    @pytest.mark.parametrize("page", ["llms.txt", "docs/index.md"])
    def test_every_subcommand_list_matches_the_parser(self, page):
        # Arrange
        text = (_ROOT / page).read_text(encoding="utf-8")
        match = _EVERY_SUBCOMMAND.search(text)
        assert match is not None, f"{page} has no 'every subcommand (...)' list"
        listed = re.findall(r"`([a-z-]+)`", match.group(1))
        expected = _non_generator_subcommands()

        # Act
        missing = [name for name in expected if name not in listed]
        unknown = [name for name in listed if name not in expected]

        # Assert
        assert missing == [], f"{page} leaves out subcommands {missing}"
        assert unknown == [], f"{page} lists {unknown}, which are not subcommands"
        assert "one generator per target language" in match.group(1), (
            f"{page} must cover the generators: {match.group(1)!r}"
        )


class TestGeneratorTokensAfterFlags:
    """``key=value`` tokens and names may follow a generator's flags.

    argparse stopped collecting the positional tokens at the first flag, so
    ``crcglot c crc32 --slice8 file=mycrc``, the usage example at the top of
    cli.py, failed with "unrecognized arguments".  Found while replaying the
    generated files' reproduce commands (Fable 2026-12-10, generated Finding 2).
    """

    def test_name_after_a_flag_names_the_output(self, capsys):
        # Act
        rc = main(["c", "crc32", "--slice8", "name=mycrc"])
        out, err = capsys.readouterr()

        # Assert
        assert rc == 0, f"name= after --slice8 must be accepted: {err!r}"
        assert "uint32_t mycrc_update(" in out, "name= must rename the functions"

    def test_a_second_algorithm_after_a_flag_joins_the_bundle(self, capsys):
        # Act
        rc = main(["rust", "crc32", "--table", "crc8"])
        out, err = capsys.readouterr()

        # Assert
        assert rc == 0, f"a name after --table must be accepted: {err!r}"
        assert "pub fn crc32_update(" in out, "crc32 must be in the bundle"
        assert "pub fn crc8_update(" in out, "crc8 must be in the bundle"

    def test_an_unknown_flag_is_still_refused(self, capsys):
        # Act
        with pytest.raises(SystemExit) as exc:
            main(["c", "crc32", "--slice8", "--nope"])
        _out, err = capsys.readouterr()

        # Assert
        assert exc.value.code == 2, "an unknown flag exits 2"
        assert "unrecognized arguments: --nope" in err, f"must name the flag: {err!r}"
