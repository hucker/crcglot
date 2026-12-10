# Verification pass: crcglot's own text (docs, help, docstrings, MCP descriptions, error messages)

Reviewer: Claude Fable 5.2, run on 2026-12-10 against branch `doc/streaming-loop-example` at commit `01fa093` (version 0.33.4 plus unreleased comment changes).

Scope: everything a user reads that is not generated code. The comments inside generated files belong to another reviewer and are only mentioned here where one of my findings recurs in them.

## Method

**What I read.** README.md, pyproject.toml metadata, llms.txt, every file in docs/ (including docs/verification/index.md but not the dated reports), BENCHMARKS.md, the v0.33.4 CHANGELOG entry, the prose and `bash` lines of EXAMPLES.md, `--help` for the top level and all 22 subcommands, the docstring of every name in `crcglot.__all__` (97 names, dumped with `inspect.getdoc`), and the MCP server's tools, resources, prompts and instructions (built in-process with `crcglot.mcp.server.build_server()`). I did not read tests/, git history, the dated verification reports, or anything outside my scratch folder. I listed the filenames in tests/ once, only to confirm that the test files named in docs/verification/index.md and docs/certification.md exist; I did not open them.

**What I ran.** Windows 11, CPython 3.14.2, uv 0.13.1, crcglot 0.33.4 (`backend() == "c"`), mcp SDK 2.3.0, all through `uv run --no-sync`.

- Every CLI example in README.md and docs/cli.md that can run without a fixture file, with exit codes recorded.
- All 24 `bash` commands in EXAMPLES.md, each compared line by line with the block printed below it.
- Every Python sample in README.md, docs/api.md and docs/generated-code.md.
- Every `>>>` example in the package, by running `doctest.testmod` over each `crcglot.*` module (208 examples).
- About 100 deliberate mistakes on the Python API, about 55 on the CLI and about 55 on the MCP tools.
- The MCP tools through `MCPServer.call_tool`, and the ones that mattered again through a full client and server round trip over the SDK's in-memory transport (`mcp.Client(server)`). No server process was started.
- A relative-link and anchor checker over twelve markdown files.
- A short timing loop for the runtime throughput claims (20 passes over 1 MiB, best of 5). This is a sanity check on an order-of-magnitude claim, not a benchmark, and I did not re-run `scripts/benchmark.py`.

**External references and the oracle.** I wrote a bit-at-a-time CRC (MSB-first shift register of arbitrary width, about 20 lines) and made it earn its role before grading anything: it reproduces the published check value of all 113 entries on the reveng catalogue page (`https://reveng.sourceforge.io/crc-catalogue/all.htm`, fetched during this pass and parsed directly), and it agrees with `zlib.crc32` on random buffers of eight lengths from 0 to 4097 bytes. Only then did I use it, and reveng's parameter tuples, to grade crcglot's catalogue. For the two catalogue entries that are not in reveng I used two further sources outside crcglot: RFC 8163 (Appendix D gives a decoded MS/TP frame with its header CRC) and the bacnet-stack project's `crc.c` and its unit test, which reproduces the worked example from Annex G.1 of the BACnet standard. The published wheel list and long description came from the PyPI JSON API.

**Not verified.** The README badges (test count, coverage, per-interpreter pass status), since I was asked not to run the suite. The "~10x" anycrc comparison. The CHANGELOG statement that EXAMPLES.md differs from 0.33.3 only in the version stamp, which needs history. Whether the "six Modbus frames" sentence in docs/MCP.md holds, since the frames are not given. Algorithm descriptions were spot-checked against reveng's notes where they looked doubtful, not exhaustively.

## What holds

- **Catalogue parameters.** 111 of 113 entries match a reveng entry on all six parameters and on the check value. `self_test_vectors()` and `compute()` agree with my oracle for all 113 entries on all four self-test inputs (452 values each). `crc12-umts` is the only entry with `refin != refout`, as docs/verification/index.md says.
- **Counts.** 113 algorithms ("100+" and "more than 100" are true), 11 languages, 3 variants, 3 naming conventions. The style and naming tables in docs/generated-code.md match `LanguageInfo.styles` and `LanguageInfo.naming` for every language. The execution-cross table in docs/verification/index.md matches `LanguageInfo.variants`.
- **EXAMPLES.md.** All 24 commands reproduce the block below them. The prose facts (`crc16-ibm-sdlc` parameters, check `0x906E`, slice-by-8 only at width 32 and 64, `crc32-bzip2` is non-reflected) are correct against reveng.
- **CLI examples.** Every example I could run in README.md and docs/cli.md prints what the page shows, including the ten-frame `reverse` example, the `detect`, `verify`, `encode`, `compute`, `identify` and `vectors` examples, and `file=my-crc` producing `my_crc.h` / `MyCrc.java`.
- **Python samples.** The README sample, `call_verb` outputs, `custom_algorithm`, `compute`, `backend()`, the `CrcStream` constructors, `crc_stream` chunking, `generic_crc_many`, and 206 of 208 docstring examples run and give what the text says. `import crcglot` loads four submodules (`_c`, `catalogue`, `exceptions`, `stream`) in about 16 ms here.
- **Capability matrix.** The table that opens docs/cli.md, docs/MCP.md and docs/api.md is row-identical across the three files (docs/cli.md adds links only), and every tool, verb and function it names exists.
- **Links.** 110 relative links and anchors across twelve markdown files resolve. The test files and scripts the docs name exist.
- **MCP surface.** Twelve tools, matching the README list. All carry the read-only, idempotent, non-destructive, closed-world annotations docs/MCP.md describes. Four resources, as documented. The first end-to-end example (one Modbus frame, then C code) returns what the page shows.
- **Unknown-algorithm errors.** These are good on all three surfaces: the bad value is echoed, a near match or the `crc<width>` family is offered, and the pointer is surface-specific (with one exception in Finding 9). Custom-parameter range errors (`width must be in 1..64, got 65`, `poly must be in 0..0xFF for width 8, got 511`) are also clear on all three.
- **Documented behaviors I spot-checked.** The trailing-delimiter rule in docs/api.md (three frames find `crc16-modbus` with `padding.trail == b"\r\n"`, two frames do not, and the two-frame `reverse_packets` note names the delimiter and asks for one more frame). Detection priority order. `self_test_vectors()` returning `None` for a custom polynomial. The published wheel set on PyPI (three wheel kinds on seven platforms, no `win32`, `i686` or macOS x86_64) matches docs/api.md and the changelog.
- **Dependency scoping.** "Zero-dependency core" is scoped correctly everywhere I looked; `dependencies = []` and the MCP SDK sits behind the extra.

