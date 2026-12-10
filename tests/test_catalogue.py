"""Cross-cutting tests that span multiple target languages.

Tests in this file are organized by API surface rather than by target
language:

* ``TestLanguageMetadata`` -- the ``LANGUAGES`` registry (every target
  present, extensions correct, variants subset valid, generator
  callables wired).

* ``TestAlgorithmMetadata`` -- the ``ALGORITHMS`` typed view of the
  reveng catalogue (every entry has a well-formed AlgorithmInfo).

* ``TestGenerators`` -- every generator accepts both reflected
  (refin=True) and normal (refin=False) algorithms.

* ``TestCustomCrcChainAgainstRevengTruth`` -- the custom-params path
  (``generate_<lang>_from_entry(name, algo, ...)``) verified against
  HARDCODED reveng check values rather than engine-derived ones, so a
  regression in either the engine OR the generators surfaces.

* ``TestSymbolOverride`` -- the ``symbol=`` keyword renames the emitted
  function across header / declarations / definitions.

* ``TestGenerateFromEntryAcceptsSyntheticEntry`` -- the
  custom-params path accepts entries for algorithms not in any
  catalogue.

* ``TestSliceBy8GeneratorAPI`` -- structural surface of the slice8
  parameter (emits 8 tables, rejects narrow widths, not exposed in
  Python / VHDL).  Execution-correctness lives in test_c_gen.py and
  test_rust_gen.py.

Zero toolchain calls -- all assertions run in-process.
"""

from __future__ import annotations

import array
import re
from pathlib import Path

import pytest

from crcglot import (
    custom_algorithm,
    ALGORITHMS,
    LANGUAGES,
    AlgorithmInfo,
    Crc,
    CrcStream,
    LanguageInfo,
    encode_int,
    generate_c,
    generate_c_from_entry,
    generate_python,
    generate_python_from_entry,
    generate_rust,
    generate_vhdl,
)
from crcglot.catalogue import _generic_crc_python, generic_crc, generic_crc_many


# Reveng-derived canonical check values for the algorithms used in
# the round-trip tests below.  These are HARDCODED on purpose: they
# come from the reveng CRC catalogue
# (https://reveng.sourceforge.io/crc-catalogue/all.htm) and serve as
# external ground truth for the entire chain.  Deriving them from
# ``CRC_CATALOGUE`` or ``generic_crc`` instead would make the tests
# circular -- the catalogue's check field IS populated by the same
# engine, so the tests would assert ``engine(x) == engine(x)`` and
# pass even if the engine were silently wrong.  By hardcoding from
# the external source, a regression in either the engine OR the
# generators surfaces as a real failure.
_REVENG_CHECK_VALUES = {
    "crc16-modbus": (16, 0x8005, 0xFFFF, True, True, 0x0000, 0x4B37),
    "crc16-xmodem": (16, 0x1021, 0x0000, False, False, 0x0000, 0x31C3),
    "crc16-ibm-3740": (16, 0x1021, 0xFFFF, False, False, 0x0000, 0x29B1),
    "crc32": (32, 0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF, 0xCBF43926),
    "crc32-bzip2": (32, 0x04C11DB7, 0xFFFFFFFF, False, False, 0xFFFFFFFF, 0xFC891918),
    "crc8": (8, 0x07, 0x00, False, False, 0x00, 0xF4),
    "crc8-maxim": (8, 0x31, 0x00, True, True, 0x00, 0xA1),
    "crc64-xz": (
        64,
        0x42F0E1EBA9EA3693,
        0xFFFFFFFFFFFFFFFF,
        True,
        True,
        0xFFFFFFFFFFFFFFFF,
        0x995DC9BBDF1939FA,
    ),
}


class TestLanguageMetadata:
    """The ``LANGUAGES`` registry exposes one ``LanguageInfo`` per
    target with file extensions, variant support, and generator
    callables wired correctly.
    """

    def test_all_languages_present(self):
        # Assert
        assert set(LANGUAGES.keys()) == {
            "c",
            "csharp",
            "go",
            "java",
            "lua",
            "python",
            "rust",
            "typescript",
            "verilog",
            "vhdl",
            "zig",
        }, (
            "expected c / csharp / go / java / python / rust / typescript / "
            "verilog / vhdl / zig (and lua) in LANGUAGES"
        )

    @pytest.mark.parametrize(
        "code",
        [
            "c",
            "csharp",
            "go",
            "java",
            "lua",
            "python",
            "rust",
            "typescript",
            "verilog",
            "vhdl",
            "zig",
        ],
    )
    def test_entry_is_languageinfo_with_callables(self, code):
        # Act
        info = LANGUAGES[code]

        # Assert
        assert isinstance(info, LanguageInfo), f"{code}: expected LanguageInfo"
        assert info.code == code, f"{code}: info.code mismatch ({info.code!r})"
        assert callable(info.generator), f"{code}: generator not callable"
        assert callable(info.generator_from_entry), (
            f"{code}: generator_from_entry not callable"
        )
        assert callable(info.combiner), f"{code}: combiner not callable"

    def test_c_has_two_extensions_others_one(self):
        # Assert -- C is the only target that emits two files (.h + .c).
        assert LANGUAGES["c"].extensions == (".h", ".c"), (
            "C extension tuple is (.h, .c)"
        )
        for code, info in LANGUAGES.items():
            if code == "c":
                continue
            assert len(info.extensions) == 1, (
                f"{code}: expected single-element extension tuple, "
                f"got {info.extensions!r}"
            )

    @pytest.mark.parametrize(
        "code,expected_ext",
        [
            ("csharp", ".cs"),
            ("go", ".go"),
            ("java", ".java"),
            ("lua", ".lua"),
            ("python", ".py"),
            ("rust", ".rs"),
            ("typescript", ".ts"),
            ("verilog", ".sv"),
            ("vhdl", ".vhd"),
            ("zig", ".zig"),
        ],
    )
    def test_extension_per_language(self, code, expected_ext):
        # Assert
        assert LANGUAGES[code].extensions == (expected_ext,), (
            f"{code}: extension mismatch"
        )

    def test_variants_are_valid_subset(self):
        valid = {"bitwise", "table", "slice8"}
        for code, info in LANGUAGES.items():
            assert info.variants <= valid, (
                f"{code}: variants {info.variants} not in {valid}"
            )
            assert "bitwise" in info.variants, (
                f"{code}: every language must support bitwise"
            )

    def test_slice8_supported_on_compiled_languages(self):
        # Assert -- every compiled software target supports slice8.
        # Python is the holdout (CPython per-int overhead measurably
        # negates the speedup); VHDL and Verilog are simulator
        # references (bitwise only).
        slice8_langs = {
            code for code, info in LANGUAGES.items() if "slice8" in info.variants
        }
        assert slice8_langs == {
            "c",
            "csharp",
            "go",
            "java",
            "rust",
            "typescript",
            "zig",
        }, (
            "slice8 is supported on c / csharp / go / java / rust / typescript "
            f"/ zig; got {sorted(slice8_langs)}"
        )

    def test_emoji_comment_glyph_matches_value(self):
        """Guard the escape-vs-comment duplication on ``emoji=`` in targets.py.

        The declarations keep the value as an escape (mojibake in a comment
        is cosmetic; in the value it silently corrupts every listing) with
        the rendered glyph leading the comment for readability.  The comment
        can rot while behavior tests stay green -- same failure mode the
        cruft audit exists for -- so this pins comment glyph == decoded
        value, per language, straight from the source text.
        """
        # Arrange -- parse every emoji= declaration out of targets.py.
        import ast
        import re
        from pathlib import Path

        import crcglot.targets as targets_mod

        source = Path(targets_mod.__file__).read_text(encoding="utf-8")
        matches = re.findall(r'emoji=("(?:[^"\\]|\\.)*"),\s+#\s+(\S+)', source)

        # Assert -- one match per registered language (a reformatted line
        # must fail loudly, not silently escape the guard).
        actual_count = len(matches)
        expected_count = len(LANGUAGES)
        assert actual_count == expected_count, (
            f"parsed {actual_count} emoji= declarations from targets.py, "
            f"expected {expected_count}; the guard regex no longer matches "
            f"the declaration shape"
        )
        # The LANGUAGES dict literal appears in source order, so zip pairs
        # each declaration with its language code.
        for (value_src, comment_glyph), code in zip(matches, LANGUAGES):
            actual = ast.literal_eval(value_src)
            expected = LANGUAGES[code].emoji
            assert actual == expected, (
                f"{code}: source-parsed emoji {value_src} decodes to "
                f"{actual!r} but the registry holds {expected!r}; the guard "
                f"paired declarations with the wrong languages"
            )
            assert comment_glyph == actual, (
                f"{code}: comment glyph {comment_glyph!r} != emoji value "
                f"{actual!r}; update the comment next to emoji= in targets.py"
            )

    def test_hardware_targets_are_bitwise_only(self):
        # Assert -- both HDL generators emit bit-by-bit only (no table
        # / slice8); these are simulator-reference, not synthesizable
        # high-throughput RTL.
        for hdl in ("vhdl", "verilog"):
            assert LANGUAGES[hdl].variants == frozenset({"bitwise"}), (
                f"{hdl} generator must be bit-by-bit only"
            )

    def test_python_excludes_slice8(self):
        # Assert -- CPython's per-int overhead eats the slice8 speedup, so the
        # variant is intentionally absent.
        assert "slice8" not in LANGUAGES["python"].variants

    def test_every_entry_has_emoji_and_display_name(self):
        # Assert -- the v0.7.0 display-metadata fields are populated
        # for every target.  Emoji is at least one codepoint; display
        # name is a non-empty human-readable string.
        for code, info in LANGUAGES.items():
            assert isinstance(info.emoji, str) and info.emoji, (
                f"{code}: emoji must be a non-empty string"
            )
            assert isinstance(info.display_name, str) and info.display_name, (
                f"{code}: display_name must be a non-empty string"
            )

    @pytest.mark.parametrize(
        "code,expected_display",
        [
            ("c", "C / C++"),
            ("csharp", "C#"),
            ("go", "Go"),
            ("lua", "Lua"),
            ("python", "Python"),
            ("rust", "Rust"),
            ("typescript", "TypeScript"),
            ("verilog", "Verilog"),
            ("vhdl", "VHDL"),
            ("zig", "Zig"),
        ],
    )
    def test_display_name_per_language(self, code, expected_display):
        # Assert
        actual = LANGUAGES[code].display_name
        expected = expected_display
        assert actual == expected, (
            f"{code}: display_name mismatch (got {actual!r}, expected {expected!r})"
        )

    def test_emojis_are_distinct(self):
        # Assert -- no two targets share an emoji (catches copy-paste
        # bugs when adding a new language).
        emojis = [info.emoji for info in LANGUAGES.values()]
        assert len(set(emojis)) == len(emojis), (
            f"duplicate emoji in LANGUAGES: {emojis}"
        )


