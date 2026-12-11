# Verification reports

Every adversarial verification pass of crcglot is recorded here, one file per pass, so the series has a permanent home instead of accumulating one-off filenames.

## The model: review by evidence, not by reading

crcglot is developed with Claude Code (Anthropic's AI coding tool), on these terms: every release gates on the verification matrix below, the reference values come from engines that are not ours, and the suite is yours to run.  You never have to trust how the code was written, only what it does when you run it.  If a vector fails, file an issue.

crcglot is a working example of shifting the basis of software correctness from human inspection of code to evidence of behavioral conformance.  The traditional chain (spec, implementation, a few unit tests, a reviewer's sign-off) locates trust in the review: someone read the code and vouched for it.  crcglot locates trust in a body of evidence built from sources that fail independently:

- **An exhaustively enumerated conformance matrix.**  Every catalogue algorithm, in every variant, in every target language, executed rather than sampled.  CRC correctness is a finite, enumerable space, and an enumerable space gets enumerated.
- **Vectors that cover regions, not points.**  The reference inputs (empty message, canonical check string, all 256 byte values, bulk pseudo-random data) stake out structural regions of the input space: the null path, the published anchor, the full byte table, the long-run mixing behavior.  Each vector class covers a distinct region of behavioral certainty, not another point on the happy path.
- **Expected values the code under test never computed.**  Two independent engines that had to agree, anchored to reveng's published constants.  A tool grading itself establishes nothing.
- **Cross-language execution as differential validation.**  The toolchains of all eleven target languages must interpret the same parameter set identically.  Agreement constrains the interpretation of the spec itself, not just any one implementation.
- **Adversarial passes (this series).**  Each pass rebuilds its oracle from scratch and tries to break the results: boundary conditions, parameterization ambiguity, the known failure modes of CRC bit handling.

Under this model the test suite is not a QA gate bolted onto development; it is the correctness argument.  The code is still reviewed, but the review is performed by evidence rather than by reading: a review by reading vouches for what the reviewer saw, while this one vouches for what the code does, on toolchains and inputs no reader holds in their head.  Trust comes from the density, diversity, and independence of the evidence, which is also why the suite is yours to re-run.

### The verification matrix

The evidence sources above organize into ten categories: the first nine are checked by the test suite on every run, and the tenth is the review series this directory records.  The README carries the one-line version of this table; this is the full mapping from category to the tests (or reports) that carry it.

| # | Category | What it checks | Where it lives |
| - | -------- | -------------- | -------------- |
| 1 | Reference vectors | reveng's published check value plus four goldens computed by two engines that had to agree, in the engine and in every generated file's embedded self-test | `tests/test_external_vectors.py`, `tests/test_independent_vectors.py`, `tests/test_verification_vectors.py` (engine, fast); the `_self_test()` embedded in every generated file (generated, slow) |
| 2 | Extended vectors | all 256 byte values, a 1 KiB pseudo-random pattern, boundary lengths 0/1/7/8/9/15/16/100 | the `all_bytes` / `binary_1k` goldens across the catalogue (fast + embedded); slice-by-8 vs bit-by-bit equivalence at boundary lengths in each `tests/test_<lang>_gen.py` (slow) |
| 3 | Random vectors | seeded random inputs, computed live by anycrc and crccheck, which must agree before the engine is graded | `tests/test_differential_random.py` (engine, fast); the committed goldens' two-oracle provenance re-run in `tests/test_vectors_provenance.py` (slow) |
| 4 | Cross-language equivalence | the whole catalogue × every supported variant, generated and executed in all eleven languages, all pinned to the same references | the batch execution tests in each `tests/test_<lang>_gen.py` (slow) |
| 5 | Streaming | init/update/finalize fed in chunks equals the one-shot result | `tests/test_stream.py`, `tests/test_independent_vectors.py` (engine, fast); the split-streaming phase in every software batch driver (generated, slow) |
| 6 | Segmentation | every split position of the check string and of a 33-byte message digests identically, plus curated boundary-hazard framings; n-way chunkings with mid-stream empty chunks searched over arbitrary messages | `tests/test_stream.py::TestSegmentation` on both engine backends (fast); `tests/test_stream.py::TestChunkingInvarianceProperty` (property-based, both backends, fast); `tests/test_independent_vectors.py::TestChunkingInvariance` (fast) |
| 7 | Byte-at-a-time | the fully segmented feed, one byte per update, equals the one-shot CRC | `tests/test_stream.py` (engine, fast); `tests/test_python_gen.py` (generated Python, fast); the `bytewise` phase in every software batch driver (slow); Verilog/VHDL update one byte per invocation by construction |
| 8 | Toolchain execution | generated source is compiled and run through gcc, rustc, go, dotnet, javac + java, tsx, zig, lua, iverilog, and ghdl (generated Python runs in the test process); acceptance is the execution result | batch (default) and `--exhaustive` classes in each `tests/test_<lang>_gen.py` (slow) |
| 9 | Parameter edge cases | sub-byte and non-byte-aligned widths, init/xorout edge values, asymmetric reflection in both orders, reverse-engineering ambiguity | catalogue-wide parametrization carries the odd widths everywhere (crc12-umts is the catalogue's one refin != refout entry); `tests/test_differential_random.py::TestAsymmetricReflectionDifferential` (fast); `TestAsymmetricCustomExecution` in each software `tests/test_<lang>_gen.py` (slow); `tests/test_reverse.py` (fast), whose `TestNoConfidentlyWrongRecovery` searches the off-catalogue parameter space for a counterexample to the never-confidently-wrong guarantee |
| 10 | Adversarial review | independent agents run separate verification passes: each rebuilds its own oracle from scratch, validates it against references outside the package, and tries to break the engine, the generators, and the reverse-engineering | the report series in this directory, one dated file per pass; harnesses are deliberately not archived (see the conventions below), so each pass re-earns its independence |

A row-10 finding is traceable end to end in the git history, not just in the report.  Each one leaves three permanent artifacts: the as-reviewed report entry, a fix commit that names it, and a regression test that cites it.  Examples: `aea296d` ("range-check CRC width at Crc construction (Finding 3)") closed the width guard from the first series' 0.25.0 re-run; the seven findings of the Fable pass drove `ee73c59` (boundary validation), `b2ccee2` (`--custom` width range), `0d61a3b` (custom-polynomial comment scoping), and `b9d9809` (stale citations and README scoping), closed by the resolution note in `de0fe1c`; and `tests/test_stream.py` carries regression tests citing Fable Findings 1 and 4 in their docstrings.

Two of these categories are searched rather than sampled.  Where an axis is genuinely infinite -- the off-catalogue CRC parameter space in row 9, the chunkings of a message in row 6 -- the tests are property-based (Hypothesis): the invariant is stated once, the library searches for a counterexample, and any failure is shrunk to a minimal reproducing case before it is reported.  Found counterexamples are pinned inline as explicit examples so they run forever after.  This does not replace the enumerated axes; the catalogue x variant x language cross stays exhaustive, because a countable space should be covered completely rather than sampled.  Nor is it unbounded: CI pins a derandomized profile with a fixed example budget, so a green run means the same thing on every machine, and the search is a bounded one -- evidence, not a proof.

Scoping notes, so the claim stays exactly as strong as it is.  This works as well as it does because crcglot's verify-space is countable while its input space is infinite: the suite enumerates the countable axis (algorithms × variants × languages) completely and covers the infinite one with structured and random samples, a shape the project uses to its advantage.  The same approach on a sprawling, non-enumerable behavior space buys evidence density, not exhaustiveness.  No finite test set can prove an implementation over an infinite input space, which is why these pages say "verified" and "checked", never "proven": the claim is convergent evidence, deliberately not proof.  And the harness was designed by the same development process it grades; the independent passes in this series exist to attack precisely that residual assumption.

## The execution cross

Rows 4 and 8 of the matrix are carried by a fully crossed structure: every catalogue algorithm, in every variant a target supports (bit-by-bit, table-driven, slice-by-8), in every target language, executed through its real toolchain.

| Language | bit-by-bit | table | slice-by-8 | executed via |
| -------- | :--------: | :---: | :--------: | ------------ |
| C / C++ | ✓ | ✓ | ✓ | `gcc` |
| Rust | ✓ | ✓ | ✓ | `rustc` |
| Go | ✓ | ✓ | ✓ | `go` |
| C# | ✓ | ✓ | ✓ | `dotnet` |
| Java | ✓ | ✓ | ✓ | `javac` + `java` |
| TypeScript | ✓ | ✓ | ✓ | `tsx` (Node) |
| Zig | ✓ | ✓ | ✓ | `zig` |
| Lua | ✓ | ✓ | — | `lua` (5.3+) |
| Python | ✓ | ✓ | — | CPython |
| Verilog | ✓ | — | — | `iverilog` |
| VHDL | ✓ | — | — | `ghdl` |

Every ✓ is the whole catalogue generated, compiled, and executed through that real toolchain, with outputs checked against the reference vectors.  It runs in two places: Linux CI (the `exec.yml` workflow, on every change) and the maintainer's Windows reference box before each release.  The em-dash cells are variants the target deliberately does not offer, not gaps in coverage.

The cross is also why crcglot's test count runs into the thousands.  The count is not coverage chasing: it is a small set of assertions parametrized over algorithms × languages × variants × reference inputs, because CRC correctness is a finite, enumerable space and covering an enumerable space exhaustively is cheap (the whole cross runs in about a minute).  The number measures the size of the matrix, not the size of the test code.

CI runs two workflows on every push.  The fast tier (`tests.yml`, across the Python version and OS matrix) checks every algorithm in crcglot's catalogue against four independent reference vectors (the empty input, the canonical `"123456789"` check string, all 256 byte values, and a 1 KiB pseudo-random pattern), computed by two independent engines that had to agree, so the null, the trivial, and the complex cases are all covered and a silent regression in crcglot's own engine can't hide; the Python generator is run end-to-end (generated, exec'd, and exercised) against those same vectors.  The execution tier (`exec.yml`, Linux) then compiles and executes the generated source for every algorithm in the ten compiled/simulated targets and re-checks the runtime result: the same algorithm coverage, exercised through each real toolchain, with a gate that fails the build on any skipped test so a missing toolchain can never pass silently.

## The series

| Report | Reviewer | Target | Outcome |
| ------ | -------- | ------ | ------- |
| [2026-06-18-independent.md](2026-06-18-independent.md) | Claude (external check) | 0.23.0, re-run against 0.25.0 | 3 findings (C# compile, HDL self-test scope, width guard); all resolved by 0.25.1 |
| [2026-07-02-fable.md](2026-07-02-fable.md) | Claude Fable 5 | 0.25.1 | 7 boundary / accuracy findings, none touching computed values; all resolved same day |
| [2026-12-10-fable-text.md](2026-12-10-fable-text.md) | Claude Fable 5.2 | 0.33.4 plus unreleased comment changes; crcglot's own text only (docs, help, docstrings, MCP descriptions, error messages) | 17 findings; one reaches computed values (`crc8-bacnet` uses the wrong polynomial), the rest are text, defaults and error paths; all resolved same day (ships after 0.33.4) |
| [2026-12-10-fable-generated.md](2026-12-10-fable-generated.md) | Claude Fable 5.2 | same tree; the comments and doc text inside generated code, every language × style × variant, examples executed | 11 findings; every example and check line held, `crc8-bacnet` found independently, the rest are wrong facts in headers, the reproduce block, and doc-tool rendering; all resolved same day (ships after 0.33.4) except one declined sub-point, the Rust example's `ignore` fence, with the reason in the report |

## Conventions

- **One file per pass**, named `YYYY-MM-DD-<reviewer>.md` (date the pass ran, then a short reviewer slug). Date-first keeps the directory listing chronological.
- **The report is written as-reviewed and never edited after the fact.** When findings close, a Resolution section is appended below the original text, so the as-reviewed record stands next to how each finding ended. A re-run against a later version may also be appended to the same file (the first report carries its 0.25.0 re-verification this way).
- **Update the table above in the same commit** that adds a report or appends a resolution.
- **Harnesses are not archived.** Each pass builds its oracle and harnesses from scratch and validates the oracle against references outside the package (zlib, published check constants) before grading anything; that independence is the method, so re-using a prior pass's harness would weaken the next pass. The report documents the method well enough to rebuild it.

## What a pass covers

The method contract, common to every report so far: an independently-built oracle that must earn its role before grading; generated code checked by execution through real toolchains, never by inspection; no reliance on the bundled test suite; and every correctness claim graded against references that do not come from crcglot.