## Findings

### Finding 1 (wrong): `crc8-bacnet` does not compute the BACnet MS/TP header CRC, and its vectors are described as "anchored to reveng" when the entry is not in reveng

Where: `src/crcglot/catalogue.py:723-733` (shown by `crcglot info crc8-bacnet`, `crcglot list`, `crc_info`), and the provenance line printed by `crcglot vectors` and returned by `crc_self_test_vectors` (`src/crcglot/cli.py:177`, `src/crcglot/_wire.py:173`).

Text: `desc: BACnet MS/TP frame header (X^8 + X + 1; ANSI/ASHRAE 135 Annex G.1)`, with `poly: 0x03`, and for the same entry: `crc8-bacnet self-test vectors (two independent engines (anycrc + crccheck) agreed; check anchored to reveng)`.

Why it is wrong: a user who generates `crc8-bacnet` to talk to a BACnet MS/TP device gets header CRCs the device rejects. Both published header examples I could find fail. The entry's check value happens to coincide: `poly=0x03` and `poly=0x81` both give `0x89` for `"123456789"`, so the one value a reader would compare is right while the algorithm is not. The "anchored to reveng" statement is false for this entry and for `crc32-bacnet`: neither is in reveng, so nothing outside crcglot anchored them. The two engines agreed with each other on parameters crcglot supplied, which is agreement about arithmetic, not about BACnet.

Evidence:

```text
frame header bytes      published CRC             oracle poly=0x81   crcglot crc8-bacnet
00 10 05 00 00          0x8C (bacnet-stack test   0x8C               0xFC
                        "from Annex G 1.0")
22 01 02 02 19          0x1C (RFC 8163 App. D)    0x1C               0x0E

$ crcglot verify crc8-bacnet --hex 00100500008c
INVALID  crc8-bacnet  expected=0xFC  actual=0x8C
```

The bacnet-stack routine (commented there as "copied directly from the BACnet standard") gives `0x8C` for the first frame when I transcribe it into Python. Over 2000 random messages the two polynomials agreed 39 times, so the check-string coincidence is not a general equivalence. `crc32-bacnet` looks right as far as I checked it: its polynomial `0x741B8CD7` is the bit reversal of RFC 8163's `CRC32K_POLY 0xEB31D82E`.

Suggested fix: change the entry to `poly=0x81` (x^8 + x^7 + 1), keep `init=0xFF, refin=refout=True, xorout=0xFF, check=0x89`, correct the polynomial in the description, regenerate its goldens, and add the two published frames as vectors. Make the provenance string depend on `info.source`, so non-reveng entries say what their check value is anchored to (here, the RFC 8163 frame). The generated file header for this entry also says `Generated by crcglot from reveng/crc8-bacnet`, which belongs to the other reviewer's surface but has the same cause.

### Finding 2 (example mismatch): the "real tool output" chat session in docs/MCP.md does not reproduce with the documented defaults, and its first beat reports the opposite of what the tool said

Where: docs/MCP.md:203-219 ("Recovering an unknown custom CRC (chat session)"), which the README points to as the hardest case "worked end to end".

Text: "Every value below is a real tool output; paste the same frames at a connected client and you get the same answers." Then, after the first `crc_reverse`: "Four frames aren't enough to pin the polynomial: I need a few more captures, ideally including two or more of the **same length** with different content." And after the second: "Recovered it: CRC-16, poly 0xA097 ...". The page closes with "the tool said so and named exactly what was missing."

Why it is wrong: the tool heading on the same page, the tool description and the manifest all give `crc_byte_order="big"` as the default. With that default the ten frames are not recovered. They are recovered only when the caller passes `crc_byte_order="both"`, which the walkthrough never mentions. And on the first four frames the tool's note asks for more *different* lengths, not for same-length frames (the four frames already contain a same-length pair).

Evidence (in-process `call_tool`, arguments exactly as shown):

```text
crc_reverse(packets=<first 4 frames>)
  -> status "underdetermined", note "... the likely gap is length DIVERSITY ... Supply frames of more DIFFERENT lengths to separate init from xorout."
crc_reverse(packets=<all 10 frames>)
  -> status "underdetermined", note "the supplied frames are reproduced by more than one width ... Supply more same-length pairs ..."
crc_reverse(packets=<all 10 frames>, crc_byte_order="both")
  -> status "equivalent", 4 candidates, poly 0xA097, "[CRC field: 2 byte(s), little-endian]"
```