class TestVariantsForWidths:
    """``LanguageInfo.variants_for_widths(widths)`` intersects the
    per-width variant sets -- the valid set for a multi-algorithm bundle,
    whose combiner emits one implementation shared by every member.
    """

    def test_single_width_matches_variants_for_width(self):
        # Assert -- one width behaves like variants_for_width.
        actual = LANGUAGES["c"].variants_for_widths([32])
        expected = LANGUAGES["c"].variants_for_width(32)
        assert actual == expected, (
            f"single-width intersection should equal variants_for_width: "
            f"got {actual}, expected {expected}"
        )

    def test_mixed_widths_drop_slice8(self):
        # Assert -- 32-bit + 16-bit drops slice8 (valid at 32, not 16).
        actual = LANGUAGES["c"].variants_for_widths([32, 16])
        expected = ("bitwise", "table")
        assert actual == expected, f"32+16 bundle should be {expected}, got {actual}"

    def test_sub_byte_member_drops_table(self):
        # Assert -- a width-5 member removes table too, leaving bitwise.
        actual = LANGUAGES["c"].variants_for_widths([32, 5])
        expected = ("bitwise",)
        assert actual == expected, f"32+5 bundle should be {expected}, got {actual}"

    def test_empty_widths_is_unconstrained(self):
        # Assert -- no widths => the language's full variant set.
        actual = LANGUAGES["c"].variants_for_widths([])
        expected = LANGUAGES["c"].variants_for_width(32)
        assert actual == expected, (
            f"empty widths should be unconstrained: got {actual}, expected {expected}"
        )

    def test_canonical_ordering(self):
        # Assert -- the result follows VARIANT_ORDER.
        from crcglot import VARIANT_ORDER

        actual = LANGUAGES["c"].variants_for_widths([32, 64])
        assert actual == VARIANT_ORDER, (
            f"expected canonical order {VARIANT_ORDER}, got {actual}"
        )


class TestVariantsForWidth:
    """``LanguageInfo.variants_for_width(width)`` filters the variant
    set by the algorithm width.  The only width-dependent rule today
    is "slice8 only at width 32 or 64"; surfacing it on the registry
    keeps the magic numbers out of downstream consumer code.
    """

    @pytest.mark.parametrize(
        "code,expected",
        [
            ("c", ("bitwise", "table", "slice8")),
            ("csharp", ("bitwise", "table", "slice8")),
            ("go", ("bitwise", "table", "slice8")),
            ("rust", ("bitwise", "table", "slice8")),
            ("typescript", ("bitwise", "table", "slice8")),
            ("lua", ("bitwise", "table")),
            ("python", ("bitwise", "table")),
            ("verilog", ("bitwise",)),
            ("vhdl", ("bitwise",)),
            ("zig", ("bitwise", "table", "slice8")),
        ],
    )
    def test_full_set_at_width_32(self, code, expected):
        # Act
        actual = LANGUAGES[code].variants_for_width(32)
        # Assert
        assert actual == expected, (
            f"{code}@32: variants_for_width mismatch (got {actual}, "
            f"expected {expected})"
        )

    @pytest.mark.parametrize(
        "code,expected",
        [
            ("c", ("bitwise", "table", "slice8")),
            ("csharp", ("bitwise", "table", "slice8")),
            ("go", ("bitwise", "table", "slice8")),
            ("rust", ("bitwise", "table", "slice8")),
            ("typescript", ("bitwise", "table", "slice8")),
            ("python", ("bitwise", "table")),
        ],
    )
    def test_slice8_present_at_width_64(self, code, expected):
        # Assert -- width 64 still admits slice8 on languages that ship it.
        actual = LANGUAGES[code].variants_for_width(64)
        assert actual == expected, (
            f"{code}@64: variants_for_width mismatch (got {actual}, "
            f"expected {expected})"
        )

    @pytest.mark.parametrize("width", [8, 16, 12, 24])
    def test_slice8_filtered_at_narrow_widths(self, width):
        # Assert -- slice-by-8 is meaningless below width 32; the
        # generator would raise.  variants_for_width drops it so
        # callers don't even offer the option.
        for code in ("c", "csharp", "go", "java", "rust", "typescript"):
            actual = LANGUAGES[code].variants_for_width(width)
            assert "slice8" not in actual, (
                f"{code}@{width}: slice8 should be filtered out, got {actual}"
            )

    def test_canonical_ordering(self):
        # Assert -- the returned tuple follows VARIANT_ORDER so UIs see
        # bitwise first, then table, then slice8.
        from crcglot import VARIANT_ORDER

        c32 = LANGUAGES["c"].variants_for_width(32)
        assert c32 == VARIANT_ORDER, (
            f"c@32: expected canonical order {VARIANT_ORDER}, got {c32}"
        )

    def test_bitwise_only_languages_ignore_width(self):
        # Assert -- VHDL / Verilog return ("bitwise",) at any width.
        for width in (8, 16, 32, 64):
            for code in ("vhdl", "verilog"):
                actual = LANGUAGES[code].variants_for_width(width)
                assert actual == ("bitwise",), (
                    f"{code}@{width}: expected ('bitwise',), got {actual}"
                )

    def test_consumer_integration_shape(self):
        # Arrange -- the consumer's wrapper code becomes a one-liner:
        # ``list(LANGUAGES[code].variants_for_width(width))``.
        # Exercise that end-to-end.
        for code in LANGUAGES:
            for width in (8, 16, 32, 64):
                variants_list = list(LANGUAGES[code].variants_for_width(width))
                # Assert each is a valid variant name
                for v in variants_list:
                    assert v in {"bitwise", "table", "slice8"}, (
                        f"{code}@{width}: unexpected variant {v!r}"
                    )


