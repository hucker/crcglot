# Generated code style: comments and naming

The code crcglot delivers is the same code its CI generated, compiled, ran, and checked against independent reference vectors, and every delivered file embeds a self-test you should run once on your target to confirm your compiler settings, endianness, and integer widths reproduce that verified behavior ([The embedded self-test](#the-embedded-self-test) below covers what it checks and why).  This page covers how the output *reads*: documented in your doc-tool's convention, named in your language's casing.  Both axes are queryable, so UIs and scripts never hardcode them.

## Documentation comments

Every file gets a header (algorithm parameters, a copy-paste streaming example, the self-test contract) and a doc comment above each of the five functions, so a reader learns the `init → update* → finalize` streaming contract from the source, not from the tests.  The streaming example is a loop that feeds the message to `update` one chunk at a time.  `update`'s own doc comment repeats it, because that comment is what most editors show when you hover over a call.  Pick the convention with `--comment=<style>`; `plain` (clean human-readable comments in each language's native syntax) is the default and the one style every language has; most languages also have their doc tool's own style:

| Language           | `--comment` styles                                    |
| ------------------ | ----------------------------------------------------- |
| C / C++ ⚙️          | `plain`, `doxygen`                                    |
| C# #️⃣               | `plain`, `doxygen`, `docfx` (XML `/// <summary>`)     |
| Java ☕             | `plain`, `doxygen`, `javadoc`                         |
| Python 🐍           | `plain`, `google`, `numpy`, `rest` (Sphinx `:param:`) |
| Rust 🦀             | `plain`, `rustdoc` (`//!` + `///`, `# Arguments`)     |
| Go 🚦               | `plain`, `godoc`                                      |
| TypeScript 🔷       | `plain`, `jsdoc` (TSDoc)                              |
| Zig ⚡              | `plain` (`///` doc comments)                          |
| Lua 🌙              | `plain` (requires Lua 5.3+)                           |
| Verilog 🔧 / VHDL 🔌 | `plain`                                               |

```bash
crcglot c crc32 --comment=doxygen        # /** @brief @param @return */
crcglot python crc32 --comment=numpy     # numpydoc underlined Parameters / Returns
crcglot rust crc32 --comment=rustdoc     # //! module doc, /// items with # Arguments
```

In the `godoc` and `rustdoc` styles the file header is the package or module documentation (`// Package crc implements ...` above `package crc`, or `//!` lines), so `go doc` and `cargo doc` show it.  A `rustdoc` file therefore has to be a module's own source file (`mod crc32;`): Rust rejects `//!` lines in a file brought in with `include!` or pasted below other items.  The `plain` style works either way.

crcglot offers each language only the styles its doc-tool actually understands: `crcglot rust --comment=doxygen` is rejected, because Doxygen doesn't read Rust.  The matrix is derived from the styles themselves; nothing hardcodes it.

**Building a UI?**  The matrix is queryable, so a front end can populate a language → style dropdown with no hardcoding.  Each record carries a machine `name` (the dropdown value, handed back to the generator), a human `label`, and a `description`:

```pycon
>>> from crcglot.comments import comment_styles_for_language
>>> for s in comment_styles_for_language("python"):
...     print(f"{s.name:<6} | {s.label:<16} | {s.description}")
plain  | Plain            | Human-readable comments in the language's native syntax
google | Google           | Google-style docstrings (Args / Returns / Note)
numpy  | NumPy            | NumPy (numpydoc) docstrings, underlined Parameters / Returns
rest   | reStructuredText | Sphinx field-list docstrings (:param: / :returns:)
```

The generators take the chosen name directly (`LANGUAGES["python"].generator("crc32", comment_style="numpy")`), and the same `{name, label, description}` records are served over MCP in the `crcglot://languages.json` resource (each language's `comment_styles`).

### Why generate the docs instead of asking an LLM?

You still can: point an LLM at the output and let it write whatever prose you like; nothing here stops you.  But the generated code is **fully known**: the parameters, the API contract, and the streaming semantics are deterministic facts, so the *documentation* can be deterministic too.  That buys three things an LLM pass can't:

- **Reproducible.**  The same request on the same crcglot version produces the same comment, byte for byte.  Everyone who generates `crc32` gets the *identical* documentation: no drift, no "it phrased it differently this time," no diff churn between two runs.
- **Correct by construction, or wrong in exactly one place.**  The comment is rendered from the same source of truth as the code, so it can't hallucinate a parameter or misdescribe the API.  And if a description *is* wrong, it's wrong *uniformly*: caught once, fixed once in the generator, and the fix reaches every output everywhere.  Per-invocation LLM wrongness is the opposite: subtly different each time, and far harder to audit.
- **Free, offline, auditable.**  No API call, no token cost, no network; it runs in CI and on an air-gapped build.  A reviewer (the class-III-medical-device kind) audits the comment generator *once* and can then trust every file it emits.

Layer an LLM on top when you want richer prose.  The point is that the *baseline* everyone ships by default is deterministic, uniform, and reviewable.

## Provenance

Every file header carries a `Reproduce with crcglot` block: the crcglot version that produced the file, then the command that regenerates it.

```text
// Reproduce with crcglot <version>:
//     crcglot go crc32 --slice8 --comment=plain --naming=pascal symbol=crc32
```

The command spells out every choice, so it does not lean on defaults a later release might change: the variant crcglot actually emitted as its flag (`--small`, `--table` or `--slice8`, never the default `--fast`), the comment style and naming convention, and `name=` / `symbol=` when the request set them.  A custom polynomial appears as `--custom width=... poly=... init=... refin=... refout=... xorout=...`, plus `desc=` when you gave one.  The command prints the file to stdout, and it is one line so it pastes into a shell.  Run it with the same crcglot version and you get the same bytes; the version is there because generators do change between releases (a fixed reflection bug, a new variant).  A file that bundles several algorithms has one header: it lists the members and carries the command that regenerates the whole file, and each member's parameters, check value and streaming example sit in an ordinary comment above its functions.  The block is always on (no flag), and it costs nothing once the compiler discards comments.

C goes one step further and emits the same version and command as **linkable data**: a public `const crcglot_provenance_t <symbol>_provenance` with `.version` and `.command` strings that a program can read at runtime, e.g. firmware reporting exactly how its CRC code was generated over a diagnostic channel.  Because it is a public symbol it never trips `-Wunused-const-variable` under `-Werror`.  A linker with `--gc-sections` drops it when nothing references it, so it is free unless you use it; on a toolchain without section GC, define `CRCGLOT_NO_PROVENANCE` to omit it.

## Naming conventions

The generated public functions read like hand-written code in each target: Go and C# get `PascalCase` (`Crc16ModbusUpdate`), Java, TypeScript, and Zig get `camelCase` (`crc16ModbusUpdate`), and C, Lua, Python, Rust, Verilog, and VHDL get `snake_case` (`crc16_modbus_update`).  Those are the **defaults**, so a linter (`govet`, StyleCop, ESLint, …) won't flag the output.  Override with `--naming=<convention>`; each language offers only the conventions its ecosystem actually uses (C is a free-for-all, Python and Rust are snake-only):

| Language           | default  | `--naming` choices         |
| ------------------ | -------- | -------------------------- |
| C / C++ ⚙️          | `snake`  | `snake`, `camel`, `pascal` |
| C# #️⃣               | `pascal` | `pascal`, `camel`          |
| Go 🚦               | `pascal` | `pascal`, `camel`          |
| Java ☕             | `camel`  | `camel`, `pascal`          |
| TypeScript 🔷       | `camel`  | `camel`, `pascal`          |
| Zig ⚡              | `camel`  | `camel`, `snake`           |
| Lua 🌙              | `snake`  | `snake`, `camel`           |
| Rust 🦀             | `snake`  | `snake`                    |
| Python 🐍           | `snake`  | `snake`                    |
| Verilog 🔧 / VHDL 🔌 | `snake`  | `snake`                    |

```bash
crcglot go crc32 --naming camel          # crc32Update instead of Crc32Update
crcglot c crc32 --naming pascal          # Crc32Update; the CRC32_H guard stays SCREAMING_SNAKE
```

Only the public function/method names are re-cased; header guards, table symbols, package names, and class names keep their own fixed idiom.  An explicit `name=NAME` renames the CRC and is cased per language (so it follows `--naming`); `symbol=NAME` is the escape hatch, emitted verbatim and bypassing `--naming`.  As with `--comment`, `crcglot rust crc32 --naming=pascal` is rejected (Rust is snake-only); the matrix is derived from `LANGUAGES[code].naming`, nothing hardcodes it.  The same `{name, label, description}` records are served over MCP in `crcglot://languages.json` (each language's `naming` + `default_naming`).

## The embedded self-test

Every generated file ships its own `_self_test()`:

- **What it checks.**  Table-driven targets check four fixed inputs: the empty string, `"123456789"`, all 256 byte values, and a 1 KiB pseudo-random pattern, so the byte-table and the high-bit handling get exercised, not just the one short check string.  Verilog and VHDL are bitwise with no lookup table, so the two large (table-coverage) vectors are dropped there; they check the empty input and the check string.  Zig ships the four-vector self-test plus a native `test` declaration wrapping it, so `zig test <file>.zig` runs the check with no harness (test declarations are stripped from normal builds).
- **Nothing bulky lands in flash.**  The two large inputs are regenerated inside the self-test with a byte-at-a-time loop, so the embedded code carries no big array.
- **The expected values are not crcglot's own.**  A tool grading itself is not evidence, so they come from two independent implementations ([anycrc](https://pypi.org/project/anycrc/) and [crccheck](https://pypi.org/project/crccheck/)) that had to agree, anchored to reveng's published value at the check string. The two BACnet entries are not in reveng; tests tie them to published frames from the BACnet spec instead.  Both are dev-only tools; the shipped package stays zero-dependency.
- **Customs carry a weaker check.**  A non-catalogue polynomial has no independent reference, so its self-test compares against a single value crcglot computed itself: that still catches a toolchain mismatch, but cannot catch an error shared by the generator and the generated code.

**For every target except Python, call `_self_test()` once in your build environment**, wired into a unit test, a startup assertion, or your boot self-check.  crcglot's CI verifies the generator's output on its reference toolchain; only running `_self_test()` on yours confirms your compiler version, optimization flags, target endianness, and integer widths agree.  Python is the exception: its integers and byte handling behave the same on every interpreter, so there is no compiler, endianness or integer width to differ (the self-test still catches a later edit to the file).

### What it buys you beyond correctness

- **A boot-time integrity check.**  A table-driven CRC carries ~1 KiB of constants in flash, and a corrupted table entry produces silently wrong CRCs forever.  The all-bytes and 1 KiB vectors drive over a thousand lookups through the table, so calling `_self_test()` at startup doubles as a flash-corruption tripwire, not just a build-time sanity check.
- **A self-evidencing artifact.**  An auditor holding the generated file needs no access to crcglot, its CI, or the internet: the file states its claim ("this is CRC-16/CCITT-FALSE") and carries executable acceptance criteria for it, derived from references crcglot didn't compute.  Years later, when nobody remembers how the file was generated, it still checks itself.
- **Tamper-evidence for well-meaning edits.**  Any later hand-edit to the algorithm either keeps the self-test passing or visibly deletes the assertions; both are auditable events in a diff.  Silent drift becomes loud drift.
- **A cleaner story for regulated builds.**  First, the disclaimer that matters: crcglot is not certified software, and its output is not a drop-in certified component.  What it is: a generator that held itself to some of the same verification methods you would run when certifying real software, then hands you that evidence.  Certification frameworks ask whether your code generator is qualified; the standard alternative is independently verified *output*.  Vectors computed by two independent engines, anchored to a published catalogue, embedded as re-runnable assertions next to the implementation, are that evidence, attached to the artifact rather than the tool.  [certification.md](certification.md) lays the whole story out, including what crcglot deliberately does not claim.
