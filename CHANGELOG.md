# Changelog

## v0.34.0 — 2026-12-10

This release comes out of two independent review passes over crcglot's text, run on 2026-12-10: one over the docs, help, docstrings, MCP descriptions and error messages, and one over the comments inside generated code. Both reports and their resolutions are in docs/verification/. One finding reached computed values, `crc8-bacnet`, and several fixes change behavior; those are marked "(breaking)" below.

### Fixed: `crc8-bacnet` computes the BACnet MS/TP header CRC (breaking)

`crc8-bacnet` used polynomial 0x03 (x^8 + x + 1). The BACnet MS/TP header CRC is x^8 + x^7 + 1, polynomial 0x81. Both give 0x89 for "123456789", so the check value could not tell them apart, but the old entry gave the wrong CRC for real headers: 0x0E instead of 0x1C for the frame in RFC 8163 Appendix D. The entry now uses 0x81, and the tests pin the published RFC 8163 frame and the ASHRAE 135 Annex G.1 example. Every catalogue entry that reveng does not list must now carry a published vector or residue. If you generated code for `crc8-bacnet`, regenerate it; its results change for every input except the check string. `crc32-bacnet` was already right.

### Changed: generated comments

- Every streaming example now calls `update` in a loop over the message's chunks, and `update`'s own doc comment repeats the example, so it shows where an editor's hover looks. The examples are compiled and run with each language's toolchain in the test suite. Two of them did not build before: Rust's could not carry state through a loop, and VHDL's `init()` call is rejected by ghdl.
- The calling contract fits each target. Verilog's `update` takes one byte, VHDL says the leftmost 8 bits are the first message byte, and the C# and Java examples pass only the bytes read.
- The "Reproduce with crcglot" block is now the command that regenerates the file, for example `crcglot go crc32 --slice8 --comment=plain --naming=pascal`, and a bundle carries one command for the whole file.
- The origin line names each entry's real source: "parameters from the reveng CRC catalogue", or the specification for the two BACnet entries.
- Twelve catalogue descriptions were corrected against reveng's notes and the specs. `crc8` is the SMBus PEC, not the ATM HEC; the ATM HEC is `crc8-i-432-1`. CAN's CRC is 15 bits, so it is no longer cited as a 16-bit example in the MCP guidance.
- The self-test advice fits each target. Python's says the run is optional, and Lua, TypeScript, Verilog and VHDL name their runtime or simulator.
- Java and Lua note that a CRC-64 result reads as negative, since `long` and Lua's integer are signed, and name the unsigned formatting call.
- A custom CRC's header states its parameters once: `custom_algorithm()`'s default description is now "Custom CRC-*width*" instead of a second parameter list (breaking if you read `desc`).
- The file overview opens every file. In Rust, Lua, TypeScript and Zig it came after the lookup tables.
- godoc docs read as sentences ("Crc32Init returns ..."), and no generated file states a speed ratio.

### Changed: generated code works with its doc tools

- A bundle opens with one header that lists its members. Each member's header is an ordinary comment above its functions, so javadoc, doxygen and Python no longer keep one header or merge them all, and a Go bundle keeps every member's header.
- Files in the doxygen, docfx and javadoc styles build without warnings from those tools and from the C# compiler's documentation build. Generated Java classes now have a private constructor (breaking only if you called `new` on one).
- The Python `rest`, `numpy` and `google` module docstrings are valid reStructuredText, and numpy's Returns section names the type.
- The godoc header is the package doc and the rustdoc header is `//!` module documentation, so `go doc` and `cargo doc` show them. A `rustdoc`-style file therefore has to be its own module (`mod crc32;`); `include!` rejects `//!` lines. The default `plain` style works either way.
- Generated Go is gofmt-clean.
- The C provenance record is now `{ .version, .command }` (breaking for code that read its old per-field members).

### Changed: `reverse` reads both byte orders by default (breaking)

`reverse_packets()` and the MCP `crc_reverse` tool default `crc_byte_order` to `"both"`, as the CLI already did; pass `"big"` to keep the old search. `reverse` also no longer reports a CRC field narrower than the CRC: little-endian CRC-16 frames read with `"big"` used to come back as a 1-byte field. When a pinned byte order finds nothing and the other would, the note says so.

### Changed: an explicit variant comes out as asked, or is refused (breaking)

Asking for a variant the CRC's width or the language cannot have (for example `generate_c("crc5-usb", variant="table")`) used to produce bit-by-bit code labelled as the variant asked for. The Python API and MCP now refuse it, with the reason and the valid variants. On the CLI, `--table` and `--slice8` fall back to the fastest variant that applies and print a note saying why.

### Changed: errors name what you passed (breaking)

- `generate_<lang>("crc99")` and `LanguageInfo.generator` raise `UnknownAlgorithmError` instead of returning `None`.
- Inputs that were accepted without a word are refused: an unknown or non-boolean `custom_params` key (a misspelled `xor_out` used to give a confident wrong CRC), `compute(123)`, a `--custom` parameter on a catalogue request, non-hex `--hex` input to `detect`, and a `file=` or `name=` with a folder in it (it was dropped, and the file written to the current folder).
- Error messages name the parameter, echo the value and say how to fix it, in place of tracebacks and raw standard-library text. `variant_info`, `naming_info`, `format_info`, `trailer_info` and `style_info` raise `UnknownNameError` with a did-you-mean; it is still a `KeyError`.

### Fixed: the CLI

- `key=value` tokens may follow flags: `crcglot c crc32 --slice8 file=mycrc` works.
- `--help` names all eleven languages, the subcommands read "Generate C# source code", and the usage line names every variant flag and `name=`.
- `--hex` repeats on `detect`, `identify` and `verify`, as it does on `reverse`.

### Fixed: the MCP server

- Text arguments arrive as sent. The SDK used to parse JSON-looking text, so `crc_detect(packet_text='{"t":1234,"v":42,"crc":"1352"}')` failed, as did checksumming text that was itself JSON. The `mcp` extra now declares `pydantic>=2.12`, which this fix imports.
- `crcglot://variants.json` covers every catalogue width. docs/MCP.md describes both prompts and the `auto` variant default, and its smoke test runs.

### Changed: no speed figures

Throughput figures and speed ratios are gone from the README, the docs, the variant descriptions and the generated files, since results move with the processor, compiler, load and threading. The docs state the choice instead: slice-by-8 for speed, at the cost of the most memory; bit-by-bit for the smallest footprint, generally the slowest; table-driven in between. If speed matters, measure on your own hardware. BENCHMARKS.md keeps its table as a dated record of one run on one machine.

### Fixed: the docs

- Counts are derived where they are generated. The credits say reveng is the source of 111 of the 113 entries, and every page says eleven languages.
- Docstring examples and the `pycon` blocks in the README and docs/ run in the test suite, and each one that printed something other than what the page showed was corrected.
- The README's links are absolute, so they work in the PyPI description.

## v0.33.4 — 2026-12-09

This release reformats crcglot's own source; nothing changes in what crcglot does.  The generated code is the same too: EXAMPLES.md, regenerated for this release, differs from 0.33.3's only in the version stamp.

### For contributors: the source is formatted by ruff

The whole project, the Python examples in the Markdown docs included, is now formatted by `ruff format`, in one commit that holds nothing but formatter output.  GitHub's blame skips that commit because `.git-blame-ignore-revs` lists it, and two per-clone git aliases, `git fblame` and `git fdiff`, let you blame and diff across it locally; CLAUDE.md has the commands.  ruff and ty are now pinned exactly in the dev group, and a pre-commit hook in `.githooks/` refuses a commit that is unformatted or that either tool flags.  Enable it once per clone with `git config core.hooksPath .githooks`.

## v0.33.3 — 2026-12-09

This release puts v0.33.2's fix on PyPI.  v0.33.2 was tagged earlier today, but its macOS wheel job never started: GitHub has retired the `macos-14` runner it was pinned to, and the publish job waits for every wheel, so nothing was uploaded.  Everything in the v0.33.2 entry ships here, and nothing else changes for users.

### Fixed: the macOS wheel builds again

The wheel and test workflows now run their macOS jobs on `macos-15`.  The macOS wheels carry the same `macosx_11_0_arm64` tag as v0.33.1, so they still install on Apple Silicon Macs running macOS 11 or later.  A dispatched wheel build of this change was green on every platform before the tag was cut.

## v0.33.2 — 2026-12-09

A packaging fix: crcglot now installs on a machine that has no matching wheel and no C compiler.  Before, the install failed there.

### Fixed: installing without a C compiler

crcglot has always been able to run without its C accelerator: it switches to pure Python when `crcglot._c` will not import.  Installing it was another matter.  The sdist declared the extension required, so where no wheel matched and no C compiler was present, `pip install crcglot` stopped at the compile, and so did the install of any package that depends on crcglot.  That covers Intel Macs without the Xcode Command Line Tools (there is no macOS x86_64 wheel), 32-bit x86 Python on Linux or Windows (no `i686` or `win32` wheels), and any platform outside the wheel matrix.  Free-threaded 3.13 was the one exception; its sdist build was already optional.

The extension is now optional everywhere.  When the sdist cannot compile it, setuptools prints a warning and the install finishes with the pure-Python engine, which `crcglot.backend()` reports as `"python"`.  On Linux, building the sdist with the compiler disabled now installs and computes the CRC-16/XMODEM check value; before this fix the same build failed.  Platforms with a matching wheel see no change.  A published wheel still cannot ship without the accelerator, because each one must report `backend() == "c"` in its CI test before it is uploaded.

pip and uv cache the wheel they build, so a machine that gets a compiler later keeps the pure-Python engine until crcglot is reinstalled with the cache bypassed:

```bash
pip install --no-cache-dir --force-reinstall crcglot
```

## v0.33.1 — 2026-10-20

The first build of the 0.33 line to reach PyPI.  v0.33.0 was tagged earlier today; its Windows and macOS wheels built and passed their in-wheel tests, but both Linux wheel jobs failed in cibuildwheel's post-repair `abi3audit --strict` on the new `cp315-abi3.abi3t` wheel, so the publish job never ran and nothing was uploaded.  Everything in the v0.33.0 entry ships here, plus the one fix below.

### Fixed: the abi3t wheel passes its audit on Linux

abi3audit 0.0.26 predates PEP 793.  On ELF wheels it inspects exported symbols as well as imports, so it reported the module's own `PyModExport__c` entry point as a symbol outside the stable ABI; the Windows and macOS wheels of the same source passed because only imports are inspected there, and the `cp311-abi3` wheels audit clean everywhere.  The audit stays on: for the `cp315t` builds cibuildwheel now runs `scripts/abi3t_audit.py`, which invokes the same `abi3audit --strict --report` and passes only when every reported violation is that one export, failing on any other symbol or any version mismatch as before.  A dispatched wheel build on the fix was green on every platform, including the new job that installs the abi3t wheel into a GIL 3.15.  The wrapper goes away once abi3audit learns PEP 793.

## v0.33.0 — 2026-10-20

This release is about free-threaded CPython.  crcglot now installs there with the C accelerator, on 3.14t and 3.15t from wheels and on 3.13t from the sdist, and a new `backend()` reports which engine a process got.  GIL users get the same single abi3 wheel as before, rebuilt from the same source; the one behavioral change there is the extension's multi-phase module init.  Python 3.15 joins the test matrix and the classifiers.

### Added: free-threaded CPython, accelerator included

Until now crcglot could not be installed on a free-threaded interpreter at all.  uv and pip reject an `abi3` wheel for a free-threaded build, the sdist's C compile then failed, and the extension was not declared optional, so the install failed even though the package runs without it.  This release ships three wheels per platform instead of one, all from the same `_c.c`:

| Wheel | Serves |
| --- | --- |
| `cp311-abi3` | GIL builds, 3.11 and later, as before |
| `cp315-abi3.abi3t` | 3.15 and later, GIL and free-threaded alike (PEP 803) |
| `cp314-cp314t` | free-threaded 3.14, which has no stable ABI |

The extension declares itself GIL-free (`Py_mod_gil`), so a free-threaded interpreter keeps the GIL off after `import crcglot`, and independent calls and `CrcStream` objects run in parallel.  A single stream stays single-owner, like a hashlib object.  Free-threaded 3.13 gets no wheel, since cibuildwheel 4 has no identifier for it; its sdist build compiles the extension when a C compiler is present and falls back to pure Python when not.

Two things changed inside the extension to make this possible, neither visible from Python: the `CrcStream` instance no longer embeds the object header (PEP 697 relative layout, which the free-threaded stable ABI requires because `PyObject` is opaque there), and the module uses multi-phase init with a second entry point, `PyModExport__c` (PEP 793), for the `abi3t` build.  The compile mode is chosen per interpreter by a new `setup.py`; the rest of the packaging stays in `pyproject.toml`.

For contributors: the test matrix gained free-threaded 3.14 and 3.15 on Linux and free-threaded 3.15 on Windows and macOS.  The wheel workflow builds and tests the two new wheels, and it also installs the `abi3t` wheel into a GIL 3.15, the half of PEP 803 that cibuildwheel's own test does not reach.  The `mcp` test dependency moved into its own `mcp-dev` group, installed by default, because `pywin32`, which `mcp` needs on Windows, ships no free-threaded wheels.  The same fact is the one gap for users: on a free-threaded Windows interpreter the `[mcp]` extra cannot be installed; the resolver says so up front, and `crcglot-mcp` started without the SDK on such a build now explains it and points at a GIL build.

### Added: `crcglot.backend()`

The C-or-Python fallback has always been silent, on purpose: a slow answer is still a correct one.  That left no supported way to find out which engine a process got.  `backend()` returns `"c"` or `"python"`, so a deployment can assert the accelerator once at startup.  The in-wheel test now does the same before running anything else, so a wheel whose extension fails to load can no longer pass as a skip.

### Added: Python 3.15 in the test matrix and the classifiers

CPython 3.15.0 is final.  The fast-suite matrices in `tests.yml` and the release gate in `wheels.yml` now run on it, the Windows and macOS jobs moved their one pinned interpreter from 3.14 to 3.15, and the package carries the `Programming Language :: Python :: 3.15` classifier.  No code changed.  On the Windows reference box the full suite, every target toolchain included, passed on 3.15.0: 9530 passed, 0 skipped, with the C accelerator loaded in-process (it did not fall back to pure Python).  The wheel build stays as it is on purpose.  The single `cp311-abi3` wheel already covers 3.15, which the 3.15.0rc2 run in `DECISIONS.md` found, and a cp315 wheel would only compete with it.

Nothing changed at the low end either.  crcglot has required Python 3.11 or newer since its first commit, and the abi3 wheel is built against the 3.11 stable ABI, so there was no 3.10 support to retire.

## v0.32.1 — 2026-10-17

The first build of the 0.32 line to reach PyPI.  v0.32.0 was tagged earlier today; its wheels built and passed their in-wheel tests, but the release gate failed on the MCP tests described below, so nothing was uploaded.  Everything in the v0.32.0 entry ships here, plus one fix.

### Fixed: MCP tool errors reach the model again under mcp 2.1 and later

Since mcp 2.1.0 the SDK answers any exception other than its own `ToolError` with a bare `Error executing tool <name>` and keeps the detail in the server log.  crcglot's tools raised their errors straight through, so every input error written for the caller (the value echoed, the valid options, a suggestion) had stopped reaching the model on any current SDK: a client asking `crc_info` about a misspelled algorithm saw only that the tool failed.  The `crcglot[mcp]` extra allows `mcp>=2,<3` and the project's lockfile is not committed, so a fresh install resolved 2.3.0 while the development box still had 2.0.0, which wrapped every exception together with its message.  That is how the suite passed locally and failed in CI.

The server now re-raises crcglot's input errors (`CrcglotError`, `ValueError` and `TypeError` at the tool boundary) as `ToolError` with the original message, so the call comes back flagged as an error with the text in its content, which is what the SDK does for failures a tool anticipates.  Anything else is a crash and keeps the SDK's handling.  Checked under mcp 2.3.0 and 2.0.0.  A new test pins the exception type, because the existing tests only matched the text and would pass on 2.0 either way.