class TestFastestVariant:
    """``fastest_variant_for_width`` / ``resolve_variant`` -- the spine of the
    fast-by-default behaviour: an unspecified variant resolves to the fastest
    the (language, width) actually supports."""

    def test_fastest_is_last_of_variants_for_width(self):
        # Assert -- the fastest is the highest-speed entry variants_for_width
        # offers (it's ordered slowest-to-fastest).
        for code in LANGUAGES:
            for width in (5, 8, 16, 32, 64):
                actual = LANGUAGES[code].fastest_variant_for_width(width)
                expected = LANGUAGES[code].variants_for_width(width)[-1]
                assert actual == expected, f"{code}@{width}: {actual} != {expected}"

    def test_fastest_per_language_and_width(self):
        # The headline cases: 32-bit -> slice8 (compiled), table (python),
        # bitwise (HDL); sub-byte -> always bitwise.
        cases = {
            ("rust", 32): "slice8",
            ("c", 32): "slice8",
            ("python", 32): "table",
            ("c", 16): "table",
            ("c", 8): "table",
            ("c", 5): "bitwise",
            ("verilog", 32): "bitwise",
            ("vhdl", 64): "bitwise",
            ("zig", 32): "slice8",
            ("zig", 5): "bitwise",
            ("lua", 32): "table",
            ("lua", 3): "bitwise",
        }
        for (code, width), expected in cases.items():
            actual = LANGUAGES[code].fastest_variant_for_width(width)
            assert actual == expected, f"{code}@{width}: got {actual}, want {expected}"

    def test_resolve_variant_auto_and_passthrough(self):
        from crcglot._helpers import resolve_variant

        assert resolve_variant("rust", 32, "auto") == "slice8", "auto -> fastest"
        assert resolve_variant("python", 32, "auto") == "table", "auto -> fastest (py)"
        assert resolve_variant("rust", 32, "bitwise") == "bitwise", (
            "explicit passes through"
        )


class TestAdvisories:
    """`has_faster_alternative` + `LanguageInfo.advisories_for`: the per-target
    'a faster path exists' notes the CLI / MCP / a UI all read from one place."""

    def test_has_faster_alternative_covers_crc32_family(self):
        from crcglot import has_faster_alternative

        assert has_faster_alternative(ALGORITHMS["crc32"]) is True, "crc32 has one"
        assert has_faster_alternative(ALGORITHMS["crc32-jamcrc"]) is True, "jamcrc too"
        assert has_faster_alternative(ALGORITHMS["crc16-modbus"]) is False, (
            "16-bit none"
        )

    def test_stdlib_crc32_set_for_software_none_for_hdl(self):
        for code in ("c", "csharp", "go", "java", "python", "rust", "typescript"):
            assert LANGUAGES[code].stdlib_crc32, f"{code} should name a stdlib CRC-32"
        for code in ("verilog", "vhdl"):
            assert LANGUAGES[code].stdlib_crc32 is None, f"{code} has no stdlib"

    def test_compiled_crc32_gets_info_naming_the_stdlib(self):
        adv = LANGUAGES["c"].advisories_for(["crc32"])
        assert len(adv) == 1, f"one advisory, got {adv}"
        assert adv[0].kind == "stdlib-crc32" and adv[0].severity == "info", adv[0]
        stdlib = LANGUAGES["c"].stdlib_crc32
        assert stdlib is not None and stdlib in adv[0].message, (
            "message names the stdlib"
        )

    def test_python_target_warns_not_stdlib(self):
        # Python crc32 -> the 'use the package' warning (it already uses zlib),
        # NOT the stdlib-crc32 info: the two triggers are mutually exclusive.
        adv = LANGUAGES["python"].advisories_for(["crc32"])
        assert len(adv) == 1, adv
        assert adv[0].kind == "python-runtime" and adv[0].severity == "warning", adv[0]

    def test_python_advisory_recommends_compute(self):
        """Regression for Finding 16 of the Fable 2026-12-10 text review.

        The advisory recommended ``crcglot.encode_int(data, name)``, which the
        README and docs/api.md never present; the everyday form there is
        ``compute(data, name)``.
        """
        # Arrange
        adv = LANGUAGES["python"].advisories_for(["crc16-modbus"])

        # Act
        message = adv[0].message

        # Assert
        assert "`crcglot.compute(data, name)`" in message, (
            f"advisory must recommend compute: {message!r}"
        )
        assert "encode_int" not in message, f"encode_int leaked: {message!r}"

    def test_non_crc32_compiled_target_is_silent(self):
        assert LANGUAGES["c"].advisories_for(["crc16-modbus"]) == (), "no fast path"

    def test_hdl_never_advised(self):
        for code in ("verilog", "vhdl"):
            assert LANGUAGES[code].advisories_for(["crc32"]) == (), code

    def test_bundle_advised_if_any_member_eligible(self):
        adv = LANGUAGES["c"].advisories_for(["crc16-modbus", "crc32", "crc8"])
        assert len(adv) == 1 and adv[0].kind == "stdlib-crc32", adv

    def test_custom_crc32_equivalent_detected(self):
        # The param-tuple check catches a custom CRC that IS crc32 -- a name
        # check (the old downstream approach) could not.
        from crcglot import AlgorithmInfo, Crc, generic_crc

        p = (32, 0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF)
        custom = AlgorithmInfo(*p, generic_crc(b"123456789", Crc(*p)), "mine", "custom")
        adv = LANGUAGES["c"].advisories_for([custom])
        assert len(adv) == 1 and adv[0].kind == "stdlib-crc32", "custom crc32 detected"


class TestVariantInfo:
    """``variant_info`` / ``VariantInfo`` mirror the comment-style metadata."""

    def test_variant_info_carries_label_description_widths(self):
        # Arrange
        from crcglot import variant_info

        # Act
        bw = variant_info("bitwise")
        s8 = variant_info("slice8")

        # Assert -- machine name + human label/description + width applicability.
        assert bw.name == "bitwise", "machine name"
        assert bw.label == "Bit-by-bit", "human label"
        assert bw.description, "must carry a description"
        assert bw.widths is None, "bitwise applies to any width"
        assert s8.widths == frozenset({32, 64}), "slice8 is width 32/64 only"

    def test_every_canonical_variant_resolves(self):
        # Arrange
        from crcglot import VARIANT_ORDER, variant_info

        # Act / Assert -- every canonical variant has complete metadata.
        for v in VARIANT_ORDER:
            info = variant_info(v)
            assert info.name == v, f"{v}: name mismatch"
            assert info.label and info.description, f"{v}: incomplete record"

    def test_unknown_variant_raises(self):
        # Act / Assert
        from crcglot import variant_info

        with pytest.raises(KeyError, match="valid: "):
            variant_info("nope")