The CLI version of the same example in docs/cli.md does work, because `crcglot reverse --byte-order` defaults to `both`. So the CLI and the MCP tool have different defaults for one capability on a page that says every capability "has the same name and shape" on each surface.

Suggested fix: either make `both` the `crc_reverse` default (matching the CLI), or show `crc_byte_order="both"` in the walkthrough. Rewrite the first reply to say what the note says.

### Finding 3 (example mismatch): a JSON frame passed as `packet_text` over MCP fails with a raw pydantic error, so the documented crclink example cannot work through the server

Where: docs/MCP.md:99, the `crc_detect` tool description, and the `packet_text` parameter doc ("or a JSON payload form").

Text: "A CRC wrapped in a JSON **form** is recognised too: pass `{"t":1234,"v":42,"crc":"1352"}` as `packet_text` and the candidate carries `form="json"`".

Why it is wrong: the SDK pre-parses any string argument that looks like a JSON object or array before validation, so the string reaches the tool as a dict and is rejected. The same call works through `call_verb("detect", ...)` and on the CLI, so the feature exists; it just cannot be reached over the surface this sentence documents. The same trap hits `crc_verify(packet_text=...)`, and `crc_compute` / `crc_encode` whenever the text to checksum is itself a JSON object or array.

Evidence (full client and server round trip, mcp 2.3.0):

```text
crc_detect {"packet_text": "{\"t\":1234,\"v\":42,\"crc\":\"1352\"}"}
  -> is_error=True: Error executing tool crc_detect: 1 validation error for crc_detectArguments
     packet_text
       Input should be a valid string [type=string_type, input_value={'t': 1234, 'v': 42, 'crc': '1352'}, input_type=dict]
       For further information visit https://errors.pydantic.dev/2.14/v/string_type
crc_compute {"algorithm": "crc32", "data_text": "[1,2,3]"}
  -> same error, input_type=list
```

Suggested fix: declare the text parameters so the SDK does not pre-parse them. Re-serializing a parsed value is not a safe alternative, since whitespace is part of what the CRC covers. Add a wire-level check for the documented example.

### Finding 4 (misleading): the runtime throughput figure is the best case, presented as true of every algorithm

Where: README.md:133; BENCHMARKS.md:10-16, 58, 120-124; docs/api.md:174; llms.txt:9; the `generic_crc` docstring.

Text: "With the bundled C extension, any of the more than 100 CRCs runs from Python at compiled-C-class throughput on bulk data (~1.7 GB/s on a 1 MiB buffer)". "C speed -- on the order of 1 GB/s for *every* algorithm". "`crcglot._c`, slice-by-8 for *every* algorithm". "the Python build has a fast path for *every* algorithm".

Why it is misleading: the C extension uses slice-by-8 only at width 32 and 64, a single table at the other byte-aligned widths, and a bit-by-bit loop at every non-byte-aligned width (its own header comment says so, `src/crcglot/_c.c:10-14`). By width that is 20 catalogue entries on slice-by-8, 60 on the single table, and 33 on the bit loop. The benchmark measures `crc32` parameters only, which is the best case. A reader sizing a CRC-16 or CAN workload from the README figure is off by 3x to 14x.

Evidence (this box, 1 MiB buffer, `generic_crc`, best of 5):

```text
crc32-iscsi  2,139 MB/s     crc64-xz   1,996 MB/s     (slice-by-8)
crc16-modbus   560 MB/s     crc8         437 MB/s     (single table)
crc15-can      120 MB/s                               (bit-by-bit)
```

Two further inconsistencies in the same claim. The README says "~1.7 GB/s on a 1 MiB buffer ... measured figures are in BENCHMARKS.md", but the table there shows 1,356.1 MB/s for that row. And the table's 1 KiB figure for the C extension is 191.0 MB/s, well under "on the order of 1 GB/s"; my 1 KiB runs gave 198 to 357 MB/s depending on width.

Suggested fix: state the figure per engine: about 1.4 to 2 GB/s for 32 and 64 bit CRCs, about 0.5 GB/s for 8, 16 and 24 bit, about 0.1 GB/s for non-byte-aligned widths, all on large buffers. Remove "slice-by-8 for every algorithm". Make the README number match the table it cites.

### Finding 5 (wrong): `reverse` reports "CRC field: 1 byte(s), big-endian" for a 16-bit little-endian CRC

Where: the `note` of `reverse_packets()`, `crcglot reverse --byte-order big`, and `crc_reverse` with its default byte order.

Text: `matched catalogue: crc16-modbus  [CRC field: 1 byte(s), big-endian]`. The docstring says "the winning split is appended to `note` so you can confirm the boundary it chose", and docs/MCP.md says the layout in `note` "is a fact about the frame layout you need to build the other end".

Why it is wrong: a 16-bit CRC cannot occupy a one-byte field, and these frames carry it little-endian. A user who builds the other end from this note builds the wrong frame. The algorithm name is right; the layout sentence is not.

Evidence: five frames built with `encode(m, "crc16-modbus", endianness="little")`:

```text
$ crcglot reverse --byte-order big --hex 5057523a31322e34305656ae --hex 544d503a34382e3143dc09 \
    --hex 52504d3a3030313435306ca7 --hex 5354413a4f4b7d82 --hex 5057523a31322e333856e0af
crc16-modbus
--custom width=16 poly=0x8005 init=0xFFFF refin=true refout=true xorout=0x0
note: matched catalogue: crc16-modbus  [CRC field: 1 byte(s), big-endian]
```