## v0.32.0 — 2026-10-17

This release is about startup cost.  Reading `LANGUAGES` or `VERBS` used to import all eleven code generators and every comment renderer, so a frontend that described crcglot's targets at startup paid for code it never ran, and `crcglot.__version__` went through `importlib.metadata`, a scan of every installed distribution that every generated file triggered.  Both are fixed.  No call returns anything different; the fast suite gained tests that hold the new import boundaries in place.

### Changed: the registries no longer import the generators

`targets.py` imported each `crcglot.lang.*` module at the top to bind its functions into `LanguageInfo`, and each of those modules imports `crcglot.comments`, which imports every renderer.  So the first read of `LANGUAGES` loaded 28 modules, and `VERBS`, `call_verb`, the CLI parser and the MCP server all build on `LANGUAGES`.  A `LanguageInfo` now carries the dotted path of its generator module, and `generator` / `generator_from_entry` / `combiner` are cached properties that import that one module on first read.  `LANGUAGES["c"].generator is crcglot.generate_c` still holds, and reading it leaves Rust cold.

`compute()`, `encode()` and `verify()` on bytes stop loading the detection layer too.  `_encode.py` had imported it at module level for two `isinstance` checks and the text branch of `verify()`; those imports moved inside the functions.

Measured in a fresh process, Python 3.14.2 on Windows, median of 21 runs, in a host that had already imported `typing`, `dataclasses`, `re` and `json`, which is what an application looks like.  The module count is the crcglot modules in `sys.modules` afterwards; on that machine each module file costs about 0.7 ms to open, so the count is most of the story:

| Path | v0.31.0 | v0.32.0 |
| --- | ---: | ---: |
| `LANGUAGES` | 35 ms, 33 modules | 13 ms, 7 modules |
| `VERBS` | 39 ms, 34 | 33 ms, 21 |
| `call_verb` (bound, not called) | 65 ms, 43 | 59 ms, 31 |
| `import crcglot.cli` | 47 ms, 39 | 44 ms, 27 |
| `compute()` on bytes | 14 ms, 8 | 10 ms, 6 |

In a bare interpreter the same paths go from 56 to 36 ms (`LANGUAGES`) and 96 to 58 ms (`VERBS`).  `VERBS` still loads `crcglot.comments` (12 modules, about 9 ms) to list the comment styles; making that registry cheap is a separate change.

One shape change if you construct a `LanguageInfo` yourself or introspect its fields: the constructor takes `module=` instead of the three callables, and `dataclasses.fields(LanguageInfo)` no longer lists them.  Attribute reads are unchanged, and nothing outside `targets.py` constructed one.

### Changed: the version is written once, in `_version.py`

`crcglot.__version__` resolved through `importlib.metadata`, which walks every `dist-info` in `site-packages`: 62 ms in the host above, 170 ms in a bare interpreter, and more with a fuller `site-packages`.  Every generated file read it for the provenance block, so `generate_c("crc16-modbus")` took 80 ms of which the version lookup was most, and `crcglot version` paid it too.  The version now lives in `src/crcglot/_version.py`; `pyproject.toml` declares it dynamic and points setuptools at the attribute, which it reads statically, so the sdist, the wheels and the package carry the same string from one line.  `__version__` now costs 10 ms including `import crcglot`, and `generate_c()` 33 ms.

For contributors: `release_prep.py` bumps `_version.py`, and `[tool.uv] cache-keys` lists it so uv rebuilds the editable install on a bump.  The test that compares `crcglot.__version__` with `importlib.metadata.version("crcglot")` used to compare the metadata with itself; it now guards drift between the stamp and the installed package.

### Fixed: the custom polynomial example in docs/api.md

It passed `table=True` to `generator_from_entry`, a kwarg that went away in v0.23; the example now reads `variant="table"`.

### Other