class TestLanguageInfoRichAccessors:
    """Everything-on-LanguageInfo: ``.styles`` and ``.variant_infos_for_width``."""

    def test_styles_property_returns_style_records(self):
        # Act -- mirrors crcglot.comments.comment_styles_for_language.
        py = LANGUAGES["python"].styles
        c = LANGUAGES["c"].styles

        # Assert
        actual = [s.name for s in py]
        expected = ["plain", "google", "numpy", "rest"]
        assert actual == expected, f"python styles: {actual}"
        assert all(s.label and s.description for s in c), "records complete"

    def test_variant_infos_for_width_mirror_variants_for_width(self):
        # Act / Assert -- same names + order, but as rich records, per width.
        for code in LANGUAGES:
            for width in (8, 16, 32, 64):
                names = list(LANGUAGES[code].variants_for_width(width))
                infos = LANGUAGES[code].variant_infos_for_width(width)
                actual = [i.name for i in infos]
                assert actual == names, (
                    f"{code}@{width}: variant_infos out of sync ({actual} vs {names})"
                )
                for i in infos:
                    assert i.label and i.description, f"{code}: incomplete {i.name}"

    def test_variant_infos_for_width_filters_slice8(self):
        # Act -- the canonical consumer check: slice8 only at width 32/64.
        names16 = [v.name for v in LANGUAGES["c"].variant_infos_for_width(16)]
        names32 = [v.name for v in LANGUAGES["c"].variant_infos_for_width(32)]

        # Assert
        assert names16 == ["bitwise", "table"], f"c@16 should drop slice8: {names16}"
        assert names32 == ["bitwise", "table", "slice8"], f"c@32: {names32}"


class TestVersion:
    """``crcglot.__version__`` is exported for boot-time version assertions."""

    def test_version_matches_package_metadata(self):
        # Act
        from importlib.metadata import version

        import crcglot

        # Assert -- the exported string is exactly the installed distribution
        # version, so an app can assert a minimum against it at import time.
        actual = crcglot.__version__
        expected = version("crcglot")
        assert actual == expected, (
            f"__version__ {actual!r} != metadata version {expected!r}"
        )


class TestVariantKwargValidation:
    """The ``variant=`` kwarg replaced the old ``table=`` / ``slice8=``
    boolean pair across all generators.  Cross-cutting validation:
    every supported variant generates; every unsupported variant
    raises ValueError; and the consumer's one-liner pattern works.
    """

    @pytest.mark.parametrize(
        "code", ["c", "csharp", "go", "java", "rust", "typescript"]
    )
    @pytest.mark.parametrize("variant", ["bitwise", "table", "slice8"])
    def test_all_supported_variants_generate_at_width_32(self, code, variant):
        # Act
        result = LANGUAGES[code].generator("crc32", variant=variant)
        # Assert
        assert result is not None, (
            f"{code} variant={variant!r}: generator returned None"
        )

    def test_python_table_variant_generates(self):
        # Arrange / Act
        result = LANGUAGES["python"].generator("crc32", variant="table")
        # Assert
        assert result is not None, "python variant='table': generator returned None"

    def test_unknown_variant_raises_valueerror(self):
        # Act / Assert -- typo / never-shipped variant name.  Routed
        # through the registry's ``Callable`` (no Literal narrowing) so
        # the runtime check fires.
        with pytest.raises(
            ValueError, match="must be one of 'auto', 'bitwise', 'table', 'slice8'"
        ):
            LANGUAGES["c"].generator("crc32", variant="quadword")

    def test_consumer_integration_one_liner(self):
        # Arrange / Act -- exercise the exact pattern from the
        # consumer's wrapper:
        #   LANGUAGES[lang].generator(name, symbol=symbol, variant=variant)
        for code, info in LANGUAGES.items():
            for variant in info.variants_for_width(32):
                result = info.generator("crc32", symbol=None, variant=variant)
                # Assert
                assert result is not None, (
                    f"{code}/{variant}: consumer-pattern call returned None"
                )


class TestAlgorithmMetadata:
    """The ``ALGORITHMS`` typed view of the catalogue: every entry is
    a well-formed AlgorithmInfo with the canonical reveng check value.
    """

    def test_size_matches_catalogue(self):
        # Assert -- 113 algorithms: 111 reveng models plus the two BACnet
        # CRCs, which reveng does not list.
        assert len(ALGORITHMS) == 113, f"expected 113 entries, got {len(ALGORITHMS)}"

    def test_count_within_prose_claim(self):
        """Guard the docs' "more than 100" wording against catalogue growth.

        README and the MCP server description say "more than 100" instead of
        a brittle exact count.  That phrasing reads wrong once the catalogue
        crosses 120 -- this test trips first so the prose gets bumped
        deliberately rather than silently going stale.
        """
        # Assert -- catalogue still fits the "more than 100" claim.
        assert len(ALGORITHMS) < 120, (
            f"catalogue grew to {len(ALGORITHMS)} entries: bump the "
            f'"More than 100" prose to "More than 120" in README.md and '
            "src/crcglot/mcp/server.py, then raise this bound."
        )

    @pytest.mark.parametrize("name", sorted(ALGORITHMS.keys()))
    def test_entry_is_algorithminfo(self, name):
        # Assert -- name lives on the dict key only; no separate
        # ``algo.name`` field to drift out of sync.
        algo = ALGORITHMS[name]
        assert isinstance(algo, AlgorithmInfo), f"{name}: expected AlgorithmInfo"
        # Widths span the reveng catalogue: byte-aligned (8/16/32/64) plus
        # the sub-byte and non-byte-aligned models (3-7, 10-31).  Guard the
        # plausible range rather than an exact set so a garbage width (0,
        # negative, > 64) still trips.
        assert 3 <= algo.width <= 64, (
            f"{name}: width {algo.width} outside the catalogue range [3, 64]"
        )
        assert isinstance(algo.desc, str), (
            f"{name}: desc must be str (possibly empty), got {type(algo.desc)}"
        )

    def test_crc32_matches_reveng(self):
        # Assert
        algo = ALGORITHMS["crc32"]
        assert algo.width == 32, "crc32 width"
        assert algo.check == 0xCBF43926, "crc32 reveng check value"
        assert algo.poly == 0x04C11DB7, "crc32 polynomial"

    def test_crc16_modbus_matches_reveng(self):
        # Assert
        algo = ALGORITHMS["crc16-modbus"]
        assert algo.width == 16, "crc16-modbus width"
        assert algo.check == 0x4B37, "crc16-modbus reveng check value"
        assert algo.refin is True, "crc16-modbus refin"
        assert algo.refout is True, "crc16-modbus refout"

    def test_field_values_fit_width(self):
        # Assert -- every numeric field fits the declared width.
        for name, algo in ALGORITHMS.items():
            mask = (1 << algo.width) - 1
            assert 0 <= algo.poly <= mask, f"{name}: poly overflows width"
            assert 0 <= algo.init <= mask, f"{name}: init overflows width"
            assert 0 <= algo.xorout <= mask, f"{name}: xorout overflows width"
            assert 0 <= algo.check <= mask, f"{name}: check overflows width"


_ROOT = Path(__file__).resolve().parent.parent

#: End-user prose that states how many languages crcglot targets.  The dated
#: verification reports are excluded: they are kept as reviewed, never edited.
_PROSE = sorted(
    [_ROOT / "README.md", _ROOT / "llms.txt", _ROOT / "BENCHMARKS.md"]
    + list((_ROOT / "docs").glob("*.md"))
    + [_ROOT / "docs" / "verification" / "index.md"]
)
_NUMBER_WORDS = {
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
}
_LANGUAGE_COUNT = re.compile(
    r"\b(eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|\d+)\s+"
    r"(?:target\s+)?(?:languages|generators)\b"
    r"|\*\*Languages\*\*\s*\((\w+)\)",
    re.IGNORECASE,
)