With `--byte-order both` (the CLI default) the note correctly says `2 byte(s), little-endian`. Because `crc_reverse` defaults to `big`, the MCP surface gives the wrong note by default (`call_verb("reverse", packets=...)` returns it).

Suggested fix: when the catalogue tier matches, report the field size and byte order of the match that was found, not of the split loop's current iteration; or omit the bracket when the match came from a different reading than the one being reported.

### Finding 6 (stale): `crcglot credits` says reveng is the "source of 70 of crcglot's 72 catalogue entries"; the README says the same content covers "every catalogue entry"

Where: `crcglot credits`, `crc_credits`, `crcglot.ATTRIBUTION`, `crcglot.ACKNOWLEDGMENTS[0]["role"]` (`src/crcglot/attribution.py:23,50`); README.md:151 and 155.

Text: credits: "source of 70 of crcglot's 72 catalogue entries". README: "the source of the more than 100 parameter sets, descriptions, and check values every catalogue entry in crcglot is derived from", followed by "`crcglot credits` prints this same content in the terminal".

Why it is wrong: the catalogue has 113 entries, 111 with `source == "reveng"`. The credits count is 41 entries out of date. The README's "every catalogue entry" is false for the two BACnet entries, and the two texts that are said to be the same disagree with each other. Related overstatements of the same fact: docs/api.md:80 ("`ALGORITHMS`: the reveng CRC catalogue"), llms.txt:3 ("100+ reveng algorithms") and llms.txt:11 ("execution-verified against the reveng catalogue"), docs/verification/index.md:64 ("checks every algorithm in the reveng catalogue", which is also false in the other direction: reveng's CRC-40/GSM and CRC-82/DARC are not in crcglot), the `crc_list` description ("from the reveng catalogue"), and the `crc_generate` description ("a `_self_test()` against the reveng canonical vector", which also understates the four-vector self-test the other docs describe). The descriptions are crcglot's own wording, not reveng's (see Finding 8).

Evidence: `len(ALGORITHMS) == 113`; sources `{'reveng': 111, 'ietf:draft-lynn-6lo-rfc8163-bis-01': 2}`.

Suggested fix: compute the credits count from the catalogue at import time. Say "all but two" (or "nearly every") in the README and name the exceptions' source.

### Finding 7 (stale): nine languages, where there are eleven

Where and text, each checked against `list(LANGUAGES)` (11 entries):

- `crcglot --help`: "Verified CRC source-code generator for C, C#, Go, Java, Python, Rust, TypeScript, Verilog, and VHDL." (`src/crcglot/cli.py:886`). Lua and Zig are missing from the first sentence a CLI user reads, while the subcommand list below it includes both.
- llms.txt:22 and docs/index.md:5: "the nine generators".
- docs/ARCHITECTURE.md:10: "**Languages** (nine)", four lines above "We support eleven languages".
- docs/verification/index.md:14 "Nine toolchains must interpret the same parameter set identically"; :28 "generated and executed in nine languages"; :32 the toolchain list "gcc, rustc, go, dotnet, javac + java, tsx, iverilog, and ghdl" omits zig and lua, though the table below it lists both.
- `LanguageInfo` docstring: `code` lists eight codes (no java, lua, zig); `default_naming` omits Lua and Zig.
- docs/generated-code.md:63: "C, Rust, Python, Verilog, and VHDL get `snake_case`" omits Lua, which the table below lists as snake.
- `crc_generate` description: "'slice8' (8 tables, fastest, width 32/64 only, not on Python / Verilog / VHDL)". Lua has no slice8 either.
- BENCHMARKS.md:152-162 ("Toolchain (this run)") has no row for zig or lua, though both have result rows; the script builds Zig with `ReleaseFast` (`scripts/benchmark.py:640`). BENCHMARKS.md:71-73 sorts "C, Rust, Go", "Java, C#, TypeScript" and "Python" into bands and leaves Zig and Lua out.

Why it matters: these are the claims a reader uses to decide whether their target is supported and verified. The verification page in particular understates its own coverage.

Suggested fix: derive the counts and lists from `LANGUAGES` where the text is generated (CLI help, tool descriptions, benchmark template), and sweep the rest with `grep -rniE "\bnine\b"`.

### Finding 8 (wrong): catalogue descriptions and CRC facts that are false against reveng and against crcglot's own catalogue

Where: the `desc` field shown by `crcglot list`, `crcglot info`, `crc_list`, `crc_info`, and the MCP server instructions and `design-a-crc` prompt.