- CI builds wheels with cibuildwheel 4.2.0, off the deprecated Node 20 actions.
- `tests/goldens/verbs_manifest.json` pins the verb manifest (every verb's params, choices, defaults and help) so a change to how it is built cannot move what it says; each import boundary above has a test in `tests/test_lazy_init.py` that runs in a fresh subprocess.
- `DECISIONS.md` records the Python 3.15.0rc2 readiness run (the abi3 wheel loaded and matched all 113 check values; 3.15 does not join the wheel matrix) and the silent-fallback finding behind it, and the reasoning behind this release's import changes.

## v0.31.0 — 2026-08-14

Frames captured off a serial link no longer defeat CRC identification.  A line-oriented transport appends its delimiter after the CRC field, which moved the field `detect()` and `reverse_packets()` look for, so both returned nothing on frames that were otherwise ordinary and printed advice that pointed away from the cause.

`crc_detect` also takes several packets now.  A single frame frequently fits more than one catalogue algorithm, and which one got reported was arbitrary: six Modbus frames identify as `crc16-modbus`, but any one of them alone also fits `crc6-cdma2000-a`.

The generated-code gallery was rebuilt in the same release, and two of the commands it printed turned out not to reproduce their own blocks.

### Fixed: a delimiter after the CRC no longer defeats detection

A frame captured off a line-oriented transport keeps the transport's delimiter, and those bytes land after the CRC field. That moved the field `detect()` and `reverse_packets()` were looking for, so both came back empty on frames that were otherwise perfectly ordinary, in every input mode and for either byte order. Worse than the miss was the advice: the failure said "supply more varied frames" and "specify crc_bytes / crc_byte_order", which sends a caller hunting for more captures when the real problem is two bytes of line ending. That is a bad outcome for a person and a worse one for an agent, which will act on the note.

Frames are now tried exactly as given first, and only if that finds nothing is a trailing delimiter reconsidered. The ordering matters for correctness, not just speed: frames-as-given *is* the hypothesis that a delimiter sits inside the CRC's span, which is how the `STX payload ETX BCC` framings work, and that reading has to keep winning. Those already worked and still do.

A candidate delimiter has to be in the new `TERMINATORS` registry **and** end every frame, and there have to be at least three frames. Both limits buy accuracy rather than speed. Every extra candidate is another hypothesis, and the catalogue's narrow entries are cheap to match by accident: a 3-bit CRC fits random data one time in eight, so the expected count of spurious catalogue hits is already around 0.66 at a single frame before any delimiter is considered, and about 4 with them. At three frames it is roughly 0.03. Requiring the delimiter to end *every* frame does the rest, and it also removes any need for a length cap, since the CRC field differs frame to frame and a shared suffix therefore cannot reach back past it into the message.

When a delimiter is set aside it is reported rather than silently dropped: `padding.trail` on the match, and named in `reverse`'s note. The caller needs that layout to build the other end of the protocol. Below three frames, a note says which delimiter was seen and how many more frames, **with different payloads**, would let it be tested. In a live-link workflow that is an instruction the caller can execute, unlike a confidence caveat.

`TERMINATORS` / `TerminatorInfo` / `terminator_info()` follow the same record-plus-lookup shape as `TRAILERS` and `FORMATS`, so a consumer reads the vocabulary instead of keeping its own copy. Seeded with LF, CR, CRLF, NUL, ETX and EOT.

Leading junk is deliberately not handled. A shared prefix is often real payload, an address or a function code, so stripping it would fail plausibly rather than obviously.

### Fixed: `crc_detect` takes several packets

`detect()` has always intersected its result across packets, and the CLI has always accepted several. The MCP tool took one, which meant the surface an agent reaches for could not use the engine's main defence against a coincidence. A single frame is frequently ambiguous: six Modbus frames identify as `crc16-modbus`, but any one of them on its own also fits `crc6-cdma2000-a`, and that is what the tool returned, with nothing to indicate the answer was arbitrary.

`crc_detect` now accepts `packets` plus `packet_format`, the same names and semantics `crc_reverse` and `crc_identify_trailer` already use, so a frame set gathered for one passes to the other unchanged. The singular forms still work. This also makes the delimiter handling above reachable from `crc_detect`, which a single packet could never have used: three frames is the floor.

### Fixed: `reverse_packets()` accepts the frame shapes `detect()` accepts

A whole frame as a hex string detected fine but raised `ValueError` from `reverse_packets()`, which demanded `"data <sep> hexcrc"`. Reverse is exactly where a caller lands when detect finds nothing, so the one input shape that works for the first step threw an exception on the second. Both readings are now tried, text first so nothing that already resolved resolves differently.

### Fixed: the format record no longer claims a shape the packets did not share

`TextFormat` and `HexFormat` reported the first packet's `separator` and `prefix` as though they described every packet. Feeding `detect()` frames that differ (a space on some, a tab on others) still matched, and the record named one of them, so `encode_match()` would rebuild frames in a shape half the input never had.

The match still stands, but a new `mixed` field names the fields that varied, and `encode_match()` raises `MixedFormatError` rather than invent a frame. `uppercase` is excluded from the comparison on purpose: it is inferred from the digits present, so a CRC value of `0x1234` is indistinguishable from a lower-case producer while `0xAB12` from the same producer reads as upper-case, and comparing it would flag nearly every real capture.

### Changed: the EXAMPLES.md gallery is three tours instead of a grid

The gallery used to cross language against variant and render every cell for `crc32`: 27 blocks, plus 18 more crossing language against comment style. Most of that repeated itself. Seeing the same algorithm table-driven in eleven languages answers the language question eleven times and the variant question once, and Doxygen appeared three times in three languages saying nothing the first block did not.

It is now three sections, each varying one thing:

- **Every language**, one block per target, same algorithm and no flags.
- **Implementation variants**, `--small` / `--table` / `--slice8` in one language.
- **Documentation styles**, one block per style in a language that uses it. Which language that is gets derived rather than tabulated, so a target that gains a style needs no script edit.

24 blocks instead of 45, and the file drops from 415 KB to 171 KB.

The showcase algorithm is now `crc16-ibm-sdlc` (IBM SDLC / ISO HDLC / X.25 FCS) rather than `crc32`. Matching a 16-bit CRC that some existing wire format already fixed is the case crcglot is for; `crc32` is the one algorithm crcglot's own advisory tells you not to generate, since every target's standard library has it and runs it roughly 30x faster on CPU CRC instructions. Its `init` and `xorout` are both `0xFFFF`, so the emitted `finalize` shows real work instead of `return state`. The variant tour keeps a 32-bit algorithm (`crc32-bzip2`) because slice-by-8 exists only at width 32 and 64.

### Fixed: the commands printed in EXAMPLES.md now reproduce their blocks

Two of them did not, and both were invisible because nothing checked.

Bit-by-bit blocks were labelled `crcglot c crc32` with no flag. No flag means `--fast`, so that command emits slice-by-8; reproducing the block needs `--small`. Every bitwise cell in the gallery, and every comment-style cell, carried a command that produced different code than the block above it.

The script also called `LanguageInfo.generator` directly instead of `generate_files()`, the front door the CLI uses. That path skips crcglot's file and class naming, so the Java blocks showed `public final class CrcGlot` while the command shown produces `public final class Crc16IbmSdlc`. Blocks now render through `generate_files()` and show the real filename crcglot picks for each file.

All 24 blocks were re-checked against the output of their own printed command.

### Added

`BinaryFormat` (a `padding` record carrying a binary frame's trailing delimiter), `TERMINATORS` / `TerminatorInfo` / `terminator_info()`, `MixedFormatError`, `UnknownTerminatorError`, and the `trail` / `mixed` fields on `TextFormat` and `HexFormat`.

One of those is worth a look before upgrading if you consume `DetectMatch` directly. `padding` can now be a `BinaryFormat`, a fourth type alongside `TextFormat`, `HexFormat`, `FormatMatch`, and `None`. Code that exhaustively `isinstance`-checks the previous set will hit an unhandled case on a frame whose CRC is followed by a delimiter. `DetectMatch.form` still reports `"binary"` for it, so anything keyed on `form` rather than on the padding type is unaffected. Everything else here is strictly additive.

## v0.30.0 — 2026-08-13

The MCP server moves to **mcp 2.0**, which is a breaking change to the `crcglot[mcp]` extra and the reason for the version bump. Its tool schemas are now synthesized from the verb manifest instead of hand-written, so the wire surface cannot drift from `crcglot.VERBS`. Property-based tests join the suite on the two axes that are genuinely infinite, and one of them found a real round-trip bug on its first run.

### Changed: `crcglot[mcp]` requires mcp 2.x (breaking)

mcp 2.0 removed the `FastMCP` class the server was written against (it moved to a separate `fastmcp` package), so a fresh install that resolved mcp 2.0 got a `crcglot-mcp` that crashed on startup. v0.29.0 pinned `<2` as a stopgap; this release ports to 2.0's `MCPServer` and requires `mcp>=2,<3`.

**If your environment cannot take mcp 2.x, pin `crcglot<0.30`** — 0.29.x remains the mcp 1.x line.

Nothing changes for an agent connecting to the server. All twelve tool schemas are byte-identical to what 1.x shipped, verified field-for-field against a snapshot captured from the last 1.x build before the port began (`tests/goldens/mcp_wire.json`), and the server still accepts an older protocol revision rather than forcing its own. What does change is the Python import surface of `crcglot.mcp.server`: `build_server()` returns an `MCPServer`, and the module-level `LANG_ENUM` / `VARIANT_ENUM` / ... aliases are gone. Those were undocumented internals.

The twelve tool wrappers went with them. Each tool's callable is now built from its `VerbSpec` at server construction (`crcglot/mcp/_synth.py`), so a new verb or a new enum value reaches the MCP wire with no server edit, the same way the CLI has always worked. `server.py` went from 672 lines to 362.

### Added: property-based tests on the infinite axes

Two invariants are now searched rather than sampled, using Hypothesis (a dev-only dependency; the runtime core stays zero-dependency):

- **`reverse()` is never confidently wrong.** The recovered model must predict held-out data or report no model. The search reaches boundary values a uniform random sweep effectively never draws, such as a polynomial whose generator factors as `(x+1)**w`, giving maximal `(init, xorout)` ambiguity.
- **Chunking invariance.** Any segmentation of any message digests to the one-shot CRC, including mid-stream empty chunks, on both engine backends.

Scoping is deliberate: countable axes stay exhaustively enumerated. A third candidate was rejected on that rule and became a parametrized cross-product instead, which is what found the bug below. CI runs a derandomized profile so a release gate means the same thing on every run. See `docs/verification/index.md` and `DECISIONS.md`.

### Fixed

- **`detect` inferred hex-digit case from the `0x` prefix.** A packet written with a `0X` prefix and lowercase digits round-tripped back with uppercase digits: `0X...cbf43926` became `0X...CBF43926`. The prefix's own case is already carried separately, so it now breaks the tie only for an all-digits packet that carries no case evidence of its own. Found by enumerating the full formatting cross-product, which the seven hand-picked cases it replaced had missed because the only `0X` case among them also used uppercase digits.
- **The release gate accepted skipped tests.** `release_prep.py` parsed the passed count and never looked at skips, so it could report "full suite green" while an entire target sat out for want of a toolchain on PATH. It now aborts on any non-zero skip count, matching the gate the CI execution tier has had since v0.29.0.

### Changed: the test suite no longer hunts for toolchains

`tests/conftest.py` used to append a hardcoded list of Windows install directories to PATH so a freshly installed tool would be found without restarting the shell. Every one of the eleven toolchains resolves from a normal PATH, so the list is gone along with its helpers. It was a maintenance tax (each new target meant another entry) and it masked a stale shell rather than surfacing it. A newly installed tool is invisible to an already-open shell; restart it, and until then that target's tests skip, which is now a release-blocking condition rather than a silent one.

The msys2 ordering fix stays: it corrects a DLL-load order that PATH alone cannot express.

## v0.29.0 — 2026-08-13

Two new target languages (Zig and Lua, bringing the count to eleven), and the execution tier now runs in CI: every push compiles and runs the whole catalogue through every target toolchain on Linux, closing the gap where that verification lived only on the maintainer's machine.  The new CI job caught a live packaging bug in its first run.

### Added: Zig target

`crcglot zig crc32` emits a `.zig` file of `pub fn`s (camelCase by default, per the Zig style guide; `--naming snake` available) with all three variants.  The emitted code imports nothing, not even `std`, which keeps it clear of Zig's fastest-moving API surface and makes the functions pure, so they also run at `comptime`.  Every file ships the runtime-callable `SelfTest()` plus a Zig-native `test` declaration: `zig test <file>.zig` verifies the module with no harness, and normal builds strip it.  In the regenerated benchmark gallery Zig's slice-by-8 is the fastest software cell (~1.78 GB/s at both buffer sizes on the reference box).

Zig was a target once before (removed in v0.7.0 when a toolchain upgrade broke tests).  Before readmitting it, all twelve v0.6.0-era generated samples were compiled and self-tested unmodified on Zig 0.16: the generated subset uses two builtins and no imports, and sits on the part of the language that has not moved.

### Added: Lua target

`crcglot lua crc32` emits a standard `local M = {} ... return M` module for `dofile`/`require`, with `bitwise` and `table` variants (slice-by-8 is excluded for the same measured reason as Python: interpreter overhead absorbs the win).  Snake_case by default, camelCase available.  The audience is protocol tooling: Wireshark dissectors, OpenWRT, embedded interpreters, places where Lua has no stdlib CRC and a dependency is not an option.

Scoped to **Lua 5.3+**, and the generated header says so: 5.1 / 5.2 / LuaJIT have no bitwise operators, and their doubles cannot represent a CRC-64.

### Added: CI execution tier

A new `exec.yml` workflow runs the full suite, including every generated-code execution batch, on `ubuntu-latest` for every push and PR, with a gate that fails the build on any skipped test so a missing toolchain can never pass silently.  Previously the execution tier ran only on the maintainer's Windows box, and two doc sentences wrongly said otherwise; the docs now describe exactly what runs where.  The maiden run caught the mcp 2.0 break below in its first 104 seconds.

### Fixed

- **`crcglot[mcp]` now pins `mcp>=1.2,<2`.**  mcp 2.0 removed `FastMCP` (split out to the separate `fastmcp` package), so a fresh install whose resolver picked 2.0 got a `crcglot-mcp` that crashed on startup.  Porting to the 2.0 API is future work.
- The benchmark harness had been unable to reproduce the committed BENCHMARKS.md since June: three call-site breaks from API changes (the C# role-only method rename, Go's PascalCase default, the `Crc` value-object signature).  All repaired; the regenerated gallery covers all eleven languages with zero skipped cells.
- The release scripts now decode captured subprocess output as UTF-8 on Windows (a commit subject containing an emoji previously killed the CHANGELOG step).

### Changed

- C#'s emoji is now the keycap number sign (previously a blue diamond, near-indistinguishable from TypeScript's at terminal size).  The ten `LanguageInfo.emoji` declarations share one style: escape as the value, rendered glyph in the comment, with a fast test pinning comment to value.
- The ruff rule set is pinned in `pyproject.toml` to the classic defaults the gate has always effectively enforced, so upstream default changes no longer move the quality bar un-reviewed.

## v0.28.0 — 2026-07-07

One addition: `crcglot.call_verb`, the execution half of the 0.27.0 verb manifest, so a frontend that renders typed tools from `VERBS` can also run them through crcglot without writing per-verb handler code.

### Added: `call_verb`, the manifest's uniform invoker

`call_verb(name, **params)` invokes any verb by its `VERBS` name using the manifest's parameter names (`packet_hex`, `crc_byte_order`, `custom_params`, ...) and returns the JSON-ready dict the spec's `result_fields` describe.  It runs the exact implementation crcglot's MCP tools wrap: the twelve tool bodies moved into a core, SDK-free module and the MCP tools became one-line delegations, so the two surfaces cannot diverge (an equivalence test holds every tool's output dict-equal to `call_verb`'s).  A frontend's whole loop is now: render the tool declaration from the `VerbSpec`, call `call_verb` in the handler, return the dict.

Errors follow the house rules: an unknown verb raises `UnknownVerbError` with a did-you-mean (passing the `crc_`-prefixed MCP tool name gets an explicit use-the-verb-name hint); an unknown parameter raises the new `UnknownParamError` (a `TypeError`, Python's convention for an unexpected keyword) naming the close match and the verb's valid parameters; unknown algorithms point at `crcglot.ALGORITHMS` on this surface rather than the MCP `crc_list` tool.  The native dataclass API (`crcglot.detect()`, `reverse_packets()`, ...) is unchanged and remains the right surface for typed results.

## v0.27.0 — 2026-07-06

Two headline items: a new public **verb manifest** (`crcglot.VERBS`) so front-ends render typed crcglot tools from crcglot's own metadata, and the verification story restated as an explicit **ten-category matrix**, with new tests filling the four categories that were only partial.  The README and docs also lost about half their words: one home per fact, links everywhere else, real CLI output in every transcript.

### Added: the verb manifest (`crcglot.VERBS`)

Every crcglot verb (detect, reverse, generate, ...) is now described as plain data: a frozen `VerbSpec` per verb carrying a summary, the guidance prose, `ParamSpec` parameters (type, required, default, one-line help, described choices), mutual-exclusion groups, result fields, and the verb's name on each surface (MCP tool / CLI command / Python API).  A frontend that wraps crcglot renders typed tools from it instead of hand-rolling parameter metadata that drifts.  Choices for language / variant / naming / comment style derive from the existing registries; the four wire-level enums that had no registry (endian, match, crc_byte_order, packet_format) now have their single home here.  `verb_info("detct")` raises `UnknownVerbError` with a did-you-mean; everything JSON-serializes via `dataclasses.asdict`; the same data is served over MCP as the new `crcglot://verbs.json` resource.  Details in `docs/api.md`.

crcglot's own MCP server now renders its tool descriptions from the manifest, which also adds per-parameter documentation (help, choices, defaults) the MCP surface never had, and a drift test pins every live tool schema (parameter names, required set, enums, defaults) to the manifest, so the two cannot diverge silently.

### Added: the verification matrix, stated and fully satisfied

The suite is now organized as ten explicit categories of evidence (reference vectors, extended vectors, random vectors, cross-language equivalence, streaming, segmentation, byte-at-a-time, toolchain execution, parameter edge cases, adversarial review), summarized in the README with the full category-to-test mapping in `docs/verification/index.md`.  Four categories gained the tests they were missing:

- **Random vectors**: every catalogue algorithm on seeded random inputs, computed live at test time by two independent engines (anycrc + crccheck) that must agree before crcglot is graded.
- **Segmentation and byte-at-a-time**: every split position of two messages and the one-byte-per-update feed, across the whole catalogue on both engine backends; every software batch driver also verifies the byte-at-a-time feed through its real toolchain.
- **Parameter edge cases**: asymmetric reflection (`refin != refout`, both orders) now has independent-truth checks and compiled execution in all six software languages.  crc12-umts turned out to be the catalogue's one asymmetric entry; a test docstring claiming no catalogue asymmetry existed was corrected.

Full suite: 8,613 passed, 0 skipped, 95% coverage.  `docs/verification/index.md` also now opens with the development model the matrix serves: review by evidence, not by reading, with each adversarial finding traceable to its fix commit and regression test.

### Changed: README and docs diet

The README dropped from roughly 3,800 to 1,900 words.  Verification detail, the embedded self-test story, and the MCP chat transcript moved to the docs pages that own them; repeated facts (vector provenance, the Reproduce-with block, bundle rules, runtime dispatch) now have one canonical home each with links elsewhere; quick-start and CLI transcripts show real command output; and prose retired "prove"/"proof" for anything tests establish, since a finite test set over an infinite input space yields evidence, not proof.  The per-version test-count badges now state a floor ("6,000+") that stays true between releases and only ratchets up.

### Fixed: stale facts the docs pass caught

The MCP docs claimed "seven tools" (there are twelve), omitted Java from `crc_generate`'s language list, and said the provenance record carries no tool version (it has carried one since 0.26); the server's own instructions were missing Java too, and the `crc_generate` prose counted "the other 68 catalogue algorithms".  `docs/cli.md` had an unclosed code fence swallowing two paragraphs and a truncated `detect` output.  All corrected, and every output shown in the docs is now the real one.

## v0.26.0 — 2026-07-02

The self-test vectors are now public data on all three surfaces, and a second adversarial verification pass (run by Claude Fable 5, recorded in `docs/verification/2026-07-02-fable.md`) re-verified every core claim against a fresh oracle and turned up seven boundary and accuracy findings, all fixed in this release.  None of them affected a computed CRC value on documented inputs.  A v0.25.1 was prepared but never published; its width-validation fix ships here.

### Added: the self-test vectors are public, typed data

`self_test_vectors("crc32")` returns the four independently-generated reference CRCs (the empty message, `"123456789"`, all 256 byte values, a 1 KiB pattern) as a typed record, and `SELF_TEST_INPUTS` gives the exact input bytes, so you can grade any CRC implementation against known-good answers instead of trusting it.  The same data is on the CLI (`crcglot vectors crc32`, with `--json` carrying input hex for a runnable check) and MCP (`crc_self_test_vectors`).  The values come from two independent engines that had to agree (anycrc + crccheck), with the check value anchored to reveng.  A custom polynomial has no independent goldens, so the Python API returns `None` for one.

### Added: an actionable error when the `[mcp]` extra is missing

Running `crcglot-mcp` without the MCP SDK now exits with the install instructions (`pip install 'crcglot[mcp]'`, or `uvx --from 'crcglot[mcp]' crcglot-mcp`) instead of a bare `ModuleNotFoundError`.  `import crcglot.mcp` stays importable without the extra, and a genuine break inside crcglot's own server module still surfaces as the real error rather than being mistaken for the missing extra.

### Fixed: parameter validation covers every door (breaking)

`Crc` now validates at construction: the width must be 1..64 (above 64 used to return a wrong value silently; below 1 leaked a raw "negative shift count"), and `poly` / `init` / `xorout` must fit the width (a negative or above-width value used to be silently masked into a CRC no real algorithm has; `custom_algorithm(poly=-1)` happily produced a check value and rendered `poly=0x-1` in its description).  `CrcStream`'s raw keyword constructor applies the same checks; `CrcStream(width=65, ...)` used to compute a 65-bit CRC silently.  Breaking: code that relied on the silent masking now gets a `ValueError` naming the field, the valid range, and the offending value.

### Fixed: the CLI generates custom CRCs at every width the library supports

`crcglot c --custom width=5 poly=0x05 ...` works now.  The CLI rejected sub-byte and non-byte custom widths ("must be 8, 16, 32, or 64") that the Python API and MCP `custom_params` generated fine.  It accepts the full 1..64 range and reports the same messages as the Python API.

### Fixed: exotic memory views behave identically on every engine

A contiguous memory view with non-byte items (for example over an `array("H", ...)`) is re-cast to its raw bytes on every path; the pure-Python engine used to iterate the 16-bit items as if they were bytes and return a silently wrong value, while the C engine hashed the raw buffer.  A non-contiguous view is rejected with one clear `ValueError` everywhere; it used to raise a raw `BufferError` with the C extension installed but be silently accepted without it.

### Fixed: custom-polynomial comments no longer overclaim

Generated files for a custom polynomial used to open "Generated by crcglot from `reveng/<symbol>` -- a verified reference implementation" and document the self-test as checking "independent reference CRCs", neither of which is true for a non-catalogue custom.  The header now reads "from custom parameters (not a reveng catalogue entry)", and the self-test doc states that the single check value is computed by crcglot itself, what that still catches (a compiler / endianness / width mismatch), and what it cannot (an error shared by the generator and the generated code).  A custom whose parameters coincide with a catalogue entry keeps the independent wording, which is true for it: parameter resolution hands it the four catalogue goldens.

### Changed: friendlier errors at two more boundaries

- `reverse()` handed raw packet bytes (the CRC still attached) names the expected `(message, crc)` pair shape and points at `reverse_packets()`, instead of leaking `too many values to unpack`.
- `generate_files` given an `AlgorithmInfo` where a name belongs points at `custom=`; a wrong-typed `custom` echoes the offending type.

### Docs: verification reports have a permanent home

Adversarial verification passes now live in `docs/verification/`, one dated file per pass (`YYYY-MM-DD-<reviewer>.md`) with a series index.  Two passes are on record: the 2026-06-18 external check (including its 0.25.0 re-run) and the 2026-07-02 Fable pass this release closes out, which re-verified the catalogue, all three engines, a 40,000-case fuzz extended to sub-byte widths, streaming chunk invariants, and execution of generated code in all nine languages against a from-scratch oracle.

### Internal

CI now runs the fast suite on Windows and macOS as well as Linux, the build tooling prefers uv over pip/pipx, and local gate scripts (`scripts/check.ps1`, `scripts/wsl_test.sh`) were added for pre-push checks on the dev box.

## v0.25.0 — 2026-06-19

A pass over error messages: when crcglot rejects something, the message now tells you how to recover instead of leaving you to read the docs.  `reverse_packets` gains a more natural input shape, and the PyPI publish is now gated on the test suite.

### Added: a catchable error hierarchy, and "did you mean" for algorithm names

Every error crcglot raises on purpose now derives from `crcglot.CrcglotError`, so you can `except CrcglotError` to catch "crcglot rejected this" apart from any other error in your code.  Each concrete error also subclasses the conventional standard-library type, so existing `except ValueError` / `except TypeError` handlers keep working unchanged.  The first typed error is `UnknownAlgorithmError(CrcglotError, ValueError)`.

An unrecognized algorithm name no longer says "go read the whole list".  A bare width is read as a family: `compute(data, "crc16")` answers "CRC-16 names a family of 31 variants with no single default.  Pick one, for example crc16-modbus, crc16-xmodem, crc16-kermit, ...".  A typo gets a closest-match suggestion (`crc16-modbsu` to crc16-modbus).  The pointer to look further fits where you are: the library points at `crcglot.ALGORITHMS`, the CLI at `crcglot list`, the MCP server at `crc_list`.  The new `crcglot.suggest_algorithms(name)` exposes the same suggestion logic.

### Added: `reverse_packets` accepts `(message, crc)` pairs

For the out-of-band case where you hold a message and its CRC value separately, `reverse_packets` now takes `(message: bytes, crc: int)` pairs alongside the binary and text frame forms.  The CRC is a plain integer, so there is nothing to encode: no field width or endianness to get wrong, which is the point, since those are among the things reverse is solving for.

### Changed: clearer, sometimes different, errors

- Type and parse errors now echo what you passed: `"text mode requires a str packet; got bytes"`, and a malformed `--hex` argument reports `invalid hex string '12g4': expected an even count of hex digits` instead of leaking the raw `bytes.fromhex` message.
- `CrcStream.from_name` / `crc_stream` on an unknown name now raise `UnknownAlgorithmError` (a `ValueError`) rather than a bare `KeyError`, so one `except` shape covers every unknown-name path.
- The CLI `info` command exits `2` (not `1`) on an unknown algorithm, matching the other commands.

### Internal

The PyPI publish is now gated on the Linux fast suite, so a failing test blocks the upload rather than racing a live release past it.  The C# bundle test had been reading the wrong-cased filename (`multi.cs` versus the PascalCase `Multi.cs` the generator emits), which passed on case-insensitive Windows but left the `Tests` CI red on Linux since v0.21.0; it is fixed.  The error-message conventions are written down in `CLAUDE.md`.

## v0.24.0 — 2026-06-19

This release closes the defects an independent end-to-end review turned up (recorded in `docs/verification/2026-06-18-independent.md`), hardens `reverse()`, and gives `detect` a uniform `form` field.  Two output-shape changes are breaking and are called out below.

### Fixed: C# generated code now compiles

The default C# output did not compile.  Every default invocation emitted a static class and a one-shot method with the same PascalCase name (`class Crc8 { ... byte Crc8(...) }`), which the compiler rejects (CS0542: a member name cannot match its enclosing type).  The one-shot method is now named for its role rather than the algorithm, so it can never collide with the class, and a default-output C# compile was moved out of the opt-in `exhaustive` test tier so the regression cannot return behind a green run.  Generated C# method names change as a result.

### Fixed: `reverse()` keeps its "never confidently wrong" guarantee

`reverse()` could return one confident parameter set for inputs that did not actually determine it.  It now cross-validates each recovered candidate (leave-one-out across the frames, plus a check that the recovered width is minimal) and downgrades to "underdetermined" rather than return an over-fit.  Some inputs that previously yielded a candidate now report underdetermined, which is the correct answer when the frames cannot single one out.  The fix was checked three independent ways: exhaustive enumeration over small cases, an exact structural cross-check, and a property fuzz against an outside oracle.

### Added: `detect` reports a uniform `form` on every result

Every `detect` result now carries a `form` naming how the CRC was presented: `binary`, `hex`, `text`, or `json`.  A CRC wrapped in a JSON frame reports `form=json` (the representation), not the protocol name.  `DetectMatch.form` exposes it in Python, the CLI prints `form=<rep>` on every candidate line, and the MCP `crc_detect` tool returns it as a top-level `form` string.

Two output shapes change (breaking):

- CLI: a JSON-form match now ends `form=json  crc='1352'` instead of `form=crclink  category=json  crc='1352'`.  The form name (`crclink`) stays reachable in the Python data model (`padding.info.name`) for round-trip; it is just no longer in the headline.
- MCP wire: every result gains a top-level `form` string, and the previous nested `form` object (JSON-form matches only) is renamed `form_detail` and slimmed to `{crc, message}`.  `padding_kind` is unchanged.

### Fixed: HDL self-test checks the empty input

The Verilog and VHDL `self_test` now checks the empty message in addition to the check string, so the init-then-finalize path is exercised.  The two large table-coverage vectors stay software-only by design: the HDL targets are bitwise with no lookup table, so there is nothing for those vectors to drive.  The README and certification docs were scoped to say exactly this.

### Fixed: MCP validates custom polynomials and widths

The MCP custom-CRC path now validates `custom_params` and accepts hex strings, and the engine range-checks the width (`1 <= width <= 64`), raising `ValueError` rather than failing opaquely on an out-of-range custom polynomial.

### Added: `llms.txt` entry point for agents

A root `llms.txt` (the llmstxt.org convention) gives an LLM or coding agent a concise, linked map of the package to load first instead of crawling the source.

### Changed: the embedded self-test vectors are re-checked on every full run

The reference vectors each generated file embeds are computed by two independent engines (anycrc and crccheck) that have to agree.  That agreement used to be a generation-time fact; the suite now re-runs it on every full run (`tests/test_vectors_provenance.py`) and fails if the committed values drift, so it is a live check rather than a one-time one.

### Docs

The certification page is reframed: crcglot is not certified software and not a drop-in certified component, it is a generator that held itself to some of the same verification methods used on certified software and hands you that evidence; it now also states that crcglot is developed with Claude Code.  The runtime-speed story was corrected to separate the stdlib `zlib.crc32` hardware path from the bundled C extension.  An independent verification report was added (`docs/verification/2026-06-18-independent.md`), with a resolution note recording how its findings were closed for this release.

## v0.23.0 — 2026-06-17

### Added: `detect` recognizes CRC-bearing payload forms (crclink JSON frames)

`detect` now sees a CRC wrapped in a named text/JSON form, not just a bare tail.  The first form is crclink (PyPI), which frames a JSON object with a trailing CRC-16/XMODEM field: `{"t":1234,"v":42,"crc":"1352"}`, where the `"crc"` value covers the text up to that key.  `detect('{"t":1234,"v":42,"crc":"1352"}')` returns `crc16-xmodem` with `form=crclink`, reusing the same matcher that names every other CRC; the form only strips the wrapper.

Forms ship as a registry mirroring the catalogue: `FORMATS` (the dict), `FormatInfo` (the record), `format_info(name)` (the lookup).  A matched form rides on the candidate's `padding` as a `FormatMatch`.  The CLI gains `crcglot detect --form GLOB` and the MCP `crc_detect` tool a `form` argument; a form match reports `padding_kind="form"` over the wire.  Recognition only for now: `encode_match` raises `NotImplementedError` for a form rather than emit a wrong frame.

### Fixed: `file=` / `name=` no longer relabels the algorithm

Generating with a file stem that differs from the catalogue name, for example `crcglot c crc16-xmodem file=mycrc`, wrongly recorded the stem as the algorithm: the `Reproduce with crcglot` block and the C `crcglot_provenance_t` record showed `algorithm: mycrc`, and the header cited `reveng/mycrc`, instead of `crc16-xmodem`.  The stem now only re-targets the in-code identifier and the filename; the algorithm label is the catalogue name, and the `symbol` field records the identifier.  This affected every target that emits the block, on `file=` and `name=` alike, and predates the version stamp added in 0.22.0.

### Fixed: `file=` output ends with a trailing newline

Files written with `file=STEM` now end with a newline, matching the stdout path and the POSIX text-file convention.

### Fixed: Java now carries the provenance block

Java was the one target that shipped no `Reproduce with crcglot` block: `generate_files` (and so the CLI) always routes Java through `combine_java`, which dropped each algorithm's file header.  The header is now preserved, renamed to the container class, so Java single files and bundles carry per-algorithm provenance like every other language.

### Docs

The README now spells out that the generated Python is pure (interpreted) Python and points to crcglot's own C-accelerated runtime when speed matters, and the badge row shows a per-version "passing" badge for CPython 3.11 through 3.14.

## v0.22.0 — 2026-06-17

### Generated code now records which crcglot produced it

The `Reproduce with crcglot` block gains a `version` line at the top, read from `crcglot.__version__`.  Generators change between releases (a fixed reflection bug, a new variant), so the version is what lets a reader of a generated file tell which crcglot emitted it and whether regenerating with a newer one would change the output.  It renders in all nine languages and every comment style, and C carries it in the linkable `const crcglot_provenance_t` record too, so firmware can report its crcglot version over a diagnostic channel.

One consequence is worth calling out: generated output is no longer identical across releases.  Bumping crcglot changes the `version` line in every file and every EXAMPLES cell, even on a release that touches no generator logic.  That diff is the point, the truthful record that the producing version moved.  Output stays fully reproducible within a single crcglot version.

### New `crcglot version` command

`crcglot version` prints the installed version: the same string the provenance block stamps, and the same value as `crcglot.__version__`.

## v0.21.0 — 2026-06-15

Generated code now records how it was produced, with nothing to turn on.

### Added: every generated file says how it was generated

Every file header now carries a `Reproduce with crcglot` block listing the resolved generation parameters (algorithm, target, variant, comment style, symbol, and naming), so a reader of the output can see exactly what produced it and regenerate it.  It is always on, with no flag; it renders in all nine languages and every comment style; and it costs nothing once the compiler discards comments.  The block records only request-derived values, so the same request still produces the same bytes: there is no tool version or other install-environment field to break that.

C goes one step further and emits the same record as linkable data: a public `const crcglot_provenance_t <symbol>_provenance` a program can read at runtime, for example firmware reporting its CRC configuration over a diagnostic channel.

```c
const crcglot_provenance_t crc16_xmodem_provenance = {
    .algorithm = "crc16-xmodem",
    .target    = "c",
    .variant   = "table",
    .comment   = "plain",
    .symbol    = "crc16_xmodem",
    .naming    = "snake",
};
```

Because it is a public symbol it never trips `-Wunused-const-variable` under `-Werror`.  A linker with `--gc-sections` drops it when nothing references it, so it is free unless you use it; on a toolchain without section garbage collection, define `CRCGLOT_NO_PROVENANCE` to omit it.  The shared struct type is guarded so a multi-algorithm bundle defines it once.  A new public `ProvInfo` dataclass in `crcglot.comments` models the record, carried on `AlgoMeta.provenance`.

## v0.20.0 — 2026-06-12

The toolkit grows in capability and discipline at once.  The non-CRC identifier learns cryptographic digests and gets a name that fits (`identify_trailer`, breaking).  The three user surfaces (CLI, MCP, Python) now speak the same verbs, with `reverse` and `verify` joining the CLI and `compute()` / `custom_algorithm()` joining the Python API.  Generated C and Verilog adopt MISRA- and lint-discipline emission.  `import crcglot` loads only the compute core.  The README shrinks to an overview backed by a docs/ reference, including a certification page written without overselling.  crcglot still has a single consumer, so the breaking changes ship without a deprecation cycle.

### Changed: generated Verilog uses lint-discipline conditionals

The Verilog emitters now produce `begin`/`end` on every conditional branch and loop body, and bit tests compare explicitly (`if (crc[15] == 1'b1)` instead of `if (crc[15])`), matching the VHDL emitter's existing `= '1'` style and the C emitter's MISRA posture.  Sized literals, explicit zero-extension, `function automatic`, and `byte unsigned` were already in place.  Behavior is unchanged; the Verilog matrix re-compiles and re-executes green under iverilog.  VHDL needed nothing: the language mandates `end if`, and the emission already used `numeric_std` with explicit comparisons (ghdl `-Wall` analyzes the whole matrix clean).

### Changed: generated C uses MISRA-leaning constructions

The C emitters now produce braced `if`/`else`/`for` bodies (MISRA C:2012 rule 15.6), explicit boolean comparisons for bitwise tests (`(crc & 1U) != 0U`, rule 14.4), `U`/`ULL` suffixes on every unsigned constant including all table entries (rule 7.2), single-exit self-tests (rule 15.5), and counted tail loops with no `++` inside expressions (replacing `while (len--)` and `*data++`).  Behavior is unchanged; the whole algorithm x variant matrix re-compiles and re-executes green under `-Wall -Wextra -Werror`.  This is emission style, not a conformance claim: no MISRA checker run has been recorded (see docs/certification.md).

### Docs: the certification story, stated without overselling

New `docs/certification.md`: what crcglot puts in front of a safety-certification process (the traceable requirement, independently-derived on-target test vectors with an inspectable provenance chain, review-sized deterministic code), what always remains the integrator's, regime notes for DO-178C/DO-330 and IEC 62304/FDA, and an explicit list of what is **not** claimed (no MISRA assessment, no published coverage figures, the weaker custom-poly check, no fitness claim).  The README's verification section now reflects the four-vector reality (null, trivial, and complex inputs from two agreeing engines) and explains that the four-digit test badge measures the algorithms × languages × variants × inputs matrix, not coverage chasing.

### Added: every surface speaks the same verbs

A structural review of the three user surfaces (CLI, MCP, Python API) closed the gaps it found:

- **CLI `reverse`**: the recovery story (detect fails, reverse recovers, generate ships) now works from the shell, not just over MCP.  Takes the same frame shapes as `detect`, tries the catalogue first, and automatically escalates to algebraic recovery (`--std-only` suppresses).  Recovered candidates print as ready-to-paste `--custom` tokens, so `crcglot c --custom <tokens> file=vendor_crc` closes the loop.
- **CLI `verify`**: per-frame VALID / INVALID against a named algorithm, with expected vs actual on failure.
- **`crcglot.compute(data, "crc32")`**: the most common action now shares one verb on all three surfaces (CLI `compute`, MCP `crc_compute`).  An alias of `encode_int`, which stays.
- **`crcglot.custom_algorithm(width=, poly=, ...)`**: builds a custom `AlgorithmInfo` in one call, computing the check value.  The CLI's `--custom` tokens and the MCP tools' `custom_params` now construct their entries through this same helper, so the three surfaces cannot drift.  (Previously the Python path required hand-assembling `Crc` + check + a nine-field `AlgorithmInfo`.)

### Docs: README slimmed; reference moved to docs/

README.md drops from ~510 lines to ~175: the quick start now opens with the detect→generate pair (`crcglot detect --hex ...` on inline bytes, then `crcglot c crc32`), installation is uv-only, and the reference material moved to a `docs/` folder with one file per section — `docs/cli.md`, `docs/api.md`, `docs/generated-code.md`, joining `docs/MCP.md`, indexed by `docs/index.md`.  The layout is static-site-generator-friendly (mkdocs / zensical) but this change is plain markdown only.

### Added: digest identification; `identify_checksum` becomes `identify_trailer`

The non-CRC identifier now recognizes **cryptographic digests** alongside checksums: MD5, SHA-1, the SHA-2 and SHA-3 families, BLAKE2s/2b, and double SHA-256 — at full length or the common 4/8-byte leading truncations (base58check's `sha256d[:4]`).  Everything comes from stdlib `hashlib`; the zero-dependency footprint is unchanged.  Keyed MACs (HMAC / CMAC) are undetectable without the key, and the result says so: an unmatched digest-sized field gets a `note` like *"found a 32-byte trailing field matching no un-keyed digest; could be a MAC"*.  The purpose of the search is information for whoever decides next, human or LLM — it ends the CRC parameter hunt, names the likely protocol family, and says whether verification is even possible without a key.

Since the surface now covers more than checksums, it is renamed (breaking, no deprecation cycle — crcglot has a single consumer):

- `identify_checksum()` → `identify_trailer()` (its `checksums=` glob kwarg → `trailers=`)
- `ChecksumResult` / `ChecksumMatch` / `ChecksumInfo` → `TrailerResult` / `TrailerMatch` / `TrailerInfo`; `CHECKSUMS` / `checksum_info` → `TRAILERS` / `trailer_info`.  `TrailerInfo` gains `kind` (`"checksum"` | `"digest"`); `TrailerMatch` gains `truncated_to`.
- `detect()` / `reverse()` `.checksum_hint` → `.trailer_hint`
- CLI: `crcglot checksum` → `crcglot identify` (`--checksums` → `--trailers`)
- MCP: `crc_identify_checksum` → `crc_identify_trailer` (candidate key `checksum` → `trailer`, plus `kind` / `truncated_to` / `note` fields)
- The `crcglot.checksums` module is now `crcglot._trailers` (private, like `_detect` / `_encode` / `_reverse`); import from the package root.

### Changed: `import crcglot` loads the compute core only

The package `__init__` now resolves the option layers lazily (PEP 562): detection, reverse-engineering, checksum identification, and the nine code generators load on first attribute access instead of at import.  A consumer that only computes CRCs pays for the engine, the catalogue, and the streaming API -- 4 modules in ~33 ms instead of 35 modules in ~100 ms.  The public API is unchanged (`from crcglot import detect` still works; `dir()` still advertises everything); the one observable difference is that an `ImportError` from an unused layer would surface at first use rather than at import.  `crcglot.__version__` is also resolved on demand -- the `importlib.metadata` scan behind it was two-thirds of the old import cost.

### Breaking: internal modules renamed `_detect` / `_encode` / `_reverse`

The submodules `crcglot.detect`, `crcglot.encode`, and `crcglot.reverse` shadowed the public functions of the same names, which only worked because the eager `__init__` rebound the names after import.  Under lazy loading that became an import-order landmine, so the modules are now `crcglot._detect`, `crcglot._encode`, and `crcglot._reverse` (matching `_helpers` / `_vectors`).  Import everything from the package root -- `from crcglot import detect, DetectResult, encode_int` -- which is unchanged and has always been the supported surface.

## v0.19.0 — 2026-06-11

Three threads land in this release: an integrator-ergonomics pass over the public surface (several breaking changes), independently-verified self-tests baked into the generated code, and a non-CRC checksum identifier.  crcglot has a single consumer today, so the breaking changes ship without a deprecation cycle.

### Added: generated self-tests check four independent vectors

The embedded `_self_test()` for a catalogue algorithm now validates four fixed inputs instead of one: the empty string, `"123456789"`, all 256 byte values, and a 1 KiB pseudo-random pattern.  The two large inputs are regenerated inside the self-test with a byte-at-a-time loop, so the generated code embeds no big array and stays friendly to flash- and RAM-constrained targets.  The reference CRCs come from two independent implementations (anycrc and crccheck) that had to agree, anchored to reveng's published check value — they are not computed by crcglot, so the engine never grades itself.  Both oracles are dev-only; the shipped package stays pure-stdlib with zero runtime dependencies.  Covers the seven software languages (C, Rust, Go, C#, Java, Python, TypeScript); Verilog and VHDL keep their single-vector self-test.

A custom (non-catalogue) polynomial has no independent reference, so its self-test is a weaker *kind* of check, not just fewer vectors: it asserts the generated code reproduces the one check value crcglot itself computed and embedded.  That still catches a compiler / endianness / width mismatch on your toolchain, but -- unlike a catalogue algorithm -- it cannot catch an error shared by the generator and the generated code, since both come from crcglot.  Independent two-oracle verification applies to catalogue algorithms only.

### Breaking: `generic_crc` takes a `Crc` value object

`generic_crc(data, width, poly, init, refin, refout, xorout)` is now `generic_crc(data, crc)`, where `crc` is the new frozen `Crc(width, poly, init, refin, refout, xorout)`.  `AlgorithmInfo` subclasses `Crc`, so a catalogue entry passes straight in:

```python
from crcglot import Crc, generic_crc, ALGORITHMS

generic_crc(b"123456789", ALGORITHMS["crc16-modbus"])  # catalogue
generic_crc(
    b"123456789",
    Crc(width=16, poly=0x8005, init=0xFFFF, refin=True, refout=True, xorout=0),
)  # custom
```

`generic_crc_many` changes the same way.  The compute functions that took `str | AlgorithmInfo` (`encode_int`, `encode`, `verify`) now take `str | Crc` (an `AlgorithmInfo` still works), and `CrcStream.from_crc(crc)` builds a stream from any `Crc`.  Constructing `Crc` by keyword removes the six-positional-int foot-gun, where the two adjacent bools were easy to transpose.

### Breaking: one naming knob

`generate_files` drops `file_stem`.  `name=` is now the single naming knob: it sets the filename *and* the in-code identifier/class (cased per target), and it works for a single CRC and for a bundle.  `symbol=` stays as the verbatim escape hatch (it overrides only the identifier); `name=` + `symbol=` expresses the old file-vs-identifier divergence.  On the CLI, `name=` and `file=` both name the output (and `file=` still writes to disk), so giving both with different values is now rejected.

### Breaking: unified packet-format field names

`TextFormat.hex_prefix` → `prefix`, and `HexFormat.byte_separator` → `separator`.  Both shapes now expose `separator` / `prefix`, so a consumer reads them the same way instead of branching on the format type.

### Added: checksum identifier and width filters

- `detect()` / `detect_iter()` (and `crcglot detect --width`, plus the MCP `crc_detect` tool) take `width=<bits>` — a first-class filter that replaces the `algorithms="crc16-*"` glob workaround.
- `LanguageInfo.variants_for_widths(widths)` — the variant set valid across a multi-width bundle (the intersection), so a UI no longer computes it itself.
- Non-CRC checksum identifier: `identify_checksum()` / `ChecksumResult` spot a common non-CRC checksum (8-bit sum / LRC / one's-complement / XOR, 16-bit sum, Internet checksum, Fletcher-16, Fletcher-32, Adler-32) in a packet's trailing field — identification only, no code generation.  It surfaces as a `.checksum_hint` on `detect()` / `reverse()` results when no CRC matched, a `crcglot checksum` CLI subcommand, and a `crc_identify_checksum` MCP tool (with `checksum_hint` added to `crc_detect` / `crc_reverse` output).  Confidence scales with `frames_agreed`: the more frames that corroborate, the more trustworthy the call.

### Fixed

- `detect(mode="auto")` decided hex-vs-text by probing the *filtered* algorithm set, so a `width=` / `algorithms=` filter could silently re-read a hex frame as text.  The decision now uses the full catalogue, so a filter narrows the scan without changing how the bytes are read.
- Docstring rot: the package described "72 algorithms" (the catalogue holds more than 100) and left Java off the target list.
- `detect(mode="hex")` (and `identify_checksum(mode="hex")`) now raise on an odd number of hex digits instead of silently returning no-match — a hex byte string can't carry half a byte.  `mode="auto"` stays lenient (an odd-length string is read as text).

## v0.18.0 — 2026-06-09

CRC reverse-engineering plus a coherent packet/MCP surface.  Additive over 0.17.0 **except** the code-generation default, which now favours speed over size (see the first entry).

### NEW: `generate_files()` — crcglot owns output naming

Generation now hands back ready-to-write, correctly-named files instead of bare source strings, so the CLI, the MCP `crc_generate` tool, and any UI stop re-deriving per-language filename rules.  `crcglot.generate_files(language, algorithm, ...)` (and `LanguageInfo.generate_files`) return a tuple of `GeneratedFile(filename, content, role)`.  crcglot owns the naming: the filename(s) per target (C's `.h`/`.c` pair; PascalCase for C#/Java), and the in-code class renamed to match (Java's public class *must* equal the file).

- `name=` renames a CRC and is **cased per target** (`name="my-widget"` → `my_widget.rs`, `MyWidget.java`, `MyWidget.cs`) — the "call it X" knob, exposed on the CLI (`name=`), the package, and MCP (`crc_generate` `name`).
- `symbol=` remains the verbatim escape hatch; `file_stem` names the file independently of the in-code identifier.
- `LanguageInfo.validate_symbol(stem)` sanitizes/validates a desired name for a UI (rejecting a stem that can't be a legal Java/C# class).
- `LanguageInfo.format_name(stem, kind)` cases a stem the way crcglot will: `kind="filename"` gives the exact basename `generate_files()` writes, `kind="identifier"` gives the function/method base in the language's idiomatic case (snake/camel/pascal). `LanguageInfo.format_filename(stem)` is the filename shortcut. A UI can show the name crcglot will emit instead of reimplementing per-language casing.
- `default_stem(algorithm)` returns the stem crcglot defaults to — the algorithm's own name for a single CRC, `"crc_bundle"` for a bundle — so a UI seeds its name field from crcglot instead of re-deriving `name.replace("-", "_")`. A no-override **bundle** now writes `crc_bundle.<ext>` instead of `crcglot.<ext>`.
- `crc_generate` results now carry a `filename` per file.

Migration / behaviour note: a single-algorithm **Java** generation now defaults its class and file to the PascalCase algorithm name (e.g. `Crc16Xmodem.java`) instead of the generic `CrcGlot`; `file=` stems are now sanitized to a valid identifier for the filename (e.g. `file=my-crc` → `my_crc.rs`), matching the in-code symbol.  The low-level `generate_<lang>` functions are unchanged.

### CHANGED (default behaviour): the fastest variant is now the default

Code generation used to default to `bitwise` (smallest code, slowest).  It now defaults to the **fastest variant the target + width support**: slice-by-8 for width 32/64 on compiled languages, table-driven for byte-aligned widths, bit-by-bit only where that's the only option (sub-byte widths, Verilog / VHDL).  Generating *on someone's behalf* shouldn't silently pick the slowest implementation.

- A new `"auto"` variant (now the default everywhere) resolves to `LanguageInfo.fastest_variant_for_width(width)`; explicit `bitwise` / `table` / `slice8` are unchanged.
- **CLI:** `crcglot rust crc32` (no flag) now emits slice-by-8, not bit-by-bit.  `--small` is the explicit opt-in to the smallest code; `--fast` still works and now equals the no-flag default.
- **Library:** `generate_*` / `generate_*_from_entry` and `LANGUAGES[code].generator(name)` default to `variant="auto"`.
- **MCP:** `crc_generate` defaults to `variant="auto"`; the server now also steers the model to ask smallest-vs-fastest when the user hasn't said.

Migration: pass `--small` (CLI) or `variant="bitwise"` (library / MCP) to keep the old output.

### FIXED: TypeScript no longer offers `snake_case` naming

TypeScript advertised all three naming conventions, but `snake_case` function names are non-idiomatic in TypeScript and a linter flags them.  TypeScript now offers `camel` and `pascal` only (default `camel`), matching Java and the per-language contract that each target exposes only the conventions its ecosystem uses.  `crcglot ts crc32 --naming snake` and `generate_typescript(..., naming="snake")` now raise instead of emitting `snake_case`; pass `camel` (the default) or `pascal`, or an explicit `symbol=` for a verbatim name.

### NEW: generation advisories (`Advisory` + `LanguageInfo.advisories_for`)

A first-class "a faster path exists here" note, shared by every generation surface instead of reinvented downstream.  `LANGUAGES[lang].advisories_for(algos)` returns frozen `Advisory(severity, kind, message)` records for two cases: a **Python target** (warning: prefer the `crcglot` package, whose runtime beats emitted pure-Python) and an **IEEE CRC-32 on a compiled target** (info: the language's stdlib / canonical-package CRC-32, named in the new `LanguageInfo.stdlib_crc32` field, is faster for large data).

- Eligibility is `has_faster_alternative(algo)`, keyed on the parameter tuple via the same table that routes `generic_crc` to `zlib.crc32`.  So it covers `crc32`, `crc32-jamcrc`, and **custom CRC-32-equivalent parameters** that a name check would miss.
- The **CLI** prints advisories to stderr (stdout stays a clean source file); the **MCP** `crc_generate` response gains an `advisories` array.  New exports: `Advisory`, `has_faster_alternative`.

### NEW: `crcglot.reverse(frames, …)` + `ReverseResult`

`detect` identifies CRCs that are already in the catalogue; `reverse` recovers a CRC that **isn't** (a vendor's private polynomial) from a handful of `(message, crc)` codewords.  Two tiers: it first tries the catalogue (default `std_algo_only=True`, identical to `detect`), and with `std_algo_only=False` falls through to an algebraic solve.

- **Clean-room, MIT.** Derived from the linearity of CRCs over GF(2), the same public mathematics CRC RevEng implements, written from first principles, *not* from reveng's source (reveng is GPLv3+).  Reuses only crcglot's own engine.
- **Polynomial** is recovered uniquely (GCD of equal-length difference codewords); **init/xorout** by a GF(2) linear solve; **width/refin/refout** are searched or fixed via keyword (a known parameter reduces the codewords needed).
- **Ambiguity can exist.** A generator carrying the `(x+1)` factor (most well-made CRCs do; it's what detects all odd-bit errors) admits several `(init, xorout)` labellings that are *observationally identical*.  `reverse` returns the **complete** equivalence class (a finite, provably-exhaustive coset of size `2 ** ambiguity_bits`) with a canonical representative first; `status` is `unique` or `equivalent`.
- **Self-verifying + held-out validation.** Every returned model is re-checked against `generic_crc`, and by default the model is also validated against a held-out frame it didn't train on (`validated_frames`).  The guarantee, under a counterexample-hunting test suite (all 113 catalogue algorithms + a random custom-CRC sweep, each validated on unseen messages): a recovered model is **correct on unseen data, or reports none/underdetermined, never confidently wrong.**

Scope: the CRC is the trailing field of each codeword; byte-aligned messages; width ≤ 64.

### NEW: `crcglot.reverse_packets(packets, …)`, the packet-shaped entry

`reverse` takes the `(message, crc)` split directly; `reverse_packets` takes whole captured frames (the **same shapes `detect` accepts**) and peels the CRC off for you.  Binary frames (`bytes`) split at the trailing `crc_bytes` (auto-detected when omitted: the largest consistent cut, since CRC register feedback can make a smaller cut look valid too).  Text frames (`"data <sep> hexcrc"`) reuse `detect`'s trailing-hex parser, so a CRC appended as hex to a log line / NMEA-style frame recovers with no manual splitting.  `crc_byte_order` is `big` / `little` / `both`.

### NEW: `crcglot.verify(packet, algorithm, …)` + `VerifyResult`

The inverse of `encode`: check a frame's trailing CRC against a **known** algorithm.  Accepts the same binary or `"data <sep> hexcrc"` text frames; returns `{valid, expected, actual, width}`; `expected` vs `actual` shows *how* a bad frame is wrong.

### NEW: `crc_reverse` + `crc_verify` MCP tools (8 → 10)

The MCP server gains two tools so its three packet tools (`crc_detect`, `crc_reverse`, `crc_verify`) now share **one input shape** (a frame with the CRC at the tail, as hex / base64 / `data <sep> hexcrc` text): `crc_detect` names a known CRC, `crc_reverse` recovers an unknown one (wrapping `reverse_packets`, returning the full equivalence class with the determinacy / held-out-validation fields), and `crc_verify` checks a frame against a named algorithm (wrapping `verify`, the inverse of `crc_encode`).  All read-only annotated.  See [docs/MCP.md](docs/MCP.md).

### CHANGED: compute / encode / verify accept a custom polynomial

`crc_compute`, `crc_compute_many`, `crc_encode`, and `crc_verify` now take **either** `algorithm` (a catalogue name) **or** `custom_params`, a Rocksoft tuple `{width, poly, init, refin, refout, xorout}`, the same shape `crc_generate` already accepts and the shape `crc_reverse` returns.  This closes the recover → use loop: an agent recovers a vendor's custom CRC with `crc_reverse`, then computes / verifies / builds packets with it directly, instead of only being able to generate code for it.  Underpinning this, the library's `encode` / `encode_int` / `encode_text` / `verify` now accept an `AlgorithmInfo` in place of a catalogue name (additive; names still work).

### NEW: algorithm-selection steering + `design-a-crc` prompt

The server now steers algorithm **selection**, not just usage.  The instructions carry a *choose-vs-match* rule: if the CRC crosses a boundary you don't control, match it (`crc_detect` / `crc_reverse`); only for a greenfield protocol do you choose, and then by **sizing the CRC to the payload and overhead budget** (crc32 for large / unconstrained transfers, crc16 for small framed or serial protocols like XMODEM / Modbus / CAN, crc8 for tiny payloads), not by reflex.  A new `design-a-crc` MCP prompt (the server's first) makes that an explicit, user-invokable template for the open-ended "I need a CRC" request, targeting the common failure mode of grabbing an arbitrary CRC with no rationale.

## v0.17.0 — 2026-06-07

Reveng catalogue completion: the sub-byte, non-byte-aligned, and CRC-24 families.  Additive over 0.16.0 — no public API removed or renamed.

### NEW: 41 algorithms — the full reveng catalogue (72 → 113)

crcglot previously shipped only byte-aligned widths (8/16/32/64).  This release adds every remaining reveng model, completing the catalogue:

- **CAN** (CRC-15), **CAN FD** (CRC-17, CRC-21), **FlexRay** (CRC-11, CRC-24)
- **CRC-24**: BLE, OpenPGP, LTE-A/B, FlexRay-A/B, Interlaken, OS-9
- **Telecom**: GSM / UMTS / CDMA2000 / DECT / ATM at widths 10–14
- **Sub-byte**: CRC-3/4/5/6/7 (USB, MMC, RFID EPC, ROHC, DARC, G-704, …)

Every entry is validated against its canonical reveng `check` value and compiled + run through all nine target toolchains in the execution suite.

### CHANGED: code generators handle sub-byte widths (bit-by-bit)

The generators now emit correct code for widths below 8.  Sub-byte CRCs are **bit-by-bit only** — a 256-entry table to checksum the tiny payloads these run on (USB tokens, MMC commands, RFID) is pure overhead, so `variants_for_width` advertises only `bitwise` below width 8 (joining the existing slice-by-8 exclusion).  The bitwise non-reflected loop feeds each byte MSB-first rather than the byte-aligned `byte << (width-8)` fold, which underflows for width < 8 (a compile error in Rust/Go/HDL, undefined behaviour in C).

### CHANGED: `detect`, `encode`, the engine, and streaming handle sub-byte CRCs

Identifying and building packets for a non-byte-aligned CRC now works: the CRC field occupies `ceil(width / 8)` bytes (right-justified, zero-padded), compared **strictly** so a garbage pad bit is rejected rather than masked away.  Previous `floor`-division logic (`width // 8`) truncated sub-byte fields and could overflow `detect`'s `target_crc` byte-reversal.  The runtime engine (`generic_crc` / `generic_crc_many`) and `CrcStream` route widths below 8 to the pure-Python reference (the C extension's domain is `[8, 64]`); results are bit-identical.

## v0.16.0 — 2026-06-07

Batch CRC + MCP ergonomics.  Fully additive over 0.15.1.

### NEW: `generic_crc_many` — batch CRC for many messages

`crcglot.generic_crc_many(buffers, width, poly, init, refin, refout, xorout)` computes the CRC of many buffers for one algorithm in a single call, returning one result per buffer in order.  Same dispatch and bit-identical results as `generic_crc` (zlib for crc32 / jamcrc, the C extension's `c_crc_many` otherwise, pure-Python fallback), but the C engine builds the lookup table **once** for the whole batch and pays the Python↔C transition once -- far faster than a loop of `generic_crc` for many small messages of the same algorithm (packet streams, framed protocols, bulk validation).

### NEW: `crc_compute_many` MCP tool

The batch form of `crc_compute`: an agent CRCs a whole list of messages (`data_texts` / `data_b64s`) in **one** tool call -- results in order -- instead of N round-trips.  Backed by `generic_crc_many`.

### CHANGED: MCP tools annotated read-only / idempotent

All MCP tools now advertise `ToolAnnotations(readOnlyHint=True, idempotentHint=True, destructiveHint=False, openWorldHint=False)`.  Every tool is a pure, deterministic, offline read (lists / computes / generates; never mutates state or touches the network), so clients can **auto-approve** the calls instead of prompting per invocation.

## v0.15.1 — 2026-06-07

A C-extension correctness and hardening patch.  No public API or generated output changes; safe drop-in over 0.15.0.

### FIXED: C / Python parity for out-of-width `xorout`

`crcglot.generic_crc` (and the streaming pure-Python backend) now mask the finalized result to `width`, matching the C engine, so the two are bit-identical for *all* inputs -- not just the clean catalogue values.  Previously a caller passing an `xorout` with bits above the width got the width-masked value from the C engine but the unmasked value from pure Python.  Catalogue algorithms were never affected.  Regression tests pin C == Python on dirty `poly` / `init` / `xorout`.

### CHANGED: the C extension is now stateless (no shared table cache)

The `crcglot._c` engine previously kept a process-global, append-only cache of up to 64 lookup tables.  It has been removed: each table/slice-by-8 CRC builds a fresh table the caller owns and frees.  This makes the extension **thread-safe by construction** -- no lock, no shared state, correct on free-threaded builds (PEP 703), and concurrent builds run fully in parallel -- and drops the append-only shutdown leak and the 64-entry cache-thrash cliff.

Table *reuse* now lives where ownership is explicit: `CrcStream` builds its table once and reuses it across `update`s; `c_crc_many` builds once per batch.  Only the bare one-shot `generic_crc` / `c_generic_crc` rebuilds per call.  **Performance note:** because there is no cache, calling `generic_crc` in a hot loop over the same algorithm rebuilds the table every iteration (4-11x slower on small buffers).  For repeated CRCs of one algorithm, use `crc_stream` / `CrcStream`.  Documented on `generic_crc` and in the README.

### Other

Internal C cleanup: `PyMem_*` allocators, a `CrcEngine` enum replacing magic codes, de-duplicated engine selection, doc comments, and removal of a stale "follow-up commits" note and a dead `crcglot[fast]` extra reference.

## v0.15.0 — 2026-06-06

Two headline features — idiomatic per-language **naming** for generated code and a **streaming** runtime engine — plus a comment-accuracy fix.  The naming change is the one upgrade note: generated **Go / C# / Java / TypeScript** function names change shape (see BREAKING).  Everything else is additive.

### BREAKING: idiomatic default naming for Go / C# / Java / TypeScript

Generated public function/method names now follow each language's convention instead of `snake_case` everywhere: **Go** and **C#** default to `PascalCase` (`Crc16ModbusUpdate`), **Java** and **TypeScript** to `camelCase` (`crc16ModbusUpdate`).  C, Rust, Python, Verilog, and VHDL are unchanged.  Consumers who committed generated Go/C#/Java/TS code and call the old `snake_case` names must regenerate (or pin the new names).  Pass `--naming=snake` where a language still offers it, or an explicit `symbol=` (emitted verbatim) to keep a specific name.

### NEW: `--naming` axis (`snake` / `camel` / `pascal`)

A new generator option chooses the casing of the public names, validated per language exactly like `--comment` (`crcglot rust --naming=pascal` is rejected — Rust is snake-only).  Ships the metadata twin of the comment/variant axes: `NamingInfo` / `naming_info(name)` / `NAMING_ORDER`, plus `LanguageInfo.naming`, `.default_naming`, and `.naming_infos`.  Surfaced on the CLI (`--naming`) and over MCP (`crc_generate` `naming` param; `crcglot://languages.json` advertises each language's `naming` + `default_naming`).  Only the public function names re-case — header guards, table symbols, package names, and class names keep their fixed idiom.

### NEW: streaming runtime engine — `crc_stream` / `CrcStream`

The runtime counterpart to the generated `init → update* → finalize` triple.  Bind a catalogue algorithm once and feed it in chunks:

```python
from crcglot import crc_stream

s = crc_stream("crc32")
for chunk in chunks:
    s.update(chunk)
s.digest()  # 0xCBF43926 — non-destructive int
s.hexdigest()  # 'cbf43926'
```

hashlib-style (`update` / `digest` / `reset` / `copy` / `hexdigest`), with `CrcStream.from_name` / `.from_info` / a raw keyword constructor for custom CRCs.  Backend dispatch mirrors `generic_crc`: stdlib `zlib.crc32` (streamed incrementally) for IEEE crc32 / jamcrc, the C extension when built, pure-Python otherwise — so chunked data runs at compiled speed and always works.  Results are byte-identical to `generic_crc` no matter how the input is split.

### FIXED: `finalize` doc comments now match the parameters

The generated `finalize` doc summary was a fixed string claiming "output reflection and the final XOR" for every algorithm; it is now derived from `(refin, refout, xorout)`, so e.g. an `xorout=0` algorithm correctly reads as a no-op rather than describing transforms it doesn't perform.  The EXAMPLES gallery also gained a "Comment styles" section rendering every doc style.

## v0.14.0 — 2026-06-05

Ergonomic, **fully additive** introspection helpers for apps building UIs on top of crcglot.  Nothing in 0.13.0 changed — every existing import keeps working byte-for-byte; this release only *adds* symbols.  The theme, from a downstream integration: fewer hardcoded label/description maps in client apps, and fewer reach-ins to submodules from the `LanguageInfo` surface.

### NEW: `crcglot.__version__`

A module-level version string (resolved from installed package metadata).  An app can now assert a minimum crcglot version at import time instead of discovering a missing symbol as a runtime `AttributeError` mid-render.

### NEW: `variant_info(name)` / `VariantInfo`

`crcglot.variant_info("slice8")` returns a frozen `VariantInfo(name, label, description, widths)` — the variant twin of the existing `crcglot.comments.style_info` / `StyleInfo`.  `widths` is `None` for "any width" and `frozenset({32, 64})` for slice-by-8.  A UI renders the canonical `label` / `description` instead of maintaining its own `{name: (label, description)}` table, removing a class of "what does this variant mean" drift between an app and the CLI.

### NEW: `LanguageInfo.styles`

A property returning the comment styles valid for a language as rich `StyleInfo` records, mirroring the `.variants` shape: `LANGUAGES["java"].styles` instead of reaching into `crcglot.comments.styles_for_language("java")`.  Everything a UI needs about a target now lives on the one `LanguageInfo` object.

### NEW: `LanguageInfo.variant_infos_for_width(width)`

The rich companion to `variants_for_width`: returns `VariantInfo` records instead of bare name strings, width-filtered the same way (slice-by-8 dropped below width 32 / 64).  Same "one object per target, records not bare strings" principle.

### Also

The benchmark gallery (`BENCHMARKS.md`) was restructured to lead with the data and fold crcglot's runtime engines (the compiled C extension and the `crc32` -> `zlib` dispatcher) into the single results table, so the fast Python paths sit beside the compiled languages.  Documentation only; no code change.

## v0.13.0 — 2026-06-05

Generated code is now **documented**, not just correct.  Every emitted file gets a header (algorithm parameters, a copy-paste streaming example, the self-test contract) and a doc comment above each of the five functions — so a reader learns the `init → update* → finalize` streaming contract from the source rather than the tests.  Backward compatible: the new `plain` style is the default, and these comments are the only change to the generated output.

### NEW: pluggable documentation comment styles

Pick the convention with `--comment=<style>`.  `plain` (clean human-readable comments in each language's native syntax) is the default; every language also has its idiomatic doc-tool style, and each is verified by compiling and running the documented code on its real toolchain:

| Language       | `--comment` styles                 |
| -------------- | ---------------------------------- |
| C / C++        | `plain`, `doxygen`                 |
| C#             | `plain`, `doxygen`, `docfx`        |
| Java           | `plain`, `doxygen`, `javadoc`      |
| Python         | `plain`, `google`, `numpy`, `rest` |
| Rust           | `plain`, `rustdoc`                 |
| Go             | `plain`, `godoc`                   |
| TypeScript     | `plain`, `jsdoc`                   |
| Verilog / VHDL | `plain`                            |

```bash
crcglot c crc32 --comment=doxygen        # /** @brief @param @return */
crcglot python crc32 --comment=numpy     # numpydoc underlined Parameters / Returns
crcglot rust crc32 --comment=rustdoc     # /// with # Arguments markdown
```

crcglot offers each language only the styles its tool understands — `crcglot rust --comment=doxygen` is rejected, because Doxygen doesn't read Rust.  And why generate the docs at all instead of asking an LLM?  Because the code is fully known, the documentation can be **deterministic**: the same request yields byte-identical comments every time, rendered from the same source of truth as the code (so it can't misdescribe the API) — and if a description is ever wrong, it is wrong *uniformly*, fixed once in the generator and propagated everywhere.  Layer an LLM on top for richer prose; the baseline everyone ships is reproducible, uniform, and reviewable.

### NEW: UI-discoverable style matrix

The (language, style) compatibility matrix is derived from self-describing styles, never hardcoded, so a front end can build a dropdown from it:

```python
from crcglot.comments import comment_styles_for_language

comment_styles_for_language("python")
# (StyleInfo(name='plain',  label='Plain',  description='…'),
#  StyleInfo(name='google', label='Google', description='…'), …)
```

Each record carries a machine `name` (the dropdown's value, handed back to the generator), a human `label`, and a `description`.  The same `{name, label, description}` records are served over MCP in the `crcglot://languages.json` resource, and `crc_generate` takes a `comment_style` argument.

### Also: Java in the benchmark gallery

`BENCHMARKS.md` now includes Java throughput figures (bit-by-bit / table / slice-by-8), alongside an explicit note that the HDL targets (Verilog / VHDL) are simulator-verified only and therefore carry no benchmark numbers.

### Internal

The comment subsystem ships as a `crcglot.comments` package, one small module per style; adding a style is one module plus one registry line, with **no generator changes** — the generators emit structured doc blocks and the style renders the syntax.  3293 tests, 93% coverage.

## v0.12.0 — 2026-06-04

A ninth target language (Java), the ability to bundle several algorithms into one generated file, and a generator change so multiple generated outputs coexist in one translation unit.  Everything here is backward compatible — single-algorithm output is byte-for-byte unchanged.

### NEW: Java target

`crcglot java crc32` generates Java, at full parity with the other targets: every catalogue algorithm, the `--small` / `--table` / `--fast` variants, and an embedded `_self_test()`.  Java has no unsigned integer types, so the generator uses `int` (width ≤ 32) / `long` (width 64) with logical (`>>>`) shifts and `& 0xFF` byte masking — and every (algorithm × variant) cell is verified by compiling and running it through `javac` / `java`.

Java puts every algorithm into one container class named from `file=` (default `CrcGlot`):

```bash
crcglot java crc32 file=Crc32        # -> Crc32.java, public final class Crc32
```

### NEW: bundle multiple algorithms into one file

Name more than one algorithm and crcglot emits them all into a single file, each keeping its own catalogue-derived function names:

```bash
crcglot c crc32 crc16-modbus crc8 file=mycrcs    # -> mycrcs.h + mycrcs.c
crcglot rust crc32 crc64-xz file=crcs            # -> crcs.rs
```

Works for every language and over MCP — `crc_generate` now accepts a list *or* a space-separated string of algorithm names.  `symbol=` is rejected with more than one algorithm, duplicates are de-duplicated, and an unknown name aborts the whole bundle (nothing is written).

### Generator change: per-symbol table names

Generated lookup tables are now named per symbol (`crcglot_table_<algorithm>` / `crcglot_slice_<algorithm>`) instead of a fixed `CRC_TABLE`, so several generated outputs — different algorithms, or one algorithm in several variants — coexist in one translation unit without colliding.  This is what lets the multi-algorithm bundles above link cleanly.  CRC values are unchanged; only the internal table identifiers differ.

### Also

- `--custom` now rejects a stray catalogue name (e.g.  `crcglot c --custom width=16 poly=0x1234 crc32`) instead of silently dropping it.
- The execution test tier was overhauled to compile each language's whole catalogue in a single toolchain invocation (an internal speedup; no user-visible change).

## v0.11.0 — 2026-06-03

Three additions: an optional MCP server for LLM integration, two new BACnet catalogue entries, and substantially expanded engine verification.  The release also tightens the catalogue's self-documentation by giving every entry an explicit `source` field.

### NEW: `crcglot[mcp]` — optional MCP server

Install with `pip install 'crcglot[mcp]'` and add to your Claude Desktop / Cursor / mcp-cli config to expose crcglot as a Model Context Protocol server.  Seven tools (`crc_list`, `crc_info`, `crc_detect`, `crc_encode`, `crc_compute`, `crc_generate`, `crc_credits`) and three JSON resources (`crcglot://catalogue.json` / `languages.json` / `variants.json`) — every tool maps 1:1 to a `crcglot` CLI subcommand, so the MCP layer is pure transport adaptation with zero new CRC logic.  Full walkthrough at [docs/MCP.md](docs/MCP.md).

The base `pip install crcglot` stays pure-stdlib; the `mcp` SDK only arrives with the `[mcp]` extra.

Design highlights:

- `crc_detect` exposes the full Python API (`target_crc`, `endian`, `algorithms` glob, `match` mode) even though the CLI doesn't — out-of-band CRC values and strict-singleton checks are real LLM use cases.
- Wire-format relabel: `DetectMatch.endianness` becomes `crc_byte_order` on the JSON boundary only.  LLMs misread `endianness=little` as "the protocol is little-endian"; the rename makes the semantics ("the CRC field's byte order within the packet") unambiguous.
- `crc_generate` collapses the 8 per-language CLI subcommands into one tool with a `language` enum; pre-validates `variant` against `LanguageInfo.variants_for_width(width)` so the LLM gets a structured error rather than the deeper width-32/64 message.
- Performance steer in `crc_generate`'s description tells the LLM to prefer the target's stdlib (Python `zlib.crc32`, etc.) for IEEE crc32 and crc32-jamcrc — ~30× faster than generated code via CPU CRC instructions.

### NEW: `crc32-bacnet`, `crc8-bacnet`

BACnet MS/TP frame CRCs from ANSI/ASHRAE 135 Annex G (the spec is paywalled, but the algorithms are quoted verbatim in IETF draft-lynn-6lo-rfc8163-bis-01 Appendix C and reproduced in bacnet-stack's reference C implementation):

- `crc32-bacnet` — large-frame CRC-32K (Koopman polynomial `0x741B8CD7` with `xorout=0xFFFFFFFF`).  Note: same polynomial as `crc32-mef` but distinct algorithm because the BACnet xorout inverts the final value.
- `crc8-bacnet` — header CRC over MS/TP frame headers (polynomial `0x03`, reflected, `init=xorout=0xFF`).

Catalogue size: 70 → 72.

### BREAKING: `AlgorithmInfo` gains a `source: str` field

Every catalogue entry now self-documents where its Rocksoft/Williams parameters were sourced from.  The 70 reveng-derived entries carry `source="reveng"`; the two BACnet entries carry `source="ietf:draft-lynn-6lo-rfc8163-bis-01"`.

```python
>>> ALGORITHMS["crc16-modbus"].source
'reveng'
>>> ALGORITHMS["crc32-bacnet"].source
'ietf:draft-lynn-6lo-rfc8163-bis-01'
```

The new field is also surfaced by `crcglot info`, `crcglot list --json`, the MCP `crc_info` tool, and the `crcglot://catalogue.json` resource.

Breaking because constructing an `AlgorithmInfo` directly now requires the field.  Custom callers (e.g. `generator_from_entry` for an off-catalogue polynomial) need to pass `source="custom"` or similar.

### NEW: `tests/test_external_vectors.py` — multi-vector engine verification

169 cross-checks against four independent authorities catch engine / parameter bugs that single-input verification misses:

1. `zlib.crc32` as the canonical oracle for IEEE crc32 + crc32-jamcrc over 13 input shapes (empty, single byte, patterns, 1 MB random).
2. Every catalogue entry's `check` field at `b"123456789"` (72 algorithms).
3. Hardcoded BACnet vectors ported from bacnet-stack's reference C implementation (which the upstream file declares "copied directly from the BACnet standard").
4. 47 published vectors from primary specs:
   - RFC 7143 Appendix A.4 / RFC 3720 Appendix B.4 (5 vectors for `crc32-iscsi` / Castagnoli).
   - AUTOSAR_SWS_CRCLibrary R22-11 Tables 7.2 / 7.4 / 7.6 / 7.8 / 7.10 / 7.12 / 7.14 (7 vectors each for `crc8-sae-j1850`, `crc8-autosar`, `crc16-arc`, `crc16-ibm-3740`, `crc32`, `crc32-autosar`, `crc64-xz`).

This expansion caught a real bug during development.  `crc8-bacnet` was initially landed with `poly=0x81` per a paraphrased web summary of the BACnet polynomial.  Both `0x81` and the correct `0x03` produce `0x89` on `b"123456789"` by coincidence, so the canonical-check test passed.  The bacnet-stack reference cross-check disagreed on every other input, identifying the polynomial error before the commit landed.  Had `0x81` shipped, every BACnet consumer would have seen wrong CRCs except on the canonical input.

### NEW: CLI polish

- `crcglot list --json` — machine-readable JSON of the catalogue (matches the MCP `crc_list` tool's output shape).  Use case: pipe to other tooling without parsing the human-formatted output.
- `crcglot compute` defaults flip: hex output is now the default; pass `--dec` for decimal.  Hex is what almost every consumer of a CRC value wants (struct fields, comparison against doc-quoted values); the previous decimal default forced an extra conversion step.
- New CLI subcommand: `crcglot compute <algorithm> [<data>]` — computes the raw CRC integer without packet framing (wraps the existing public `encode_int()` function).  Added so the new MCP `crc_compute` tool has a CLI mirror.

Suite: 3258 passed, 0 skipped on the full suite (the slow tier compiles + runs the generated source for every algorithm × language); 92% coverage.

## v0.10.0 — 2026-06-01

Catalogue ergonomics: one new algorithm, and the catalogue itself moves from a private raw-dict + builder pair to a single typed dataclass literal -- one source of truth, type checker validates entries at the construction site.

### NEW: `crc16-usb`

USB Token / Data packet CRC.  Identical to `crc16-modbus` except for the final XOR (`xorout=0xFFFF` vs modbus's `0x0000`), so the canonical check value `0xB4C8 == 0x4B37 ^ 0xFFFF`.

```python
from crcglot import ALGORITHMS, generic_crc

algo = ALGORITHMS["crc16-usb"]
generic_crc(
    b"123456789", algo.width, algo.poly, algo.init, algo.refin, algo.refout, algo.xorout
)  # 0xB4C8
```

Catalogue size: 69 → 70.  All language generators and the runtime engine pick it up automatically.

### BREAKING: `AlgorithmInfo.name` removed; catalogue is now direct

Before, `crcglot/catalogue.py` held a private `_REVENG_CATALOGUE: dict[str, dict]` of raw kwargs and a `_build_algorithms()` builder that walked it to construct each `AlgorithmInfo`.  Now `ALGORITHMS: dict[str, AlgorithmInfo]` is itself the literal -- each entry constructs its dataclass directly with kwargs.  No more parallel data structures.

The `name` field was dropped from `AlgorithmInfo` because it always shadowed the dict key (a parametrized test asserted exactly that redundancy); callers can't reach the dataclass without already knowing the key.  The 9 places that constructed `AlgorithmInfo(name=..., ...)`  (CLI custom-CRC path + per-language synthetic-algo tests) drop the kwarg.

If you were reading `algo.name` anywhere, replace with the key you used to look the entry up.

### Doc: `BENCHMARKS.md` -- unified Python row + clearer narrative

The Results table now shows all four Python paths inline: `bit-by-bit`, `table-driven`, `c-extension` (the optional accelerator that lifts pure Python from ~1 MB/s to ~1,700 MB/s for any of the 70 algorithms), and `zlib crc32 only` (the stdlib's CPU-instruction fast path -- PCLMULQDQ on x86, PMULL / `crc32` on ARMv8 -- which hits ~48 GB/s on 1 MiB buffers and applies to `crc32` and `crc32-jamcrc`).  The old "Runtime engines" section consolidated into a closing prose summary.

Suite: 2930 passed, 0 skipped (true green); 92% coverage.

## v0.9.1 — 2026-05-31

Bug fix: `detect()` with `target_crc=` now matches when the caller's integer is the byte-reversed-at-width form of the algorithm's CRC.

Before, a caller whose tool printed the CRC bytes and read them little-endian (e.g. `0x2639F4CB` instead of `0xCBF43926`) got no match even though the data + algorithm + CRC bytes were correct.  The comparison was a single `computed == target_crc` and the docstring claimed the `endian` selector was moot under `target_crc`.

Now the path tries both readings per algorithm — the integer as-is (big-endian) and byte-reversed at the algorithm's width (little-endian) — and the matching `DetectMatch` reports the corresponding endianness:

```python
from crcglot import detect

# Natural BE reading of the bytes (unchanged behavior).
detect(b"123456789", target_crc=0xCBF43926).endianness  # 'big'

# LE reading of the same bytes (now matches; previously didn't).
detect(b"123456789", target_crc=0x2639F4CB).endianness  # 'little'

# endian= narrows the reading set, same as on the binary / text paths.
detect(b"123456789", target_crc=0x2639F4CB, endian="big").matched  # False
detect(b"123456789", target_crc=0xCBF43926, endian="little").matched  # False
```

Width-8 algorithms still dedup (BE and LE are byte-wise identical under a single-byte CRC).  No public-API surface change; just the comparison semantics.

## v0.9.0 — 2026-05-31

`detect()` learned to take a CRC out-of-band (`target_crc=`), to be narrowed by byte order (`endian="big" | "little" | "both"`), and to auto-decode hex-formatted byte strings in any common layout.  The generator API tightens up: a single `variant=` kwarg replaces the old `table=` / `slice8=` booleans on every target, and `LanguageInfo.variants_for_width(width)` surfaces the slice-by-8 width constraint so callers don't have to encode magic numbers.  The conftest moves a long-standing source of silent test skips out of the regression budget.

### NEW: `endian` selector on `detect()` / `detect_iter()`

```python
from crcglot import detect

# Default: try both byte orders (current behavior).
detect(packet)  # "big" + "little" considered

# Narrow the scan: useful when the wire format is known, or when you
# want to rule out coincidental matches under the wrong endianness.
detect(packet, endian="big")
detect(packet, endian="little")
```

Halves the candidate set under a narrow selector.  Width-1 algorithms respect the caller's label even though the byte content is invariant.  No effect on the `target_crc` path (no byte parsing happens).

### NEW: `target_crc=` — CRC supplied out of band

For protocols where the CRC arrives in a separate header field, separate file, or as a user-typed expected value:

```python
# Whole packet is data; the integer is the externally-known CRC.
result = detect(b"123456789", target_crc=0xCBF43926)
result.algorithm  # 'crc32'
```

For each catalogue algorithm whose width can hold `target_crc`, the computed CRC of `packet` is compared to `target_crc` directly — no slicing of the tail.  Multi-packet input requires every packet's CRC under the same algorithm to equal `target_crc`.

### NEW: auto-decode of hex-formatted packets

`detect()` on a `str` now transparently decodes hex-encoded byte strings in any common surface format before scanning:

```python
# All of these resolve to the same 13-byte packet and match crc32:
detect("313233343536373839cbf43926")  # no separators
detect("31 32 33 34 35 36 37 38 39 cb f4 39 26")  # wireshark-style
detect(
    "0x31 0x32 0x33 0x34 0x35 0x36 0x37 0x38 0x39 0xcb 0xf4 0x39 0x26"
)  # 0x per byte
detect("31:32:33:34:35:36:37:38:39:CB:F4:39:26")  # xxd / MAC style
detect("0x31,0x32,0x33,...,0xcb,0xf4,0x39,0x26")  # C-array style
```

The surface format is captured in a new `HexFormat` dataclass on the match's `padding` slot, so `encode_match(data, match)` reproduces the exact same string byte-for-byte.  Plain `"data <whitespace> hex"` text packets fall through the original parser unchanged.

Three explicit overrides on `mode=`:

- `"binary"` — bytes-like only
- `"text"` — skips the hex-pre-decode step, treats the whole str as `"data <sep> hex"`
- `"hex"` — requires the input to be hex-encoded bytes (no text-mode fallback), useful when you don't want a fortuitous text-mode re-interpretation

### BREAKING: `variant=` replaces `table=` / `slice8=` on every generator

The two boolean kwargs collapse into one Literal-typed string:

```python
# Before (v0.8.x)
generate_c("crc32")  # bitwise
generate_c("crc32", table=True)
generate_c("crc32", slice8=True)

# Now (v0.9.0)
generate_c("crc32")  # bitwise (default)
generate_c("crc32", variant="table")
generate_c("crc32", variant="slice8")
```

Applied to all eight generators (`generate_c`, `generate_csharp`, `generate_go`, `generate_python`, `generate_rust`, `generate_typescript`, `generate_verilog`, `generate_vhdl`) and their `_from_entry` counterparts.  CLI flags (`--table` / `--slice8`) are unchanged.

Python keeps `("bitwise", "table")` (per-int overhead eats the slice8 win); Verilog and VHDL accept only `"bitwise"` and now raise `ValueError` for `"table"` / `"slice8"` instead of silently ignoring the kwarg.  Width-32 / width-64 enforcement on `"slice8"` still raises `ValueError` at generation time; the message references the new kwarg name.

### NEW: `LanguageInfo.variants_for_width(width)`

Returns the canonical-ordered tuple of variants that work at a given algorithm width — pushes the "slice8 only at width 32 / 64" magic number out of consumer code:

```python
LANGUAGES["c"].variants_for_width(32)  # ('bitwise', 'table', 'slice8')
LANGUAGES["c"].variants_for_width(16)  # ('bitwise', 'table')        slice8 dropped
LANGUAGES["python"].variants_for_width(32)  # ('bitwise', 'table')
LANGUAGES["vhdl"].variants_for_width(32)  # ('bitwise',)
```

`VARIANT_ORDER = ("bitwise", "table", "slice8")` is also exported for callers that need the canonical ordering directly.

Consumer wrapper boilerplate becomes a one-liner:

```python
list(LANGUAGES[code].variants_for_width(width))
LANGUAGES[code].generator(name, symbol=symbol, variant=variant)
```

### Fix: silently-skipped Go tests (conftest)

Moved PATH setup from a session-autouse fixture to `pytest_configure`.  Session-autouse fixtures run *after* test collection — by the time `HAS_GO = shutil.which("go") is not None` evaluated at test-module import time, the Windows-specific PATH fixups hadn't fired yet, so 383 Go-toolchain tests were silently skipped behind a `pytest.mark.skipif` that froze in the false state.  `pytest_configure` is a real pytest hook that runs *before* collection; the `HAS_<tool>` flags now see the corrected PATH.

CLAUDE.md gains an explicit "Skipped tests are not 'passed'" section codifying the rule that surfaced from this incident: a test run with non-zero skips is **amber, not green**, and silent skips need investigation, not celebration.

### Fix: outer whitespace on text packets

`detect("123456789 cbf43926\n")` now matches; leading indentation / trailing newlines / CRLF line endings from copy-paste or `stdin` are stripped before the regex runs.

### Removed: `crc16m` / `crc16x` catalogue aliases

Dropped two long-standing aliases that pointed at `crc16-modbus` / `crc16-xmodem`.  Catalogue size: 71 → 69.  If you were depending on the alias names, switch to the canonical `crc16-modbus` / `crc16-xmodem`.

### Internal: language generators moved into `crcglot.lang`

`crcglot.lang.c`, `crcglot.lang.csharp`, etc. — they re-export through `crcglot` so the public import paths (`from crcglot import generate_c`) are unchanged.  Just internal tidying ahead of further generator work.

### Stats

2891 passed, 0 skipped (true green); 92% coverage on the full suite.

## v0.8.0 — 2026-05-28

A fast **runtime CRC** engine ships as an optional C extension (`crcglot._c`), `--small` / `--fast` become the front door for picking an implementation, and releasing now publishes a cross-platform wheel matrix.

### NEW: fast runtime CRC via `crcglot._c` ⚙️

Until now crcglot only *generated* source code.  It now also computes CRCs directly — fast — for all 71 catalogue algorithms:

```python
from crcglot import generic_crc

# CRC-32/ISO-HDLC over any bytes-like object
crc = generic_crc(b"123456789", 32, 0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF)
```

`generic_crc` picks the fastest available path automatically — you don't choose:

1. **zlib hardware** for IEEE CRC-32 and JAMCRC (PCLMULQDQ on x86, the `crc32`/PMULL instructions on ARM),
2. the **C extension** for every other algorithm — bit-by-bit, 256-entry table, or slice-by-8 selected by width, with a per-`(width, poly, refin)` table cache, releasing the GIL on large buffers,
3. a **pure-Python** fallback when the extension isn't built — identical results.

The extension also exposes incremental and batch APIs:

- `CrcStream(...)` — `update()` / `digest()` / `reset()` / `copy()` for streaming,
- `c_crc_many(...)` — checksum many buffers in one call.

It ships as a single **abi3 wheel per platform** (one wheel covers CPython 3.11+, no per-version rebuilds), built and parity-tested across Linux (x86-64 + aarch64, glibc + musl), Windows (x64 + arm64), and macOS (arm64).

### NEW: `--small` / `--fast` intent flags 🎛️

Express *what you want*, not which table layout:

```bash
crcglot c crc32 --fast        # fastest the target + width support
crcglot c crc32 --small       # smallest code (bit-by-bit; the default)
```

`--fast` resolves to slice-by-8 for width 32/64 where the language supports it, else a 256-entry table, else bit-by-bit.  `--table` and `--slice8` remain as explicit expert overrides, and default output is unchanged.

### Release + publishing pipeline

- Two-stage release scripts — `scripts/release_prep.py` and `scripts/release_publish.py` — with a runbook (`scripts/RELEASE.md`).
- Tagging a release triggers `wheels.yml` to build and publish every platform wheel + the sdist to PyPI via OIDC trusted publishing; the old single-platform `publish.yml` is gone.

### Benchmarks

`BENCHMARKS.md` gains a cross-language crc32 matrix (1 KiB / 1 MiB, release builds) plus pure-Python vs C-extension vs `generic_crc` runtime-engine comparisons.

## v0.7.0 — 2026-05-26

Two new targets (TypeScript and Verilog), display metadata on `LanguageInfo`, README install section showing `uv tool install`, and **Zig has been removed** -- see below.

### NEW target: TypeScript 🔷

```bash
crcglot typescript crc32 file=mycrc
```

Emits a single `.ts` module with `init` / `update` / `finalize` streaming triple, a one-shot wrapper, and a runtime-callable `_self_test()` returning `boolean`.  Three variants: bitwise, table, slice-by-8.  State type is `number` for widths 8 / 16 / 32 and `bigint` for width 64 -- both with native JS bitwise operators (no external library, no runtime ceiling at 2^53-1).

The emitted module is runtime-agnostic -- pure TypeScript with no imports, runs under Node, Bun, Deno, browser ES modules, or any bundler.  Internally, uint32 coercion (`>>> 0`) is applied at the right points so non-reflected CRC-32 results don't slide into the negative int32 range and surprise the caller.

Verified end-to-end via `tsx` (Node) across all 71 catalogue algorithms × bitwise / table / slice8 variants on this dev box.

### NEW target: Verilog 🔧 (SystemVerilog 2012)

```bash
crcglot verilog crc32 file=mycrc
```

Emits a single `.sv` file containing `package <fname>_pkg` with `automatic` functions for the streaming triple, one-shot wrapper, and `_self_test()` returning `bit`.  Bit-by-bit only -- like VHDL, this is a simulator-friendly reference implementation; synthesizable pipelined RTL is a future enhancement and a different shape (`always_ff` blocks, not pure functions).

Verified end-to-end via Icarus Verilog (`iverilog -g2012` + `vvp`) across all 71 catalogue algorithms.

### NEW: display metadata on `LanguageInfo`

Two new fields on the frozen `LanguageInfo` dataclass:

- `emoji: str` -- single-grapheme pictographic identifier (e.g.  `"🦀"` for Rust, `"🔷"` for TypeScript)
- `display_name: str` -- human-readable name (e.g. `"C / C++"`, `"TypeScript"`).  Distinct from `code`, which is the dispatch key.

Useful for terminal output, generated documentation, and the auto-EXAMPLES script (which now derives section headings from `display_name` instead of a hardcoded dict, so a new language only needs to land in `LANGUAGES` to show up everywhere).

### BREAKING: Zig target removed

`crcglot zig <algo>` no longer exists, `generate_zig` and `generate_zig_from_entry` are no longer importable, and the `"zig"` entry has been dropped from `LANGUAGES`.

Migration: pick another compiled target (`c`, `rust`, `go`, `csharp`, `typescript`) for the same algorithm and recompile.  If you were distributing crcglot-generated Zig source in a build pipeline, pin to `crcglot==0.6.0` until you migrate.

Why removed: Zig 0.13 → 0.16 changed enough that the existing generator's CRC-64 slice-by-8 output became flaky under parallel test execution, and re-validating it wasn't the right use of this release's scope.  Zig may return as a separate generator branch later -- the design lives in git history at v0.6.0.

### NEW: README install section

`uv tool install crcglot` is now the recommended install path alongside `pip install`.  Section covers `uv tool` (isolated CLI), `uv add` (library use), `pip`, and `pipx`.

### Registry shape and test infra

- `LANGUAGES` now has 8 entries (TypeScript + Verilog added; Zig removed; net +1 vs v0.6.0).
- `scripts/regenerate_examples.py` is data-driven on `display_name` / `extensions` -- no per-language hardcoding.  A new language landing in `LANGUAGES` shows up in the regenerated gallery automatically.
- `tests/conftest.py` learns a Windows PATH-fixup pass for install dirs that don't propagate to already-open shells: `C:\iverilog\bin`, `C:\Program Files\nodejs`, `C:\Program Files\Go\bin`, `%LOCALAPPDATA%\Microsoft\WinGet\Links`, `%APPDATA%\npm`.  Lets the slow tier pick up freshly-installed toolchains without restarting VS Code.

## v0.6.0 — 2026-05-26

Rust generator: `_self_test()` is now a runtime-callable `pub fn`, not a `#[cfg(test)]` test block.  Brings Rust in line with every other target (C / Go / C# / Zig / Python / VHDL) and makes the v0.5.0 README claim about calling `_self_test()` in your build environment actually true for Rust output.

### Generated Rust changed shape

Old emission (v0.5.0 and earlier):

```rust
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn check_value_matches_reveng() {
        assert_eq!(crc32(b"123456789"), 0xCBF43926);
    }
}
```

New emission:

```rust
pub fn crc32_self_test() -> bool {
    crc32(b"123456789") == 0xCBF43926_u32
}
```

The old block was only compiled under `cargo test` / `rustc --test`, so a release-build caller couldn't wire `_self_test()` into a boot self-check or startup assertion -- contradicting what the README recommends.  The new shape compiles in every build configuration and returns a `bool` you can branch on.

### Migration for v0.5.0 callers

If you were relying on `cargo test` discovering the embedded test, wrap the new function in your own `#[test]`:

```rust
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn check_value_matches_reveng() {
        assert!(crc32_self_test());
    }
}
```

If you wanted `_self_test()` callable from release code -- you couldn't on v0.5.0; now you can.

### Test harness rewire

`tests/test_rust_gen.py::TestGeneratedRustExecutes` switched from `rustc --test` to compiling with an injected `main()` that calls `_self_test()` and exits 0 iff it returned `true`.  Same algorithm coverage, exercised through the same path a downstream consumer would actually use.  README "What you get per language" caption and `rust.py` module docstring updated; `EXAMPLES.md` regenerated.

## v0.5.0 — 2026-05-26

Public helper `generic_crc` for field-defined CRCs, plus a verification section in the README.  No generator code changed; emitted source is byte-identical to v0.4.0.

### `generic_crc` is now public API

The Rocksoft/Williams CRC engine that powers `--custom` and populates the catalogue's `check` values has been promoted from `_generic_crc` to `generic_crc` and is now exported from the package root.  Use it to compute the canonical check value for a CRC that isn't in the reveng catalogue -- e.g. a vendor-defined poly -- without going through the CLI:

```python
from crcglot import AlgorithmInfo, LANGUAGES, generic_crc

check = generic_crc(b"123456789", 16, 0x1234, 0xFFFF, True, True, 0x0000)
algo = AlgorithmInfo(
    name="my_crc16",
    width=16,
    poly=0x1234,
    init=0xFFFF,
    refin=True,
    refout=True,
    xorout=0x0000,
    check=check,
    desc="Vendor-defined CRC-16",
)
code = LANGUAGES["rust"].generator_from_entry("my_crc16", algo, table=True)
```

Non-breaking: the underscore-prefixed name was documented as private in the v0.4.0 module docstring, so no legitimate public consumer was importing it.  Internal callers (`cli.py`, `tests/test_catalogue.py`) updated in lockstep.

### README: "How it's verified" section

New section between "What you get per language" and "CLI reference" spells out the two-tier verification strategy:

- The Python suite (run by CI on every push) checks every algorithm against its **hardcoded** reveng vector -- not the catalogue's own `check` field, so a silent engine regression can't hide -- and also runs the Python generator end-to-end (generated, exec'd, called) against the same hardcoded vectors.
- The slow tier on top of that compiles and executes the generated source for every algorithm in C, Rust, Go, C#, Zig, and VHDL via `gcc` / `rustc` / `go` / `dotnet` / `zig` / `ghdl`.

The section also recommends calling `_self_test()` once in your build environment for every target except Python -- compiler version, optimization flags, target endianness, and integer widths can each subtly disagree with the reference toolchain.

### Verification on this release

Run on a partially equipped box (gcc / rustc / dotnet / ghdl present; go and zig absent): 1676 passed, 483 skipped (the skips are the go/zig slow-tier execution tests), 0 failed, 97% coverage.  Fast tier in isolation: 928 passed, 97%.  Since v0.5.0 changes no generator code, the go/zig emitted source is bit-identical to v0.4.0 (which was verified end-to-end with all six toolchains).

## v0.4.0 — 2026-05-26

Typed introspection API + slice-by-8 for every compiled target.  **Breaking change** — replaces the loose-dict public surface (`CRC_CATALOGUE`, `GENERATORS`, `GENERATORS_FROM_ENTRY`) with frozen dataclasses (`AlgorithmInfo`, `LanguageInfo`) and typed registries (`ALGORITHMS`, `LANGUAGES`).

### Slice-by-8 expansion

Go, C#, and Zig now emit slice-by-8 implementations on demand (`crcglot <lang> <algo> --slice8`).  Previously only C and Rust did; the three new targets in v0.3.0 shipped with bit-by-bit and `--table` only.  All five compiled languages now offer the same three implementation shapes: bit-by-bit, table-driven, slice-by-8.

Verification: each new slice-by-8 generator is checked by an execution-equivalence test that compiles both the bit-by-bit and the slice-by-8 forms under disjoint symbol names, runs them on inputs of varying lengths (0, 1, 7, 8, 9, 15, 16, 100 bytes), and asserts every result matches.  Since the bit-by-bit forms are reveng-verified, equivalence carries that verification over to slice-by-8.

Python remains bit-by-bit + table only (CPython per-int overhead measurably negates the speedup; measured 0.79x).  VHDL remains bit-by-bit only (simulator reference, not synthesizable throughput).

### CI verification model clarified

`.github/workflows/tests.yml` now runs `pytest -m "not slow"` only.  The slow tests shell out to six different compilers to verify the *generated* code; that's a developer-machine concern, not a CI one.  The verification crcglot actually ships is the embedded `_self_test()` function the end user calls on their toolchain.

### New introspection API

```python
from crcglot import LANGUAGES, ALGORITHMS, LanguageInfo, AlgorithmInfo

# Iterate target languages and their metadata.
for code, info in LANGUAGES.items():
    print(code, info.extensions, sorted(info.variants))
    # info.generator(name, ...) and info.generator_from_entry(name, algo, ...)

# Iterate algorithms.
for name, algo in ALGORITHMS.items():
    print(name, algo.width, algo.check, algo.desc)
```

`LanguageInfo` carries the file extensions (`(".h", ".c")` for C; a single-element tuple for every other language), the supported variants (subset of `{"bitwise", "table", "slice8"}`), and references to the two generator callables.  `AlgorithmInfo` carries the full Rocksoft / Williams parameters plus the canonical reveng `check` value and a human-readable `desc`.

### Removed (breaking)

- `CRC_CATALOGUE: dict[str, dict]` is no longer exported.  The raw data still lives in `crcglot.catalogue._REVENG_CATALOGUE` but is now private; consumers must move to `ALGORITHMS`.
- `GENERATORS: dict[str, Callable]` is no longer exported.  Move to `LANGUAGES[code].generator`.
- `GENERATORS_FROM_ENTRY: dict[str, Callable]` is no longer exported.  Move to `LANGUAGES[code].generator_from_entry`, and pass an `AlgorithmInfo` instance (not a dict) as the second argument.

### Migration notes

Mechanical search-and-replace for downstream callers:

| Old                           | New                                       |
| ----------------------------- | ----------------------------------------- |
| `CRC_CATALOGUE`               | `ALGORITHMS`                              |
| `entry["width"]`              | `algo.width` (etc.)                       |
| `GENERATORS[lang]`            | `LANGUAGES[lang].generator`               |
| `GENERATORS_FROM_ENTRY[lang]` | `LANGUAGES[lang].generator_from_entry`    |
| `entry = {"width": ..., ...}` | `AlgorithmInfo(name=..., width=..., ...)` |

### Internal

- All seven generator modules (`c.py`, `csharp.py`, `go.py`, `python.py`, `rust.py`, `vhdl.py`, `zig.py`) now consume `ALGORITHMS` and `AlgorithmInfo` directly.
- `cli.py`: dropped private `_CRC_FILE_EXTENSIONS` / `_LANGS` constants; everything derives from `LANGUAGES`.
- New module `src/crcglot/targets.py` holds `LanguageInfo` and `LANGUAGES`; `AlgorithmInfo` and `ALGORITHMS` live in `src/crcglot/catalogue.py` next to the raw data.

## v0.3.0 — 2026-05-25

Three new language targets and a Python self-test.  No breaking changes to existing targets.

### New targets

- **Go** (`crcglot go <algo>`) -- emits a `package crc` file with the streaming triple, one-shot wrapper, and `_self_test() bool`.  Supports bit-by-bit and `--table`.
- **C#** (`crcglot csharp <algo>`) -- emits a single `.cs` file declaring a `public static class` (named in PascalCase from the algorithm) with the streaming triple, one-shot wrapper, and `_self_test() bool`.  Supports bit-by-bit and `--table`.
- **Zig** (`crcglot zig <algo>`) -- emits a `.zig` file with `pub fn` exports for the streaming triple, one-shot wrapper, and `_self_test() bool`.  Supports bit-by-bit and `--table`.

### Python self-test

The Python generator now emits `<fname>_self_test() -> bool`, matching the convention of the other targets.  Previously Python only signalled correctness via the docstring `check:` line.

### Verification coverage

Every algorithm in the catalogue × every shipped variant × every target compiles and runs on the real toolchain, verifying four patterns per algorithm: one-shot vs reveng check value, split-at-4 streaming, empty-chunk-first streaming, empty-chunk-last streaming.  Slow execution tests on the new targets are gated on `go`, `dotnet` (with SDK -- runtime alone is not enough), and `zig` being on PATH; structural tests always run.

Full-suite tests: 1994 collected, fast-suite coverage ≥ 99%.

### Tooling

- `CLAUDE.md`: codified branch-naming convention (`feat/<dashed-slug>` etc.).
- `cspell.json`: terms from the new generators.

## v0.2.0 — 2026-05-25

Developer-experience release.  No public API changes; existing generated code is byte-identical to v0.1.0.

### Testing infrastructure

- **Tests reorganized by target language**: `test_python_gen.py`, `test_c_gen.py`, `test_rust_gen.py`, `test_vhdl_gen.py`, plus `test_catalogue.py` (cross-cutting) and `test_cli.py`.  Replaces the previous phase-based layout where each language's tests were spread across two files.
- **New `test_cli.py`** (88 tests): `crcglot.cli` coverage 0% -> 99%, exercising every subcommand, flag, error path, and exit code.
- **New per-variant structural tests** for C and Rust generators raise fast-suite coverage on `c.py` and `rust.py` from 91% / 74% to 100%.
- **Overall fast-suite coverage 39% -> 99%**, full-suite 1082 -> 1187 tests.

### Tooling and docs

- `CLAUDE.md`: codified quality gates (ruff + ty + IDE Problems pane all zero), test commands, coverage targets, precommit ritual.
- `cspell.json`: project-root spell-check dictionary for the reveng / Rocksoft / toolchain terminology used throughout.
- README: four status badges (tests, coverage, ruff, ty); new "CLI reference" section documents every subcommand, flag, and `--custom` parameter in one place.
- New `EXAMPLES.md`: the actual generated code for `crc32` across all 9 language × implementation combinations (C / Rust / Python / VHDL crossed with bit-by-bit / table-driven / slice-by-8 where supported).  Readers can compare output shapes side by side without installing.
- `uvx ruff check src tests` and `uvx ty check src tests` both pass clean.

## v0.1.0 — 2026-05-25

Initial release.

### What's in

- **Catalogue:** 64+ named CRC algorithms from the reveng catalogue (CRC-8 through CRC-64), each with verified Rocksoft/Williams parameters and a canonical `crc("123456789")` check value.
- **Generators:** C, Rust, VHDL, Python source code per algorithm.  Three implementation shapes per language: bit-by-bit, table-driven, slice-by-8 (CRC-32 / CRC-64 only).
- **Custom polynomials:** generate from raw Rocksoft/Williams parameters via the `from_entry` API or the `--custom` CLI flag.
- **Embedded self-tests:** every C / Rust / VHDL file ships with a `<fname>_self_test` function asserting the catalogue check value.
- **CLI:** `crcglot c crc32 --slice8 file=mycrc` (and equivalents for python / rust / vhdl).
- **Streaming API:** `init / update / finalize` for chunked data, plus a one-shot wrapper.

### Verification

Tests live in `tests/`.  Run with `uv run pytest`.  Verification strategy:

- Python output is exec'd against the reveng check value for every algorithm.
- C / Rust / VHDL output is compiled by gcc / rustc / ghdl, executed, and asserted against the same check value.  Each toolchain is auto-skipped if not on PATH (so the suite still partially runs without a full polyglot install).