class TestLanguageCountInProse:
    """Every stated language count in the docs equals ``len(LANGUAGES)``.

    Regression for Finding 7 of the 2026-12-10 Fable review of crcglot's own
    text (docs/verification/2026-12-10-fable-text.md): "nine languages" and
    "the nine generators" survived in the CLI help, llms.txt, docs/index.md,
    docs/ARCHITECTURE.md and the verification page after Lua and Zig made it
    eleven.  Generated text now derives its lists from ``LANGUAGES``; this
    guards the hand-written prose.
    """

    @pytest.mark.parametrize("path", _PROSE, ids=lambda p: p.name)
    def test_stated_counts_match_the_registry(self, path):
        # Arrange
        text = path.read_text(encoding="utf-8")
        expected = len(LANGUAGES)

        # Act -- every "<n> languages" / "<n> generators" / "**Languages** (n)".
        actual = [
            (m.group(0), _NUMBER_WORDS.get(word.lower(), word))
            for m in _LANGUAGE_COUNT.finditer(text)
            for word in [m.group(1) or m.group(2)]
        ]
        wrong = [phrase for phrase, n in actual if str(n) != str(expected)]

        # Assert
        assert wrong == [], (
            f"{path.name} states a language count other than {expected}: {wrong}"
        )


class TestDescriptionsAgreeWithReveng:
    """Catalogue descriptions say what reveng (or the cited spec) says.

    Regression for Finding 8 of the 2026-12-10 Fable review of crcglot's own
    text and Finding 4 of its review of generated comments
    (docs/verification/2026-12-10-fable-*.md).  ``desc`` is line 1 of every
    generated file and the label in ``crcglot list`` / ``crc_list``, so a
    wrong one steers a user to the wrong CRC: ``crc8`` claimed the ATM HEC,
    whose reveng entry (CRC-8/I-432-1) has xorout 0x55 that ``crc8`` lacks.
    Phrases come from reveng's notes (all.htm, last updated 11 December
    2024), except FlexRay (reveng cites the spec without naming header vs
    frame; the 24-bit CRC is the frame CRC, the 11-bit the header CRC), USB
    (CRC-5 protects tokens, CRC-16 data packets) and G.704 (reveng cites
    section 2.3.3.5, in the 2048 kbit/s part).
    """

    @pytest.mark.parametrize(
        ("name", "phrase"),
        [
            ("crc8", "SMBus"),
            ("crc8-i-432-1", "ATM"),
            ("crc16-dds-110", "function generator"),
            ("crc16-cms", "XDAQ"),
            ("crc16-lj1200", "LoJack"),
            ("crc64-ms", "MS-FCIADS"),
            ("crc24-flexray-a", "frame CRC"),
            ("crc24-flexray-b", "frame CRC"),
            ("crc11-flexray", "header CRC"),
            ("crc16-usb", "data packet"),
            ("crc4-g-704", "E1"),
            ("crc6-g-704", "T1"),
        ],
    )
    def test_description_names_the_cited_use(self, name, phrase):
        # Act
        actual = ALGORITHMS[name].desc

        # Assert
        assert phrase in actual, f"{name}: desc {actual!r} should mention {phrase!r}"

    @pytest.mark.parametrize(
        ("name", "wrong"),
        [
            ("crc8", "ATM"),
            ("crc8", "HEC"),
            ("crc8-i-432-1", "init"),
            ("crc16-usb", "token"),
            ("crc4-g-704", "T1"),
        ],
        ids=["crc8-atm", "crc8-hec", "i-432-1-init", "usb16-token", "g704-4-t1"],
    )
    def test_description_drops_the_wrong_use(self, name, wrong):
        """crc8 lacks the HEC's xorout 0x55; crc8-i-432-1 differs from crc8
        in xorout, not init; USB tokens carry CRC-5; T1 uses CRC-6."""
        # Act
        actual = ALGORITHMS[name].desc

        # Assert
        assert wrong not in actual, f"{name}: desc {actual!r} still says {wrong!r}"


class TestZlibFastPaths:
    """``generic_crc`` delegates the zlib-computable algorithms (IEEE
    crc32 and crc32-jamcrc) to the hardware-accelerated stdlib
    ``zlib.crc32`` -- they must still return the correct value and
    agree with the reference engine, across input shapes."""

    @pytest.mark.parametrize("name", ["crc32", "crc32-jamcrc"])
    def test_fast_path_matches_reveng_check(self, name):
        # Arrange -- the catalogue params for a zlib-delegated algorithm.
        algo = ALGORITHMS[name]
        args = (
            algo.width,
            algo.poly,
            algo.init,
            algo.refin,
            algo.refout,
            algo.xorout,
        )
        # Act
        actual = generic_crc(b"123456789", Crc(*args))
        # Assert
        assert actual == algo.check, (
            f"{name} fast path gave {actual:#x}, expected {algo.check:#x}"
        )

    @pytest.mark.parametrize("name", ["crc32", "crc32-jamcrc"])
    def test_fast_path_agrees_with_reference_engine(self, name):
        # The zlib-delegated result must equal the pure-Python engine
        # bit-for-bit across input shapes -- proves the delegation
        # (and jamcrc's xorout fix-up) is correct.
        algo = ALGORITHMS[name]
        args = (
            algo.width,
            algo.poly,
            algo.init,
            algo.refin,
            algo.refout,
            algo.xorout,
        )
        for data in [
            b"",
            b"\x00",
            b"123456789",
            b"The quick brown fox",
            bytes(range(256)),
        ]:
            assert generic_crc(data, Crc(*args)) == _generic_crc_python(data, *args), (
                f"{name}: zlib fast path disagrees with reference on "
                f"{len(data)}-byte input"
            )

    def test_jamcrc_is_ieee_with_xorout_flipped(self):
        # JAMCRC == IEEE-32 with xorout=0; since zlib bakes in
        # xorout=0xFFFFFFFF, jamcrc = zlib.crc32(data) ^ 0xFFFFFFFF.
        import zlib

        data = b"123456789"
        algo = ALGORITHMS["crc32-jamcrc"]
        args = (
            algo.width,
            algo.poly,
            algo.init,
            algo.refin,
            algo.refout,
            algo.xorout,
        )
        assert generic_crc(data, Crc(*args)) == (zlib.crc32(data) ^ 0xFFFFFFFF)

    def test_matches_stdlib_zlib(self):
        # The delegated path must equal calling zlib directly.
        import zlib

        algo = ALGORITHMS["crc32"]
        args = (
            algo.width,
            algo.poly,
            algo.init,
            algo.refin,
            algo.refout,
            algo.xorout,
        )
        for data in [b"", b"a", b"123456789", bytes(range(256)) * 10]:
            actual = generic_crc(data, Crc(*args))
            assert actual == zlib.crc32(data), (
                f"delegated != zlib.crc32 for {len(data)}-byte input"
            )

    def test_accepts_bytes_like(self):
        # zlib.crc32 takes any buffer; the fast path must too.
        algo = ALGORITHMS["crc32"]
        args = (
            algo.width,
            algo.poly,
            algo.init,
            algo.refin,
            algo.refout,
            algo.xorout,
        )
        data = b"123456789"
        assert generic_crc(bytearray(data), Crc(*args)) == 0xCBF43926
        assert generic_crc(memoryview(data), Crc(*args)) == 0xCBF43926


class TestGenericCrcMany:
    """``generic_crc_many`` is the batch form of ``generic_crc`` -- one
    table build for the whole batch -- and must be bit-identical to a loop
    of ``generic_crc`` for every algorithm and any chunking."""

    _BUFFERS = [b"", b"\x00", b"123456789", b"The quick brown fox", bytes(range(256))]

    @pytest.mark.parametrize("name", sorted(ALGORITHMS.keys()))
    def test_matches_generic_crc_loop(self, name):
        # Arrange
        a = ALGORITHMS[name]
        args = (a.width, a.poly, a.init, a.refin, a.refout, a.xorout)

        # Act
        actual = generic_crc_many(self._BUFFERS, Crc(*args))
        expected = [generic_crc(b, Crc(*args)) for b in self._BUFFERS]

        # Assert
        assert actual == expected, f"{name}: batch != per-buffer generic_crc"

    def test_empty_batch_returns_empty_list(self):
        # Act
        a = ALGORITHMS["crc16-modbus"]
        actual = generic_crc_many([], a)

        # Assert
        assert actual == [], "empty batch must return an empty list"

    def test_order_preserved(self):
        # Act -- distinct inputs in a known order.
        a = ALGORITHMS["crc32"]
        bufs = [b"123456789", b"", b"a"]
        actual = generic_crc_many(bufs, a)

        # Assert -- first is the canonical check value; order matches input.
        assert actual[0] == 0xCBF43926, "first result is crc32 of '123456789'"
        assert len(actual) == 3, "one result per input"