- `crc8` (`catalogue.py:709`): "ITU-T I.432.1 (ATM HEC), ISDN". reveng calls these parameters CRC-8/SMBUS and attaches the ATM HEC to CRC-8/I-432-1, which has `xorout=0x55`. A user who picks `crc8` for an ATM header gets values that differ from the HEC by 0x55. SMBus, the use reveng does cite, is not mentioned.
- `crc8-i-432-1` (`:819`): "ITU-T I.432.1 ATM HEC (alt init)". It differs from `crc8` in `xorout` (0x55 against 0x00), not `init` (both 0x00), as `crcglot info` shows.
- `crc16-dds-110` (`:1134`): "ELV DDS-110 weather station". reveng: "Used in the ELV DDS 110 function generator."
- `crc16-cms` (`:1123`): "CMS (RPM package format)". reveng's citation is the CERN CMS Online Software (XDAQ) event builder.
- `crc24-flexray-a` / `-b` (`:1478`, `:1489`): "FlexRay header CRC (preset A / B)". The FlexRay header CRC is the 11-bit one: reveng's CRC-11/FLEXRAY codewords are 20 header bits plus 11 CRC bits, and its CRC-24 entries say "Channels A and B have different initial vectors to prevent frames crossing channels", which is the frame CRC. I am relying on the codeword shapes here; reveng does not use the words "header" or "frame".
- `crc16-usb` (`:1420`): "USB token / data packet CRC", while `crc5-usb` is described as "USB token/SOF packets". Both cannot be the token CRC; the 16-bit one protects data packets.
- MCP server instructions and `design-a-crc` prompt (`src/crcglot/mcp/server.py:110,179`): "this is why XMODEM, Modbus, and CAN are 16-bit", echoed in docs/MCP.md:178 ("crc16 for small framed or serial protocols à la XMODEM / Modbus / CAN"). CAN's CRC is 15 bits, as the README's own catalogue paragraph says ("CAN (CRC-15)") and as reveng's CRC-15/CAN entry cites from the CAN 2.0 specification. This sentence is shipped to every connected assistant as guidance.

Two descriptions I could not support from reveng's notes and would re-check: `crc64-ms` "Microsoft (jhash.c)" (reveng cites MS-FCIADS and AppID hashes) and `crc16-lj1200` "LJ1200 telemetry" (reveng: "Used in the LoJack vehicle tracking system").

Suggested fix: correct the seven strings; add reveng's own name (for example "SMBus PEC") where the crcglot key drops it.

### Finding 9 (wrong): CLI messages that state something false

Each is the exact output of the command shown.

- `crcglot c crc32 --small --fast` prints `Error: --small, --fast are mutually exclusive -- pick one variant selector (or none for the default bit-by-bit).` The default is `--fast`, as every doc says (`src/crcglot/cli.py:692`).
- `crcglot verilog crc32 --slice8` (same for `vhdl`) prints `Note: --slice8 is not implemented for verilog; using --table instead.` and then `Error: variant='table' is not supported by this generator; it offers bitwise`, exit 2. The note promises a fallback that the next line refuses. The option help says "python / unsupported fall back to --table".
- `crcglot c` prints `Error: usage: crcglot c <algorithm> [<algorithm>...] [--table|--slice8] [file=STEM] [symbol=NAME]`. It omits `--small`, `--fast` and `name=`, the three things the docs tell a user to reach for first. The `tokens` help has the same gap ("Plus optional file=STEM and symbol=NAME").
- `crcglot verify crc99 --hex 31` prints `... (crcglot.ALGORITHMS lists every entry, with parameters)`. That is the Python hint. Every other CLI verb I tried (`info`, `vectors`, `encode`, `compute`, the generators) says `run 'crcglot list' ...`.
- `crcglot c --custom width=8 poly=7 bogus=1` prints `Error: --custom takes raw parameters, not algorithm names (got bogus=1).` `bogus=1` is a misspelled parameter, not an algorithm name, and the message does not list the valid parameters.
- The subcommand summaries read "Generate CSHARP source code", "Generate TYPESCRIPT source code": an upper-cased dispatch key where `LanguageInfo.display_name` ("C#", "TypeScript") exists.

Suggested fix: correct the strings; make the `--slice8` fallback go to the fastest variant the target has, or reject it without the note.

### Finding 10 (wrong): docs/cli.md describes behavior the CLI does not have

- **Exit codes** (docs/cli.md:24 and :38): "`1` on no-match/unknown name, `2` on invalid invocation" and, for `info`, "Exit 1 on unknown name." `crcglot info crc99` exits 2, as does every other unknown-algorithm path. The page's own `vectors` section says "Exit 2 on unknown name", so two sibling sections disagree and the summary sides with the wrong one. A script that tests `$? -eq 1` for "unknown name" never fires.
- **Bundles and `name=`** (docs/cli.md:223): "`name=` and `symbol=` rename a single CRC, so both are rejected with more than one algorithm". `symbol=` is rejected. `crcglot c crc32 crc8 name=foo` exits 0 and ignores `name=` without a word. The `crc_generate` description and parameter doc say the same ("single CRC only", "(single algorithm)"), but `call_verb("generate", language="rust", algorithm="crc32 crc8", name="checks")` returns `checks.rs`, and the `LanguageInfo.generate_files` docstring says `name` is "Valid for a single CRC and for a bundle". Three texts, two stories; the docstring is the true one.
- **`--fast`** (docs/cli.md:213 and the `--fast` help): "slice-by-8 for width 32/64 on compiled targets, table-driven otherwise". For the 15 sub-byte entries `--fast` gives bit-by-bit on every target (`crcglot c crc5-usb --fast` stamps `variant: bitwise`), and on Verilog and VHDL it is always bit-by-bit.
- **Sub-byte `--table`**: the `LanguageInfo.variants_for_width` docstring says `"table"` is excluded below width 8 and "The generators raise `ValueError` for an excluded variant". `crcglot c crc5-usb --table` and `generate_c("crc5-usb", variant="table")` both succeed and emit a table variant, while `crc_generate` rejects the same request. I did not execute that output; whether it is correct is for the generated-code reviewer. The docstring is false either way, and the CLI and MCP disagree.
- **`--slice8 python`** (docs/cli.md:230): "silently falls back to `--table` (...; stderr warns)". It is one or the other. It prints `Note: --slice8 is slower than --table in CPython (measured 0.79x); using --table instead.`
- **Table sizes** (docs/cli.md:225): "the 1 KiB table is fine but slice-by-8's 8 KiB isn't" is the 32-bit case; at width 64 the two are 2 KiB and 16 KiB.
- docs/cli.md:3 ends with a colon that introduces nothing ("Every crcglot capability is a subcommand of the form `crcglot <command> [options...]`:" followed by an unrelated paragraph).

