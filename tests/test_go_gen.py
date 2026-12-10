"""Tests for the Go CRC code generator.

Two layers:

* **Structural** (fast, always run) -- shape checks on the emitted
  source: ``package crc`` declaration, function signatures, Go integer
  types matching the algorithm width, ``_self_test`` block, embedded
  check value, ``refout != refin`` finalize reflection branch
  (reachable only via ``generate_go_from_entry`` since no catalogue
  entry has them unequal).

* **Execution-verified** (marked ``slow``, skipped without ``go``) --
  shells out to ``go run`` to compile and run a synthesized harness
  asserting against the reveng canonical check value for every
  algorithm in the catalogue.  Same pattern as ``test_rust_gen.py``.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from typing import Literal

import pytest

from crcglot import UnknownAlgorithmError

from crcglot import (
    ALGORITHMS,
    LANGUAGES,
    AlgorithmInfo,
    generate_go,
    generate_go_from_entry,
)
from crcglot._helpers import crc_function_names


HAS_GO = shutil.which("go") is not None


def _func_name(algo: str) -> str:
    return algo.replace("-", "_").replace(".", "_")


def _go_state_type(width: int) -> str:
    """Pick the Go state type to match what generate_go uses internally."""
    if width <= 8:
        return "uint8"
    if width <= 16:
        return "uint16"
    if width <= 32:
        return "uint32"
    return "uint64"


# Input lengths spanning degenerate, sub-chunk, exact-chunk, mixed.
_SLICE8_INPUT_LENGTHS = (0, 1, 7, 8, 9, 15, 16, 100)


def _slice8_algos() -> list[str]:
    """Catalogue algorithms eligible for slice-by-8 (width 32 or 64)."""
    return sorted(n for n, a in ALGORITHMS.items() if a.width in (32, 64))


class TestGenerateGo:
    """generate_go returns a single .go source string with package crc."""

    def test_generates_code(self):
        # Act
        code = generate_go("crc16-modbus")

        # Assert
        assert code is not None, "generator returned code"
        assert "package crc" in code, "package declaration present"
        names = crc_function_names(_func_name("crc16-modbus"), "pascal")
        assert f"func {names['oneshot']}(" in code, "one-shot function name"
        assert "uint16" in code, "correct state type"
        assert "0x4B37" in code, "check value embedded"
        assert f"func {names['self_test']}() bool" in code, "self-test emitted"

    def test_unknown_algorithm_raises_with_a_suggestion(self):
        """It returned None, so ``header, source = ...`` failed with a
        TypeError far from the typo (Fable 2026-12-10, text Finding 11)."""
        # Act + Assert
        with pytest.raises(UnknownAlgorithmError, match="did you mean"):
            generate_go("crc99")

    def test_crc8_uses_uint8(self):
        # Act
        code = generate_go("crc8")

        # Assert
        assert code is not None, "generator returned code"
        assert "uint8" in code, "CRC-8 should use uint8"

    def test_crc32_uses_uint32(self):
        # Act
        code = generate_go("crc32")

        # Assert
        assert code is not None, "generator returned code"
        assert "uint32" in code, "CRC-32 should use uint32"

    def test_crc64_uses_uint64(self):
        # Act
        code = generate_go("crc64-xz")

        # Assert
        assert code is not None, "generator returned code"
        assert "uint64" in code, "CRC-64 should use uint64"

    def test_symbol_override(self):
        # Act
        code = generate_go("crc32", symbol="MyCrc32")

        # Assert
        assert code is not None, "generator returned code"
        assert "func MyCrc32(" in code, "symbol override applied"
        assert "func MyCrc32_self_test() bool" in code, (
            "self-test uses the overridden symbol"
        )

    def test_table_emits_table_constant(self):
        # Act
        code = generate_go("crc32", variant="table")

        # Assert - table variable is fname-prefixed so multiple
        # generated CRCs can coexist in the same Go package without
        # name collision.
        assert code is not None, "generator returned code"
        assert "var _crc32_table = [256]uint32{" in code, (
            "table-driven variant emits the lookup table"
        )

    def test_slice8_emits_eight_tables(self):
        # Act
        code = generate_go("crc32", variant="slice8")

        # Assert
        assert code is not None, "generator returned code"
        assert "var _crc32_sliceTables = [8][256]uint32{" in code, (
            "slice-by-8 variant emits the 2D table"
        )
        # Sanity: all 8 sub-table headers should be present.
        for i in range(8):
            assert f"// T{i}" in code, f"slice-by-8 missing T{i} comment"

    @pytest.mark.parametrize("algo", ["crc8", "crc16-modbus"])
    def test_slice8_rejects_narrow_widths(self, algo):
        # Act + Assert
        with pytest.raises(ValueError, match="slice-by-8 needs width 32 or 64"):
            generate_go(algo, variant="slice8")

    @pytest.mark.parametrize("name", sorted(ALGORITHMS.keys()))
    def test_all_catalogue_entries_compile_shape(self, name):
        # Act
        code = generate_go(name)

        # Assert - structural only; execution tests verify behaviour
        assert code is not None, f"generate_go({name!r}) returned code"
        names = crc_function_names(_func_name(name), "pascal")
        assert f"func {names['oneshot']}(" in code, f"{name}: one-shot function present"
        assert f"func {names['self_test']}() bool" in code, f"{name}: self_test present"


class TestGenerateGoFromEntryRefoutBranch:
    """The ``refout != refin`` finalize-reflection branch is only
    reachable via generate_go_from_entry because no catalogue entry
    has refout differing from refin.  Exercise it explicitly.
    """

    def test_refout_differs_from_refin_emits_reflection(self):
        # Arrange - synthetic entry with refout != refin
        algo = AlgorithmInfo(
            width=16,
            poly=0x1021,
            init=0x0000,
            refin=False,
            refout=True,
            xorout=0x0000,
            check=0x0000,
            desc="synthetic refout!=refin probe",
            source="custom",
        )

        # Act
        code = generate_go_from_entry("synthetic_refout", algo)

        # Assert
        assert "reflect output (refout != refin)" in code, "reflection comment present"
        assert "var reflected uint16 = 0" in code, "reflection variable declared"


_EXIT_CODE_LABEL = {
    0: "(all checks passed)",
    1: "_self_test failed (one-shot check value wrong)",
    2: "split-at-4 streamed result wrong",
    3: "empty-chunk-first streamed result wrong",
    4: "empty-chunk-last streamed result wrong",
}


@pytest.mark.exhaustive
@pytest.mark.slow
@pytest.mark.skipif(not HAS_GO, reason="go toolchain not on PATH")
class TestGeneratedGoExecutes:
    """Shell out to ``go run`` to compile and execute the generated
    code.  The runner checks four things in one compiled binary:

      1. ``_self_test()``        -- four inputs vs independent references
      2. split-at-4 streaming    -- init / update("1234") /
                                    update("56789") / finalize
      3. empty-chunk-first       -- init / update("") /
                                    update("123456789") / finalize
      4. empty-chunk-last        -- init / update("123456789") /
                                    update("") / finalize

    Distinct exit codes (1..4) let a failure point to which pattern
    broke; 0 means every pattern matched the catalogue check value.
    Folding all four into one binary keeps the compile budget the
    same as a one-shot-only test.
    """

    @pytest.mark.parametrize(
        ("name", "variant"),
        [
            pytest.param(n, v, id=f"{n}-{v}")
            for n in sorted(ALGORITHMS)
            for v in ("bitwise", "table")
            # Table needs width >= 8; the generators refuse it below that.
            if v == "bitwise" or ALGORITHMS[n].width >= 8
        ],
    )
    def test_oneshot_and_streaming(self, name, variant, tmp_path):
        # Arrange
        algo = ALGORITHMS[name]
        expected = algo.check
        gtype = _go_state_type(algo.width)
        code = generate_go(name, variant=variant)
        assert code is not None, f"generate_go({name!r}) returned code"
        # No symbol= override here, so the generated functions use the Go
        # default PascalCase naming -- the harness call sites must match.
        names = crc_function_names(_func_name(name), "pascal")
        code = code.replace(
            "package crc",
            'package main\n\nimport "os"',
            1,
        )
        runner = textwrap.dedent(f"""
            func main() {{
                expected := {gtype}({hex(expected)})
                if !{names["self_test"]}() {{
                    os.Exit(1)
                }}
                // split-at-4
                s := {names["init"]}()
                s = {names["update"]}(s, []byte("1234"))
                s = {names["update"]}(s, []byte("56789"))
                if {names["finalize"]}(s) != expected {{
                    os.Exit(2)
                }}
                // empty-chunk-first
                s = {names["init"]}()
                s = {names["update"]}(s, []byte(""))
                s = {names["update"]}(s, []byte("123456789"))
                if {names["finalize"]}(s) != expected {{
                    os.Exit(3)
                }}
                // empty-chunk-last
                s = {names["init"]}()
                s = {names["update"]}(s, []byte("123456789"))
                s = {names["update"]}(s, []byte(""))
                if {names["finalize"]}(s) != expected {{
                    os.Exit(4)
                }}
                os.Exit(0)
            }}
        """)
        src = code + runner
        src_path = tmp_path / "main.go"
        src_path.write_text(src, encoding="utf-8")

        # Act
        result = subprocess.run(
            ["go", "run", str(src_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )

        # Assert
        label = _EXIT_CODE_LABEL.get(result.returncode, "(compile or runtime error)")
        assert result.returncode == 0, (
            f"{name} (variant={variant}): go run exited "
            f"{result.returncode} {label}; stderr={result.stderr!r}"
        )


@pytest.mark.exhaustive
@pytest.mark.slow
@pytest.mark.skipif(not HAS_GO, reason="go toolchain not on PATH")
class TestGeneratedGoSliceBy8Executes:
    """Slice-by-8 equivalence with bit-by-bit in generated Go.

    Strategy mirrors test_c_gen.TestGeneratedCSliceBy8Executes:
    generate both forms under disjoint symbol names, compile both into
    the same ``package main``, assert byte-equal output across a range
    of input lengths.  Since the bit-by-bit form is already
    reveng-verified, equivalence proves slice-by-8 is correct.

    Limited to CRC-32 / CRC-64 algorithms; slice-by-8 only makes sense
    at those widths (validated by the variant='slice8' ValueError in the
    generator).
    """

    @pytest.mark.parametrize("name", _slice8_algos())
    def test_slice8_matches_bitbybit(self, name, tmp_path):
        # Arrange -- generate two .go files with disjoint symbol names.
        bb_sym = f"{_func_name(name)}_bb"
        s8_sym = f"{_func_name(name)}_s8"
        bb_code = generate_go(name, symbol=bb_sym)
        s8_code = generate_go(name, variant="slice8", symbol=s8_sym)
        assert bb_code is not None, f"generate_go({name!r}) returned None"
        assert s8_code is not None, (
            f"generate_go({name!r}, variant='slice8') returned None"
        )

        # Convert the first file's ``package crc`` to ``package main``
        # AND inject ``import "os"`` immediately after, so the import
        # lands before any var/func declarations (Go requires that).
        bb_code = bb_code.replace(
            "package crc",
            'package main\n\nimport "os"',
            1,
        )
        # The second file's package line + comment header collide with
        # the first; keep only the function bodies + tables.  Locate
        # the first ``var`` or ``func`` line and slice from there.
        marker_idx = min(
            (s8_code.find(p) for p in ("\nvar ", "\nfunc ") if s8_code.find(p) >= 0),
            default=-1,
        )
        assert marker_idx > 0, "could not find first var/func in s8 source"
        s8_body = s8_code[marker_idx:]

        gtype = _go_state_type(ALGORITHMS[name].width)
        lengths_csv = ", ".join(str(n) for n in _SLICE8_INPUT_LENGTHS)
        runner = textwrap.dedent(f"""
            func main() {{
                var buf [256]byte
                for k := 0; k < 256; k++ {{ buf[k] = byte(k) }}
                lengths := []int{{ {lengths_csv} }}
                for i, n := range lengths {{
                    var bb {gtype} = {bb_sym}(buf[:n])
                    var s8 {gtype} = {s8_sym}(buf[:n])
                    if bb != s8 {{
                        os.Exit(i + 1)
                    }}
                }}
                os.Exit(0)
            }}
        """)
        src = bb_code + s8_body + runner
        src_path = tmp_path / "main.go"
        src_path.write_text(src, encoding="utf-8")

        # Act
        result = subprocess.run(
            ["go", "run", str(src_path)],
            capture_output=True,
            text=True,
            timeout=60,
        )

        # Assert -- exit 0 means slice-by-8 == bit-by-bit at every length;
        # nonzero index identifies which input length disagreed.
        assert result.returncode == 0, (
            f"{name}: go run exited {result.returncode} "
            f"(length index, 0 = ok); stderr={result.stderr!r}"
        )


# ─────────────────────────────────────────────────────────────────────
# Batch execution -- whole catalogue x every variant merged into one
# ``package main`` and built + run in ONE go invocation instead of one per
# case.  DEFAULT path; the per-algorithm classes above are kept behind
# ``exhaustive`` for isolation.  Go tables are already per-symbol
# (``_<sym>_table``), so this needs no Phase-1 change.  Full rationale incl.
# the mandatory ``xdist_group`` pin is in CLAUDE.md, "Execution tests:
# batch vs exhaustive".
# ─────────────────────────────────────────────────────────────────────

_GoVariant = Literal["bitwise", "table", "slice8"]
_GO_VARIANT_TAG: dict[_GoVariant, str] = {"bitwise": "b", "table": "t", "slice8": "s8"}


def _go_batch_cases() -> list[tuple[str, _GoVariant]]:
    """(name, variant) for every algorithm x supported Go variant."""
    cases: list[tuple[str, _GoVariant]] = []
    for name in sorted(ALGORITHMS.keys()):
        variants: list[_GoVariant] = ["bitwise"]
        # Table needs width >= 8; the generators refuse it below that.
        if ALGORITHMS[name].width >= 8:
            variants.append("table")
        if ALGORITHMS[name].width in (32, 64):
            variants.append("slice8")
        for v in variants:
            cases.append((name, v))
    return cases


def _go_batch_driver_case(name: str, variant: _GoVariant) -> str:
    """One Go block: <sym>_self_test() + split-streaming + byte-at-a-time
    checks, printing ``<name>/<variant> PASS|FAIL:<phase>``."""
    sym = f"{_func_name(name)}_{_GO_VARIANT_TAG[variant]}"
    algo = ALGORITHMS[name]
    gtype = _go_state_type(algo.width)
    lit = f"{gtype}({hex(algo.check)})"
    tag = f"{name}/{variant}"
    return (
        f"\tif !{sym}_self_test() {{\n"
        f'\t\tfmt.Println("{tag} FAIL:oneshot")\n'
        "\t} else {\n"
        f"\t\ts := {sym}_init()\n"
        f"\t\ts2 := {sym}_init()\n"
        f'\t\tfull := []byte("123456789")\n'
        f"\t\ts = {sym}_update(s, full[0:4])\n"
        f"\t\ts = {sym}_update(s, full[4:9])\n"
        "\t\tfor i := 0; i < 9; i++ {\n"
        f"\t\t\ts2 = {sym}_update(s2, full[i:i+1])\n"
        "\t\t}\n"
        f"\t\tif {sym}_finalize(s) != {lit} {{\n"
        f'\t\t\tfmt.Println("{tag} FAIL:streaming")\n'
        f"\t\t}} else if {sym}_finalize(s2) != {lit} {{\n"
        f'\t\t\tfmt.Println("{tag} FAIL:bytewise")\n'
        "\t\t} else {\n"
        f'\t\t\tfmt.Println("{tag} PASS")\n'
        "\t\t}\n"
        "\t}"
    )


@pytest.fixture(scope="session")
def go_batch_results(tmp_path_factory) -> dict[str, str]:
    """Generate every (algorithm, variant) under a unique symbol, merge into
    one ``package main``, build + run once, return ``{"name/variant": ...}``."""
    if not HAS_GO:
        return {}
    cases = _go_batch_cases()
    bodies, driver = [], []
    for name, variant in cases:
        sym = f"{_func_name(name)}_{_GO_VARIANT_TAG[variant]}"
        code = generate_go(name, symbol=sym, variant=variant)
        assert code is not None, f"generate_go({name!r}) returned None"
        # Drop each module's comment header + ``package crc`` line; keep the
        # code after it.  One ``package main`` is prepended for the whole file.
        bodies.append(code.partition("package crc")[2])
        driver.append(_go_batch_driver_case(name, variant))
    src = (
        'package main\n\nimport "fmt"\n'
        + "".join(bodies)
        + "\n\nfunc main() {\n"
        + "\n".join(driver)
        + "\n}\n"
    )
    d = tmp_path_factory.mktemp("go_batch")
    main_go = d / "main.go"
    main_go.write_text(src, encoding="utf-8")
    proc = subprocess.run(
        ["go", "run", str(main_go)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=d,
    )
    if proc.returncode != 0:
        pytest.fail(
            "Go batch failed to build/run (a collision or codegen error):\n"
            + proc.stderr[:3000]
        )
    results: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        key, _, res = line.strip().rpartition(" ")
        if key:
            results[key] = res
    return results


@pytest.mark.slow
@pytest.mark.skipif(not HAS_GO, reason="go toolchain not on PATH")
# One xdist worker so the session-scoped go build runs once, not per worker.
# See CLAUDE.md "Execution tests: batch vs exhaustive".
@pytest.mark.xdist_group("go_batch")
@pytest.mark.parametrize("name,variant", _go_batch_cases())
def test_go_batch_execution(name, variant, go_batch_results):
    # Assert -- the single-build driver reported PASS for this case.
    key = f"{name}/{variant}"
    actual = go_batch_results.get(key)
    assert actual == "PASS", (
        f"{key}: expected PASS, got {actual!r} "
        f"(missing => absent from the one-shot batch run's output)"
    )


_MULTI_ALGOS = ["crc32", "crc16-modbus", "crc8"]


@pytest.mark.slow
@pytest.mark.skipif(not HAS_GO, reason="go toolchain not on PATH")
@pytest.mark.xdist_group("go_multi")
def test_go_combined_multi_algorithm_compiles_and_runs(tmp_path):
    """The CLI's multi-algorithm bundle (combine_go) must produce one
    valid `package crc` file whose self_tests all pass."""
    # Arrange -- combine several algorithms exactly as the CLI does, then
    # swap the package clause for an executable main (as the exec tests do).
    combined = LANGUAGES["go"].generate_files(_MULTI_ALGOS)[0].content
    assert combined.count("package crc") == 1, "exactly one package clause"
    src = combined.replace("package crc", 'package main\n\nimport "os"', 1)
    src += (
        "\n\nfunc main() {\n"
        + "\n".join(
            # generate_go(n) has no symbol= override, so the self_test uses the
            # Go default PascalCase name; the call site must match.
            f"\tif !{crc_function_names(_func_name(n), 'pascal')['self_test']}() "
            f"{{ os.Exit({i + 1}) }}"
            for i, n in enumerate(_MULTI_ALGOS)
        )
        + "\n\tos.Exit(0)\n}\n"
    )
    (tmp_path / "main.go").write_text(src, encoding="utf-8")

    # Act
    result = subprocess.run(
        ["go", "run", str(tmp_path / "main.go")],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
    )

    # Assert -- 0 means every bundled algorithm's self_test passed.
    assert result.returncode == 0, (
        f"combined package failed (rc {result.returncode}); stderr={result.stderr!r}"
    )


# ─────────────────────────────────────────────────────────────────────
# Asymmetric custom execution -- see the matching section in test_c_gen.py:
# refin != refout in the direction crc12-umts does not cover, plus the
# reflect+XOR finalize, compiled and graded against two-oracle values.
# ─────────────────────────────────────────────────────────────────────

_ASYM_IDS = ["refin-only", "refout-only-xor"]


@pytest.fixture(scope="session")
def go_asymmetric_results(asymmetric_oracle_cases, tmp_path_factory) -> dict[str, str]:
    """Build both refin != refout customs plus an oracle-literal driver as
    one ``package main``, run once, return ``{label: "PASS"|"FAIL"}``."""
    if not HAS_GO:
        return {}
    bodies, driver = [], []
    for label, algo, oracle in asymmetric_oracle_cases:
        sym = "asym_" + label.replace("-", "_")
        code = generate_go_from_entry(sym, algo, symbol=sym)
        assert code is not None, f"generate_go_from_entry({label!r}) returned None"
        bodies.append(code.partition("package crc")[2])
        gtype = _go_state_type(algo.width)
        # Each check in its own block so ``s`` stays block-scoped per custom.
        driver.append(
            "\t{\n"
            f"\t\ts := {sym}_init()\n"
            f'\t\ts = {sym}_update(s, []byte("123456789"))\n'
            f"\t\tif {sym}_finalize(s) != {gtype}({hex(oracle)}) {{\n"
            f'\t\t\tfmt.Println("{label} FAIL")\n'
            "\t\t} else {\n"
            f'\t\t\tfmt.Println("{label} PASS")\n'
            "\t\t}\n"
            "\t}"
        )
    src = (
        'package main\n\nimport "fmt"\n'
        + "".join(bodies)
        + "\n\nfunc main() {\n"
        + "\n".join(driver)
        + "\n}\n"
    )
    d = tmp_path_factory.mktemp("go_asym")
    main_go = d / "main.go"
    main_go.write_text(src, encoding="utf-8")
    proc = subprocess.run(
        ["go", "run", str(main_go)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=d,
    )
    if proc.returncode != 0:
        pytest.fail("asymmetric custom Go failed to build/run:\n" + proc.stderr[:3000])
    results: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        key, _, res = line.strip().rpartition(" ")
        if key:
            results[key] = res
    return results


@pytest.mark.slow
@pytest.mark.skipif(not HAS_GO, reason="go toolchain not on PATH")
@pytest.mark.xdist_group("go_batch")
class TestAsymmetricCustomExecution:
    """Compiled Go for ``refin != refout`` customs must reproduce the value
    two independent oracles agreed on -- the asymmetry direction and the
    reflect+XOR finalize that no catalogue algorithm reaches."""

    @pytest.mark.parametrize("idx", [0, 1], ids=_ASYM_IDS)
    def test_generated_code_matches_oracle(
        self, idx, asymmetric_oracle_cases, go_asymmetric_results
    ):
        # Assert -- the single-build driver reported PASS for this custom.
        label, _algo, oracle = asymmetric_oracle_cases[idx]
        actual = go_asymmetric_results.get(label)
        assert actual == "PASS", (
            f"{label}: compiled Go disagreed with the two-oracle value "
            f"0x{oracle:X} (got {actual!r}; missing => absent from driver output)"
        )


# ── gofmt layout ──────────────────────────────────────────────────────────


def _gofmt_requests() -> dict[str, dict]:
    """Every variant x comment style for crc32, plus a bundle and a custom."""
    from crcglot.catalogue import custom_algorithm

    go = LANGUAGES["go"]
    custom = custom_algorithm(width=13, poly=0x1CF5, init=0x1ABC, refout=True)
    requests: dict[str, dict] = {}
    for style in (s.name for s in go.styles):
        for variant in sorted(go.variants):
            requests[f"{style}-{variant}"] = dict(
                algorithm="crc32", variant=variant, comment_style=style
            )
        requests[f"{style}-bundle"] = dict(
            algorithm=["crc32", "crc8", "crc12-umts"], comment_style=style
        )
        requests[f"{style}-custom"] = dict(custom=custom, comment_style=style)
    return requests


_GOFMT_REQUESTS = _gofmt_requests()


class TestGoOutputIsGofmtClean:
    """Generated Go is laid out the way gofmt lays it out.

    Regression for Fable 2026-12-10, generated Finding 11: the generator
    indented with four spaces, where gofmt uses tabs, and indented doc
    comment code blocks with spaces, which gofmt rewrites to one tab after
    ``//``.  So ``gofmt -l`` listed every generated file, and a project
    that checks formatting in CI rejected it.
    """

    @pytest.mark.parametrize("request_id", list(_GOFMT_REQUESTS))
    def test_no_line_is_indented_with_spaces(self, request_id):
        # Arrange
        (f,) = LANGUAGES["go"].generate_files(**_GOFMT_REQUESTS[request_id])

        # Act
        actual = [ln for ln in f.content.splitlines() if ln.startswith(" ")]

        # Assert
        assert actual == [], f"go/{request_id}: space-indented lines {actual[:3]}"

    @pytest.mark.parametrize("request_id", list(_GOFMT_REQUESTS))
    def test_update_doc_example_is_a_tab_code_block(self, request_id):
        # Arrange
        (f,) = LANGUAGES["go"].generate_files(**_GOFMT_REQUESTS[request_id])

        # Act -- the loop line of each update doc's example.
        actual = [
            ln for ln in f.content.splitlines() if "range chunks" in ln and "//" in ln
        ]

        # Assert
        assert actual, f"go/{request_id}: no streaming loop in a comment"
        assert all(ln.startswith("//\tfor ") for ln in actual), (
            f"go/{request_id}: loop lines not tab code blocks: {actual}"
        )

    @pytest.mark.slow
    @pytest.mark.skipif(shutil.which("gofmt") is None, reason="gofmt not on PATH")
    def test_gofmt_lists_no_file(self, tmp_path):
        # Arrange -- every catalogue entry in plain style, plus the grid,
        # written as the CLI writes a file (one final newline, LF).
        go = LANGUAGES["go"]
        requests = dict(_GOFMT_REQUESTS)
        for name in ALGORITHMS:
            requests[f"plain-{name}"] = dict(algorithm=name, comment_style="plain")
        for request_id, request in requests.items():
            folder = tmp_path / request_id
            folder.mkdir()
            for f in go.generate_files(**request):
                (folder / f.filename).write_bytes(f"{f.content}\n".encode())

        # Act
        run = subprocess.run(
            ["gofmt", "-l", "."], cwd=tmp_path, capture_output=True, text=True
        )
        actual = run.stdout.split()

        # Assert
        assert run.returncode == 0, f"gofmt failed: {run.stderr}"
        assert actual == [], f"gofmt would reformat {len(actual)}: {actual[:5]}"