class TestGenerators:
    """Every generator accepts both reflected (refin=True) and normal
    (refin=False) algorithms via the typed dispatch in LANGUAGES."""

    @pytest.mark.parametrize(
        "lang",
        [
            "c",
            "csharp",
            "go",
            "lua",
            "python",
            "rust",
            "typescript",
            "verilog",
            "vhdl",
            "zig",
        ],
    )
    def test_reflected_algorithm(self, lang):
        """Verify reflected algorithms (refin=True) generate code."""
        # Act - crc16-modbus is reflected
        result = LANGUAGES[lang].generator("crc16-modbus")

        # Assert -- C returns a (header, source) pair; others return a string.
        assert result is not None, (
            f"{lang} generator returned None for reflected algorithm"
        )
        body = "".join(result) if isinstance(result, tuple) else result
        assert len(body) > 100, "non-trivial output"

    @pytest.mark.parametrize(
        "lang",
        [
            "c",
            "csharp",
            "go",
            "lua",
            "python",
            "rust",
            "typescript",
            "verilog",
            "vhdl",
            "zig",
        ],
    )
    def test_normal_algorithm(self, lang):
        """Verify normal algorithms (refin=False) generate code."""
        # Act - crc16-xmodem is normal
        result = LANGUAGES[lang].generator("crc16-xmodem")

        # Assert -- C returns a (header, source) pair; others return a string.
        assert result is not None, (
            f"{lang} generator returned None for normal algorithm"
        )
        body = "".join(result) if isinstance(result, tuple) else result
        assert len(body) > 100, "non-trivial output"


class TestCustomCrcChainAgainstRevengTruth:
    """End-to-end verification of the custom-params path against
    HARDCODED reveng check values (not engine-derived) so a bug in
    either the engine OR the generators is caught for real."""

    @pytest.mark.parametrize("algo_name", sorted(_REVENG_CHECK_VALUES.keys()))
    def test_engine_matches_reveng(self, algo_name):
        """``generic_crc`` with hardcoded params produces the
        reveng-published check value -- proves the engine itself is
        correct independent of catalogue / generator paths."""
        # Arrange
        w, poly, init, refin, refout, xorout, expected = _REVENG_CHECK_VALUES[algo_name]

        # Act
        actual = generic_crc(b"123456789", Crc(w, poly, init, refin, refout, xorout))

        # Assert
        assert actual == expected, (
            f"{algo_name}: generic_crc gave {actual:#x}, "
            f"reveng-canonical is {expected:#x}"
        )

    @pytest.mark.parametrize("algo_name", sorted(_REVENG_CHECK_VALUES.keys()))
    def test_generated_python_matches_reveng_via_custom_params(self, algo_name):
        """The Python generator, fed a synthetic entry built from
        HARDCODED params, produces code whose function returns the
        HARDCODED reveng check.  This is the real test of the
        custom-params path -- if either the entry-dict generator or
        the engine that computed ``check`` is wrong, the test fails."""
        # Arrange -- hardcoded params + hardcoded expected check.
        w, poly, init, refin, refout, xorout, expected = _REVENG_CHECK_VALUES[algo_name]
        algo = AlgorithmInfo(
            width=w,
            poly=poly,
            init=init,
            refin=refin,
            refout=refout,
            xorout=xorout,
            check=expected,
            desc=f"hardcoded-canonical for {algo_name}",
            source="custom",
        )
        symbol = algo_name.replace("-", "_")

        # Act -- generate code and execute it.
        code = generate_python_from_entry(algo_name, algo, symbol=symbol)
        ns: dict = {}
        exec(code, ns)
        actual = ns[symbol](b"123456789")

        # Assert -- generated function matches the EXTERNAL reveng
        # truth, not the engine's own computation.
        assert actual == expected, (
            f"{algo_name}: generated Python (via from_entry, "
            f"hardcoded reveng params) returned {actual:#x}, "
            f"reveng-canonical is {expected:#x}"
        )

    def test_generate_c_from_entry_header_uses_symbol(self):
        """Structural -- ``symbol=`` renames everything consistently
        across the .h header (declarations, include guard) and the
        .c source.  Value correctness is covered by the parameterized
        round-trip tests above."""
        # Arrange -- crc16-modbus params (any valid CRC works for
        # this structural test).
        w, poly, init, refin, refout, xorout, check = _REVENG_CHECK_VALUES[
            "crc16-modbus"
        ]
        algo = AlgorithmInfo(
            width=w,
            poly=poly,
            init=init,
            refin=refin,
            refout=refout,
            xorout=xorout,
            check=check,
            desc="structural test",
            source="custom",
        )

        # Act
        result = generate_c_from_entry(
            "my_modbus",
            algo,
            symbol="my_modbus",
        )

        # Assert
        assert result is not None, "generator returned a pair"
        header, source = result
        assert "#ifndef MY_MODBUS_H" in header, "include guard derives from symbol"
        assert "uint16_t my_modbus_init(void)" in header, (
            "header declaration uses symbol"
        )
        assert "uint16_t my_modbus_init(void)" in source, (
            "source definition uses symbol"
        )
        assert '#include "my_modbus.h"' in source, (
            "source #include matches symbol-named header"
        )


class TestSymbolOverride:
    """The symbol= keyword on the generator entry points renames the
    emitted function name across header, declarations, and definitions."""

    def test_explicit_symbol_overrides_algorithm_name(self):
        # Arrange / Act
        code = generate_python("crc16-modbus", symbol="renamed_func")

        # Assert
        assert code is not None
        assert "def renamed_func(" in code, "symbol override renames"
        assert "def crc16_modbus(" not in code, (
            "original algorithm-based name is replaced"
        )

    def test_no_symbol_uses_algorithm_name(self):
        # Arrange / Act -- no symbol override; default = _func_name(name)
        code = generate_python("crc16-modbus")

        # Assert
        assert code is not None
        assert "def crc16_modbus(" in code, "default symbol comes from algorithm name"


class TestGenerateFromEntryAcceptsSyntheticEntry:
    """The generators accept entry dicts for algorithms not in any
    catalogue -- the whole point of the custom-params path."""

    def test_generator_and_engine_agree_on_synthetic_crc(self):
        """For a made-up CRC (no external truth available), assert
        that the GENERATED code computes the SAME value as the
        ENGINE on the same input.  This is a self-consistency check
        between the two implementations of the algorithm, NOT a
        check against an external canonical value -- because for a
        made-up CRC there is no external canonical value to check
        against.

        The reveng-canonical tests above (TestCustomCrcChainAgainstRevengTruth)
        cover external-truth verification.  This test covers the
        complementary property: whatever the engine computes, the
        generated code computes the same thing.  Together they pin
        both halves of the custom-params path.
        """
        # Arrange -- a deliberately weird (but valid) CRC-16 spec
        # that's not in any catalogue.
        width, poly, init = 16, 0x1234, 0xABCD
        refin, refout, xorout = False, False, 0x5678
        engine_result = generic_crc(
            b"123456789", Crc(width, poly, init, refin, refout, xorout)
        )
        algo = AlgorithmInfo(
            width=width,
            poly=poly,
            init=init,
            refin=refin,
            refout=refout,
            xorout=xorout,
            check=engine_result,
            desc="Made-up CRC, no reveng truth",
            source="custom",
        )

        # Act -- generate Python, exec, run on the check input.
        code = generate_python_from_entry("madeup", algo, symbol="madeup")
        ns: dict = {}
        exec(code, ns)
        generated_result = ns["madeup"](b"123456789")

        # Assert -- generator output matches engine output for the
        # same params and input.  (Both could be wrong in the same
        # way for THIS made-up CRC -- the reveng-canonical tests
        # rule that out for known algorithms.)
        assert generated_result == engine_result, (
            f"generator and engine disagree on synthetic CRC: "
            f"generator={generated_result:#x}, engine={engine_result:#x}"
        )