### Finding 11 (embarrassing polish): errors that leak tracebacks or raw stdlib messages, and inputs that are silently accepted

The project's rule is that a user recovers without reading the docs and that no raw stdlib message reaches them. These do not meet it.

**CLI tracebacks** (each exits 1, which docs/cli.md defines as "no match"):

```text
crcglot encode crc32 x --fmt '{nope}'        -> Traceback ... KeyError: 'nope'
crcglot encode crc32 x --encoding utf-99     -> Traceback ... LookupError: unknown encoding: utf-99   (also compute, detect --text)
crcglot compute crc32 "é" --encoding ascii   -> Traceback ... UnicodeEncodeError
crcglot reverse --hex 0102 --crc-bytes 99    -> Traceback ... ValueError: packet of length 2 is too short for a 99-byte CRC plus a message
```

The last one has a good message; it is just not caught.

**MCP errors with no message at all:** `crc_compute(encoding="utf-99")` and `crc_encode(fmt="{nope}")` return only `Error executing tool crc_compute` / `crc_encode`.

**Raw stdlib text:**

```text
crc_reverse(packets=["zz"])       -> packets[0]: packet_hex contains non-hex characters: non-hexadecimal number found in fromhex() arg at position 0
crc_compute(data_b64="not base64!!") -> data_b64 not valid base64: Only base64 data is allowed
generic_crc(b"abc", "crc32")      -> AttributeError: 'str' object has no attribute 'width'      (also generic_crc_many)
generic_crc("abc", info)          -> TypeError: memoryview: a bytes-like object is required, not 'str'
encode("x", "crc32")              -> TypeError: string argument without an encoding
encode_text(b"x", "crc32")        -> AttributeError: 'bytes' object has no attribute 'encode'
encode(b"x", "crc32", endianness="middle") -> ValueError: byteorder must be either 'little' or 'big'
     (same text from detect(endian=...), identify_trailer(endian=...), reverse_packets(crc_byte_order=...); the parameter is never called "byteorder")
Crc(width="8", ...) / custom_algorithm(width=8, poly="0x07") -> TypeError: '<=' not supported between instances of 'int' and 'str'
detect(b"abc", mode="octal")      -> TypeError: text mode requires str packets; got bytes       (the mode is the mistake, not the packet)
```

Passing a catalogue name to `generic_crc` is the mistake the README invites, since it introduces `generic_crc(data, crc)` without saying `crc` is not a name.

**Bare `KeyError`:** `variant_info("fast")`, `naming_info("kebab")`, `format_info("x")`, `trailer_info("crc32")` and `crcglot.comments.style_info("x")` raise `KeyError: 'fast'` and so on, with no list of valid names. Their docstrings document `KeyError`, so the docs are accurate, but the sibling lookups `verb_info` and `terminator_info` raise `CrcglotError` subclasses that list the vocabulary, and the project's own rule says a bad lookup key at a public boundary is never a bare `KeyError`.

**Silently accepted:**

- `crc_compute(custom_params={"width": 8, "poly": 7, "refin": "maybe"})` computes with `refin=True`. `custom_params={"width": 8, "poly": 7, "bogus": 1}` ignores the unknown key, so a misspelled `xor_out` yields a confident wrong CRC. The CLI rejects both.
- `crcglot detect --hex zz11` prints `No match.` while `crcglot reverse --hex zz` says `invalid hex string 'zz'`. `crcglot detect` with no input at all also prints `No match.` and exits 1.
- `crcglot detect --hex A --hex B` uses only the last frame; `reverse` documents the flag as repeatable, `detect` does not say it is not.
- `crcglot c crc32 width=8` ignores the stray token.
- `compute(123, "crc32")` returns the CRC of 123 zero bytes.
- `generate_c("crc99")`, `LANGUAGES["c"].generator("crc99")` and the other `generate_<lang>` wrappers return `None` for an unknown name. Only `generate_python` documents that. The README's `header, source = LANGUAGES["c"].generator("crc32")` pattern turns a typo into `TypeError: cannot unpack non-iterable NoneType`.

**Stale message:** `crc_detect()` with no packet says `must supply exactly one of packet_hex / packet_text / packet_b64`, leaving out `packets`, the form the tool description calls "STRONGLY PREFERRED".

**`Raises:` sections that are incomplete:** `Crc` documents only the width check but also raises for `poly`, `init` and `xorout` out of range; `detect`, `encode` and `reverse_packets` do not mention the `ValueError` for a bad byte-order argument.

### Finding 12 (stale): docs/MCP.md statements that no longer match the server