class TestSliceBy8GeneratorAPI:
    """Structural tests for the slice8 generator parameter.

    Execution-correctness tests live in test_c_gen.py and
    test_rust_gen.py (TestGeneratedCSliceBy8Executes /
    TestGeneratedRustSliceBy8Executes).  These tests verify the API
    surface: returns aren't None, output contains the right markers,
    and out-of-range widths raise cleanly.
    """

    def test_c_slice8_emits_8_tables(self):
        # Arrange + Act
        result = generate_c("crc32", variant="slice8")

        # Assert -- generator returned a (header, source) pair and the
        # source contains the 2D slice-table declaration.
        assert result is not None, "generate_c crc32 variant='slice8' returned None"
        _header, source = result
        assert "crcglot_slice_crc32[8][256]" in source, (
            "C source missing 2D slice-table declaration"
        )

    def test_rust_slice8_emits_8_tables(self):
        # Arrange + Act
        code = generate_rust("crc32", variant="slice8")

        # Assert
        assert code is not None, "generate_rust crc32 variant='slice8' returned None"
        assert "CRCGLOT_SLICE_CRC32: [[u32; 256]; 8]" in code, (
            "Rust source missing 2D slice-table declaration"
        )

    @pytest.mark.parametrize("algo", ["crc8", "crc16-modbus"])
    def test_c_slice8_rejects_narrow_widths(self, algo):
        # Act + Assert
        with pytest.raises(ValueError, match="slice-by-8 needs width 32 or 64"):
            generate_c(algo, variant="slice8")

    @pytest.mark.parametrize("algo", ["crc8", "crc16-modbus"])
    def test_rust_slice8_rejects_narrow_widths(self, algo):
        # Act + Assert
        with pytest.raises(ValueError, match="slice-by-8 needs width 32 or 64"):
            generate_rust(algo, variant="slice8")

    def test_python_rejects_slice8_variant(self):
        """generate_python intentionally has no slice-by-8 path: Python's
        per-int overhead eats the speedup, so emitting slice-by-8 in
        Python would add code without any throughput benefit.  Asking
        for variant='slice8' raises ValueError."""
        # Act + Assert
        with pytest.raises(ValueError, match="Python has no slice-by-8 variant"):
            generate_python("crc32", variant="slice8")  # type: ignore[call-arg]  # ty: ignore[invalid-argument-type]

    def test_vhdl_rejects_slice8_variant(self):
        """Same rationale for VHDL: the generator is simulator-focused
        (a reference implementation), not synthesizable hardware where
        throughput optimization would matter.  variant='slice8'
        raises ValueError."""
        # Act + Assert
        with pytest.raises(ValueError, match="VHDL has no slice-by-8 variant"):
            generate_vhdl("crc32", variant="slice8")  # type: ignore[call-arg]  # ty: ignore[invalid-argument-type]


class TestCustomAlgorithm:
    """``custom_algorithm``: the one-call custom AlgorithmInfo builder.

    The same construction the CLI's --custom tokens and the MCP tools'
    custom_params go through, so the three surfaces cannot drift."""

    def test_check_is_computed(self):
        # Arrange / Act
        algo = custom_algorithm(
            width=16, poly=0x1234, init=0xFFFF, refin=True, refout=True
        )
        # Assert -- check equals the engine's CRC of the canonical input.
        expected = generic_crc(
            b"123456789",
            Crc(16, 0x1234, 0xFFFF, True, True, 0x0000),
        )
        assert algo.check == expected, (
            f"computed check {algo.check:#x} != engine {expected:#x}"
        )

    def test_defaults_and_source(self):
        # Act -- only the required parameters.
        algo = custom_algorithm(width=8, poly=0x07)
        # Assert
        assert algo.init == 0 and algo.xorout == 0, "init/xorout default to 0"
        assert algo.refin is False and algo.refout is False, (
            "reflections default to False"
        )
        assert algo.source == "custom", "provenance must say custom"

    def test_default_desc_is_a_width_label(self):
        """Regression for Fable 2026-12-10, generated Finding 11: the default
        was a parameter summary in Python's format (``refin=False``,
        ``xorout=0x0``), printed in every generated header directly above
        the Parameters line that states the same values as ``refin=false``,
        ``xorout=0x0000``."""
        # Act
        algo = custom_algorithm(
            width=16, poly=0xA097, init=0x1D0F, refin=True, refout=True
        )
        # Assert
        assert algo.desc == "Custom CRC-16", f"default desc: {algo.desc!r}"

    def test_explicit_desc_wins(self):
        # Act
        algo = custom_algorithm(width=8, poly=0x07, desc="vendor frame CRC")
        # Assert
        assert algo.desc == "vendor frame CRC", "explicit desc must be kept"

    @pytest.mark.parametrize("bad_width", [0, -1, 65, 200])
    def test_rejects_out_of_range_width(self, bad_width):
        """A width above 64 overflows the uint64 engine state and the
        generators' integer types (a value like 200 would otherwise emit a
        nonsense source file); below 1 is degenerate.  Both raise here, so
        the CLI / API / MCP custom paths all reject the same sets."""
        # Act / Assert
        with pytest.raises(ValueError, match="width must be in"):
            custom_algorithm(width=bad_width, poly=0x1021)

    def test_feeds_a_generator(self):
        # Arrange
        algo = custom_algorithm(
            width=16, poly=0xA097, init=0x1D0F, refin=True, refout=True
        )
        # Act -- exec the generated Python and run its self-test.
        from crcglot import LANGUAGES

        src = LANGUAGES["python"].generator_from_entry("vendor_crc", algo)
        ns: dict = {}
        exec(src, ns)
        # Assert -- the generated one-shot reproduces the computed check.
        actual = ns["vendor_crc"](b"123456789")
        assert actual == algo.check, (
            f"generated code {actual:#x} != computed check {algo.check:#x}"
        )


class TestCrcWidthValidation:
    """The Crc value object rejects an out-of-range width at construction.

    Regression for Finding 3 of the 0.25.0 independent-verification report
    (docs/verification/2026-06-18-independent.md): the direct Crc-to-engine compute
    path used to accept any width, so a width above 64 returned a wrong value
    silently and a width below 1 leaked a raw "negative shift count".  Guarding
    Crc.__post_init__ closes it for every entry point that speaks Crc, since none
    of them can be handed an invalid Crc.  The valid range is 1..64 and the
    message matches custom_algorithm so both doors behave identically.
    """

    @pytest.mark.parametrize("bad_width", [0, -1, 65, 200])
    def test_construction_rejects_out_of_range_width(self, bad_width):
        # Act / Assert
        with pytest.raises(
            ValueError, match=f"width must be in 1..64, got {bad_width}"
        ):
            Crc(bad_width, 0x1021, 0, False, False, 0)

    def test_message_matches_custom_algorithm(self):
        """Both doors must raise the same text, so a future edit can't let them
        drift (the report's fix goal was identical behaviour whichever door)."""
        # Arrange -- capture the message each path raises for the same bad width.
        with pytest.raises(ValueError) as via_crc:
            Crc(65, 0x1021, 0, False, False, 0)
        with pytest.raises(ValueError) as via_custom:
            custom_algorithm(width=65, poly=0x1021)
        # Assert
        actual = str(via_crc.value)
        expected = str(via_custom.value)
        assert actual == expected, (
            f"Crc and custom_algorithm width messages diverged: "
            f"{actual!r} != {expected!r}"
        )

    @pytest.mark.parametrize(
        "entry",
        [
            lambda c: generic_crc(b"x", c),
            lambda c: generic_crc_many([b"x"], c),
            lambda c: encode_int(b"x", c),
            lambda c: CrcStream.from_info(c),
        ],
        ids=["generic_crc", "generic_crc_many", "encode_int", "CrcStream.from_info"],
    )
    def test_every_crc_entry_point_is_guarded(self, entry):
        """Each compute entry point the report named rejects an out-of-range
        width, because it cannot receive a Crc that never constructed."""
        # Act / Assert
        with pytest.raises(ValueError, match="width must be in 1..64, got 65"):
            entry(Crc(65, 0x1021, 0, False, False, 0))

    @pytest.mark.parametrize("width", [1, 5, 8, 32, 64])
    def test_valid_widths_still_construct_and_compute(self, width):
        """The guard must not clip any supported width, sub-byte ones included."""
        # Act -- a minimal valid Crc at each width computes without raising.
        actual = generic_crc(b"123456789", Crc(width, 0x1, 0, False, False, 0))
        # Assert -- result fits the width (the point is that it did not raise).
        assert 0 <= actual < (1 << width), (
            f"width={width}: result {actual:#x} does not fit {width} bits"
        )


class TestCrcFieldValidation:
    """The Crc value object rejects poly / init / xorout that do not fit the width.

    Regression for Finding 4 of the Fable verification report
    (docs/verification/2026-07-02-fable.md): negative or above-width field values
    were silently masked by the engines, so ``custom_algorithm(poly=-1)``
    produced a check value corresponding to no real CRC and rendered
    ``poly=0x-1`` in its description.  Validating in ``Crc.__post_init__``
    surfaces the mistake at the boundary for every door that speaks Crc.
    """

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("poly", -1),
            ("poly", 0x1FF),
            ("init", -255),
            ("init", 0x100),
            ("xorout", -1),
            ("xorout", 0xFF00),
        ],
        ids=[
            "poly-negative",
            "poly-above-width",
            "init-negative",
            "init-above-width",
            "xorout-negative",
            "xorout-above-width",
        ],
    )
    def test_construction_rejects_out_of_range_field(self, field, value):
        # Arrange -- a valid width-8 Crc with one field pushed out of range.
        fields = {"poly": 0x07, "init": 0, "xorout": 0}
        fields[field] = value

        # Act / Assert -- the message names the field, the range, and the value.
        with pytest.raises(
            ValueError,
            match=f"{field} must be in 0..0xFF for width 8, got {value}",
        ):
            Crc(8, fields["poly"], fields["init"], False, False, fields["xorout"])

    def test_custom_algorithm_front_door_rejects_negative_poly(self):
        """The documented front door reports the identical message, so the two
        doors cannot drift (same goal as the width-message parity test)."""
        # Act / Assert
        with pytest.raises(
            ValueError, match="poly must be in 0..0xFFFF for width 16, got -1"
        ):
            custom_algorithm(width=16, poly=-1)

    def test_all_ones_fields_still_construct_and_compute(self):
        """The guard must not clip the legal maximum (every bit set)."""
        # Act -- mask-valued fields at width 8 compute without raising.
        actual = generic_crc(b"123456789", Crc(8, 0xFF, 0xFF, True, True, 0xFF))
        # Assert
        assert 0 <= actual <= 0xFF, (
            f"all-ones width-8 fields must compute; got {actual:#x}"
        )


class TestBufferNormalization:
    """Every engine sees the same bytes for exotic ``memoryview`` inputs.

    Regression for Finding 5 of the Fable verification report
    (docs/verification/2026-07-02-fable.md): a non-contiguous memoryview was
    rejected by the C engine (raw ``BufferError``) but silently accepted by
    the pure-Python path, and a multi-byte-item view produced a different
    value per engine (the C path hashed the underlying bytes, the pure path
    hashed 16-bit items as if they were bytes).  ``generic_crc``,
    ``generic_crc_many``, and ``CrcStream.update`` now normalize buffers at
    the boundary: contiguous non-byte views are re-cast to bytes (zero-copy),
    non-contiguous views get one friendly error on every path.
    """

    # Width 16 rides the C engine when built; width 5 always rides the
    # pure-Python engine.  Both must behave identically at the boundary.
    _CRC16 = Crc(16, 0x1021, 0xFFFF, False, False, 0)
    _CRC5 = Crc(5, 0x05, 0x1F, True, True, 0x1F)

    @pytest.mark.parametrize("crc", [_CRC16, _CRC5], ids=["c-engine", "pure-python"])
    def test_non_contiguous_view_rejected_on_every_engine(self, crc):
        # Arrange -- a strided view is not C-contiguous.
        strided = memoryview(bytes(range(64)))[::2]
        # Act / Assert
        with pytest.raises(ValueError, match="not C-contiguous"):
            generic_crc(strided, crc)

    @pytest.mark.parametrize("crc", [_CRC16, _CRC5], ids=["c-engine", "pure-python"])
    def test_multibyte_item_view_hashes_its_raw_bytes(self, crc):
        # Arrange -- array('H') exposes 2-byte items; its raw bytes are b"1234".
        arr = array.array("H", [0x3231, 0x3433])
        # Act
        actual = generic_crc(memoryview(arr), crc)
        expected = generic_crc(b"1234", crc)
        # Assert
        assert actual == expected, (
            f"'H'-format view must hash its raw bytes: {actual:#x} != {expected:#x}"
        )

    @pytest.mark.parametrize("crc", [_CRC16, _CRC5], ids=["c-engine", "pure-python"])
    def test_str_data_gets_bytes_like_typeerror_on_every_engine(self, crc):
        """The pure-Python loop used to leak ``unsupported operand type(s)``
        where the C path said "a bytes-like object is required"."""
        # Act / Assert
        with pytest.raises(TypeError, match="bytes-like"):
            generic_crc("123456789", crc)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

    def test_generic_crc_many_normalizes_each_buffer(self):
        # Arrange
        arr = array.array("H", [0x3231, 0x3433])
        # Act
        actual = generic_crc_many([memoryview(arr), b"1234"], self._CRC16)
        # Assert -- both entries hash the same underlying bytes.
        assert actual[0] == actual[1], (
            f"batch entries over the same bytes diverged: {actual}"
        )

    def test_crcstream_update_normalizes_too(self):
        # Arrange
        arr = array.array("H", [0x3231, 0x3433])
        s = CrcStream.from_crc(self._CRC5)
        # Act
        s.update(memoryview(arr))
        expected = generic_crc(b"1234", self._CRC5)
        # Assert
        assert s.digest() == expected, (
            f"stream over an 'H' view diverged from bytes: "
            f"{s.digest():#x} != {expected:#x}"
        )
        with pytest.raises(ValueError, match="not C-contiguous"):
            s.update(memoryview(bytes(range(16)))[::2])


class TestBackend:
    """``backend()`` is the public fact behind the silent C-or-Python
    fallback: the one way an environment can assert it got the accelerator
    without naming the private ``crcglot._c``.  The oracle is that private
    import, used here once so the public answer is checked against it on
    whichever build runs the suite.
    """

    def test_backend_matches_whether_the_extension_loaded(self):
        # Arrange
        try:
            import crcglot._c

            expected = "c"
        except ImportError:
            expected = "python"

        # Act
        import crcglot

        actual = crcglot.backend()

        # Assert
        assert actual == expected, (
            f"backend() returned {actual!r} but the extension import "
            f"{'succeeded' if expected == 'c' else 'failed'}"
        )

    def test_backend_is_a_public_name(self):
        import crcglot

        # Assert
        assert "backend" in crcglot.__all__, "backend is missing from crcglot.__all__"