- docs/MCP.md:149: "`crc_generate(language, algorithm, variant="bitwise", ...)`". The default is `auto` (the fastest valid variant), and `auto` is not mentioned anywhere on the page. The server instructions say the opposite of the heading: "it defaults to the FASTEST implementation".
- docs/MCP.md:73: "One prompt, `design-a-crc`." The server registers two: `design-a-crc` and `generate-crc-code`.
- docs/MCP.md:229, under "What's deliberately *not* here (v1)": "**Prompts**: ... adding a workflow prompt is discovery cost for zero lift." The same page documents a prompt 50 lines earlier. In the same list, "**Custom polynomial design**: crcglot serves the existing catalogue" sits oddly beside `custom_params` on five tools.
- docs/MCP.md:44-50, the "mcp-cli (smoke test)": `uv tool run --from mcp mcp-cli --command ... --tool ... --args ...`. The `mcp` distribution (2.3.0, the version the extra requires) installs one console script, `mcp`; there is no `mcp-cli` in it, so the command cannot run as written.
- docs/MCP.md:223: "**`crcglot-mcp: command not found`**: the `[mcp]` extra wasn't installed." The `crcglot-mcp` script is declared unconditionally in `[project.scripts]`, so it exists without the extra; what a user without the extra sees is the message from `crcglot.mcp.main` ("crcglot-mcp needs the MCP SDK ..."), which line 21 of the same page describes correctly.
- docs/MCP.md:225 quotes an error as `variant=slice8 is not valid for language=python at width=...`. The real text is `variant='slice8' is not valid for 'crc32' (width 32) in language='python'; valid here: ['bitwise', 'table']`.
- docs/MCP.md:77: "Each tool maps to the `crcglot` CLI subcommand of the same name (minus the `crc_` prefix)". `crc_self_test_vectors` maps to `vectors`, `crc_identify_trailer` to `identify`, and `crc_generate` to eleven language subcommands.
- The `crcglot://variants.json` resource description says "for the four catalogue widths". The catalogue has 20 distinct widths (3 through 64); the resource covers 8, 16, 32 and 64 only, so a client cannot learn from it that `table` is unavailable at width 5. docs/MCP.md words this correctly ("for widths 8/16/32/64").
- The `crcglot://languages.json` description lists "code, display_name, extensions, supported variants, and emoji" and omits `comment_styles`, `naming` and `default_naming`, which the resource does carry and docs/generated-code.md relies on.
- docs/MCP.md:127 has a run-on: "Returns `{...}` comparing `expected` vs `actual` shows *how* a bad frame is wrong."
- The `design-a-crc` prompt's "default" bullet is garbled where a variant description was spliced in: "the default (leave variant unset = auto, the fastest the target supports): One 256-entry lookup table; ~10x faster than bit-by-bit, or slice-by-8 on a 32/64-bit compiled target."

### Finding 13 (misleading): "~10x" speedups that the project's own benchmark table does not show

Where: `variant_info("table").description` ("One 256-entry lookup table; ~10x faster than bit-by-bit."), which is printed in EXAMPLES.md above every table-driven block and in the `design-a-crc` prompt; the `generate_c_from_entry` docstring ("`"table"` ... ~10x faster than bitwise", "`"slice8"` (8 tables, ~10x faster than `"table"` for large buffers"); the `generate_python` docstring ("~10x faster").

Evidence, from BENCHMARKS.md at 1 MiB: table over bit-by-bit is 3.1x in C, 0.9x in Rust, 4.9x in Java, 4.6x in Zig, 3.8x in TypeScript, 3.1x in Lua, 6x in Python, and reaches 10x or more only in Go (15x) and C# (14x). Slice-by-8 over table in C, the language whose docstring makes the claim, is 4.2x.

Why it matters: this is the one number a UI shows next to the variant dropdown. It is the best case of nine.

Suggested fix: "typically 3x to 15x faster than bit-by-bit, depending on the compiler" for table; "about 2x to 4x over table on large buffers" for slice-by-8; or drop the numbers and link the benchmark.

### Finding 14 (wrong): docs/api.md and BENCHMARKS.md contradict each other, and BENCHMARKS.md contradicts its own table

- docs/api.md:249: "Across the generated languages the per-variant trend is monotonic (`bit-by-bit < table < slice-by-8`)". BENCHMARKS.md:84: "**table-driven vs bit-by-bit is NOT monotonic.**" The table agrees with BENCHMARKS.md: Rust bit-by-bit is 408.8 / 429.7 MB/s and Rust table-driven is 378.4 / 387.8.
- BENCHMARKS.md:135-137: "slice-by-8 > table > bit ... For AOT C / Rust at `-O3` ... it holds". For Rust it does not hold in the table above it, for the reason the page gives 50 lines earlier.
- BENCHMARKS.md:103: "e.g. Java table-driven drops from 1 KiB to 1 MiB". The table shows it rising, 306.4 to 407.0. (Java slice-by-8 is the row that drops, 1,153.9 to 925.5.) The next sentence, "Overhead-bound runtimes (C#, Python) show the opposite", holds for C# but Python is flat (4.9 to 4.8).
- BENCHMARKS.md:139-143 advises "default to table-driven" for managed runtimes. crcglot's own default for C#, Java and TypeScript at width 32 and 64 is slice-by-8, and nothing on the page or in docs/cli.md tells the reader that the tool's default and the benchmark's advice differ.
- The method described (median of 3 runs, 500 ms or 3 iterations minimum, 1 KiB and 1 MiB, the listed compiler flags) does match `scripts/benchmark.py`, apart from the missing Zig and Lua rows in Finding 7.

The prose is a fixed template inside the script while the numbers are regenerated, which is how the two drifted.

### Finding 15 (example mismatch): examples whose printed output is not what the code prints

- docs/api.md:47-63, the `LANGUAGES` loop: the page shows Zig and Lua last and the extension column padded. The loop prints in registry order (Lua fifth, Zig last) and unpadded, for example `🌙 Lua         ('.lua',)  ['bitwise', 'table']` between Java and Python.
- docs/api.md:137: `# → SelfTestVectors(empty=0x0, check=0xCBF43926, all_bytes=0x29058C73, binary_1k=0x6D4552DB)`. The repr is decimal: `SelfTestVectors(empty=0, check=3421780262, all_bytes=688229491, binary_1k=1833259739)`.
- docs/generated-code.md:37-41: the `comment_styles_for_language` output is shown in aligned columns; `print(s.name, "|", s.label, "|", s.description)` prints `plain | Plain | Human-readable ...`.
- `suggest_algorithms` docstring (public API): `suggest_algorithms("crc16-modbsu")` is shown returning `['crc16-modbus']`; it returns `['crc16-modbus', 'crc16-cms', 'crc16-xmodem']`. The prose above it says the fuzzy tier maps that typo to one name.
- `crcglot.comments.registry.styles_for_language` docstring: `styles_for_language("python")` is shown as `('plain', 'google')`; it returns `('plain', 'google', 'numpy', 'rest')`.
- `LanguageInfo.format_name` docstring: "(`my_crcs` and `MyCrcs` both yield `Mycrcs`)". `LANGUAGES["java"].format_filename("my_crcs")` is `'MyCrcs'`; only the already-cased input collapses to `'Mycrcs'`.

These two doctest failures are the only ones among 208 examples, so wiring `doctest` into the fast suite would keep the rest true.

### Finding 16 (stale): llms.txt and docs/index.md describe an older product

- llms.txt:25: "Examples gallery: the actual generated source for `crc32` across every language x variant." EXAMPLES.md is three tours on `crc16-ibm-sdlc` and `crc32-bzip2`, and says so in its first screen; `crc32` is not in it.
- llms.txt:23 lists three resources and omits `crcglot://verbs.json`, which the README and docs/MCP.md list and the paragraph above it describes.
- llms.txt:22 says "every subcommand" and omits `vectors`. docs/index.md:5 says "every subcommand" and omits `vectors`, `reverse`, `verify`, `version` and `credits`.
- The `encode` and `encode_match` docstrings point to `:func:crcglot.detect.detect`. There is no `crcglot.detect` module; `crcglot.detect` is the function.
- The `generic_crc` docstring sends batch users to the private `crcglot._c.c_crc_many`. The public `generic_crc_many` exists and is what docs/api.md recommends.
- The advisory printed by `crcglot python ...` recommends `crcglot.encode_int(data, name)`. It works, but the README and docs/api.md present `compute(data, name)` as "the everyday form" and describe `encode_int` nowhere.

### Finding 17 (misleading): smaller claims that need a charitable reading

- docs/api.md:3: "the package root is the only import surface you need: `from crcglot import ...` covers all of it." The same page, and docs/generated-code.md, then use `crcglot.comments.ProvInfo`, `build_prov`, `comment_styles_for_language` and `COMMENT_STYLES`. None of these is importable from the root (`crcglot.COMMENT_STYLES` raises `AttributeError`).
- docs/generated-code.md:7: "`plain` ... is the default, and every language also has its idiomatic doc-tool style". The table directly below lists only `plain` for Zig, Lua, Verilog and VHDL.
- docs/certification.md:17: "no allocation, no recursion, fixed-size tables, loops with constant bounds." The `update` loops in the generated C run to the caller's `len` (`while (len >= 8U)`, `while (len > 0U)`). Only the table builds and the self-test have constant bounds. On a page written for reviewers who check exactly this, say "loops bounded by the input length or by a constant".
- EXAMPLES.md:29: "Verilog and VHDL are bit-by-bit because that is the only form that makes sense in hardware." The generator docstrings give a different reason: "table-driven Verilog deferred, same scope decision as VHDL". One is a claim about hardware, the other about project scope; the second is the accurate one.
- docs/cli.md:144 quotes the `identify` note as "matching no un-keyed digest" on two lines; the tool prints "unkeyed" on one. docs/MCP.md quotes it correctly.
- README.md as the PyPI long description: the published description (read from the PyPI JSON API for 0.33.4) carries ten relative link targets such as `docs/MCP.md`, `docs/cli.md`, `EXAMPLES.md` and `llms.txt`. PyPI hosts none of those files. I could not load the rendered project page to watch a link fail (PyPI answered my scripted requests with its browser-challenge page), so this one is reported from the description text, not from a failed click. Absolute GitHub URLs in the README would settle it on both sites.

## Bottom line

The numbers crcglot computes held up: 111 catalogue entries match reveng, and every vector and `compute()` result agrees with an oracle built outside the package. The text around those numbers is where this pass found defects, and one of them reaches the arithmetic: `crc8-bacnet` is labelled as the BACnet MS/TP header CRC, is said to be anchored to a catalogue it is not in, and gives the wrong answer on both published BACnet header examples while passing its own check value.

The rest fall into three groups. The MCP documentation promises things the server does not do with its documented defaults (Findings 2, 3 and 12). The performance and count claims describe the best case or an older release (Findings 4, 6, 7, 13 and 14). And the error paths outside the well-built unknown-algorithm message still leak tracebacks, raw stdlib text, or nothing at all (Findings 5, 9 and 11). Most are one-line fixes; the stale counts and language lists would stay fixed if they were derived from `LANGUAGES` and `ALGORITHMS`, and the example drift would be caught by running the docstring examples and the docs/MCP.md walkthrough as tests.
