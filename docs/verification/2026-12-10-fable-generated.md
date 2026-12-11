# Verification pass: comments and doc text inside generated code

Reviewed: crcglot 0.33.4 plus unreleased comment changes (branch `doc/streaming-loop-example`, commit 01fa093), on 2026-12-10. Reviewer: Claude Code (Fable 5.2), working as an independent reviewer with no access to the test suite, git history, or earlier verification reports.

## Method

**What was generated.** 572 CLI invocations, 568 of which produced output (the other four are Verilog and VHDL correctly rejecting `--table` and `--slice8`). All went through the CLI (`crcglot <lang> --<variant> --comment=<style> <algorithm> file=<stem>`), never through the Python API.

- CRC-32 in all 11 languages, crossed with every comment style the language offers (C: plain, doxygen; C#: plain, doxygen, docfx; Java: plain, doxygen, javadoc; Python: plain, google, numpy, rest; Rust: plain, rustdoc; Go: plain, godoc; TypeScript: plain, jsdoc; Zig, Lua, Verilog, VHDL: plain) and with `--small`, `--table`, `--slice8` and `--fast`.
- Eleven further shapes in every language and every style, each with `--fast` and `--small`: crc5-usb and crc3-gsm (sub-byte, reflected and not), crc11-flexray, crc12-umts (refin differs from refout), crc16-xmodem and crc32-mpeg-2 (non-reflected, xorout 0), crc64-xz and crc64-go-iso (check value has the high bit set), two `--custom` polynomials (a 16-bit reflected one and a 13-bit one with refin=false, refout=true, non-zero xorout), and a five-algorithm bundle (crc32, crc16-modbus, crc8, crc12-umts, crc64-xz).
- Spot generations for crc8-bacnet and for `symbol=`, `name=` and `--naming` requests.

**Oracle.** A from-scratch bit-at-a-time Rocksoft-model CRC (30 lines of Python, no crcglot import). Before grading anything it had to reproduce the reveng catalogue check value for all 11 catalogue algorithms in the matrix, using parameters typed from the reveng catalogue, and agree with `zlib.crc32` on 200 random inputs. I then fetched the reveng catalogue page (reveng.sourceforge.io/crc-catalogue/all.htm) and confirmed the parameter lines for those entries match what I had typed. For BACnet I used RFC 8163 as the outside reference (details in Finding 1).

**What was executed.** Every example in every comment was extracted mechanically from the generated file and compiled or run verbatim, with only the declarations a reader must supply (the `chunks` collection, `fp`, `msg`, the result variables). Each example's result was compared with the oracle over a 777-byte message split into five chunks, one of them empty. Each file's self-test was run, and each one-shot was compared with the oracle at the check string.

| Target | Toolchain | Doc tool run |
| --- | --- | --- |
| C | gcc 15.2.0 (msys2), `-std=c99 -Wall -Wextra -pedantic` | doxygen 1.16.1 |
| C# | dotnet SDK 9.0.314, `GenerateDocumentationFile=true` | compiler XML-doc warnings, doxygen |
| Go | go 1.26.3: `go test`, `go vet`, `gofmt -l` | `go doc -all` |
| Java | OpenJDK 21.0.11: `javac -Xlint:all` | `javadoc -Xdoclint:all`, doxygen |
| Lua | Lua 5.4.6 | none |
| Python | CPython 3.14.2 | docutils 0.23.1, Sphinx 9.2.0 with autodoc and napoleon |
| Rust | rustc 1.95.0 | `rustdoc`, `rustdoc --test` |
| TypeScript | tsx on Node 24.16.0 | none |
| Verilog | Icarus Verilog 12.0, `-g2012 -Wall` | none |
| VHDL | GHDL 5.1.1, `--std=93` and `--std=08` | none |
| Zig | zig 0.16.0: `zig test`, `zig fmt --check` | none |

**Reproduce blocks.** For 128 single-algorithm files (all CRC-32 cases plus one custom and one crc12-umts case per language and style) I rebuilt the command from nothing but the `Reproduce with crcglot` block and diffed the regenerated output against the file.

**Throughput claim.** I benchmarked the generated Rust, TypeScript and Zig CRC-32 table and slice-by-8 files against each other on this machine (64 to 256 MiB buffers).

**Limits of this pass.** Lua was run on 5.4 only, so "Requires Lua 5.3+" is unchecked on 5.3. I did not run TypeDoc. Only the algorithms listed above were executed; for the rest of the catalogue I read the one-line descriptions that land in the header and compared them with reveng, nothing more. In the non-Python targets I did not separately recompute the all-bytes and 1 KiB self-test constants; they are covered indirectly (the self-test passes and the same function matches the oracle on other inputs), while the Python files' four constants were each compared with the oracle directly.

**Disclosures.** (1) While learning the CLI I ran `crcglot c crc32 file=<absolute path>` from the repo root; crcglot sanitized the path to a bare stem and wrote `crc32.h` and `crc32.c` into the repo root. I deleted those two files immediately and worked from my own folder afterwards. (2) At the end of the pass `git status` shows `tests/test_external_vectors.py` modified. I did not read or write anything under `tests/`; that change came from elsewhere while I was working.

## What holds

- **Every example runs and computes the right CRC.** All streaming examples in file headers and `update` doc comments, in all 11 languages, all styles, all variants and all shapes above, compiled and ran as written and matched the oracle. That includes the C `fread` loop, the Verilog `foreach` over a byte array (iverilog), and the VHDL loop over an array of 16-bit vectors (GHDL in both 93 and 08 modes). The recent fix, the loop in every streaming example, is present everywhere and shows real iteration.
- **Check lines are right.** Every `check: <fn>(data) over "123456789" == 0x...` line names the real one-shot function and carries the reveng check value (or, for the two customs, the oracle's value).
- **Self-tests pass and say what they do.** Every generated self-test returned success on its toolchain. The comment text adapts correctly: four vectors for software targets, two for Verilog and VHDL with the reason stated, one self-computed value for customs with the weaker guarantee stated plainly. The "regenerated with a byte-at-a-time loop, so no big array is embedded" sentence matches the code.
- **`finalize` wording tracks the algorithm.** "Apply the final XOR", "Return the finished CRC; this algorithm applies no final transform" (crc16-xmodem, crc32-mpeg-2, crc11-flexray, crc16-modbus), "Reflect the CRC to produce the final result" (crc12-umts) and "Reflect the CRC and apply the final XOR" (the 13-bit custom) each appear exactly where the parameters call for them.
- **Signedness notes are accurate.** Java's width-32 and width-64 notes and Lua's width-64 note describe the behavior I observed (negative values with the same bit pattern), and the conversion Lua recommends works (`string.format("%u", x)` printed 11051210869376104954 for crc64-xz on Lua 5.4.6). TypeScript returns an unsigned `number` for 32-bit and a `bigint` for 64-bit, so its check line holds as written.
- **State types and widths in the per-function comments** (`uint32_t`, `u16`, `ulong`, "12-bit std_logic_vector", and so on) match the signatures in every file I read.
- **Zig claims hold.** `zig test <file>.zig` runs the embedded test; the functions run at comptime, and the self-test does too once `@setEvalBranchQuota` is raised, as the header says.
- **Lua loading instruction holds** for both `dofile` and `require`.
- **No compiler warnings from the generated code itself.** C is clean under `-Wall -Wextra -pedantic` in all 52 cases; Rust, Java (`-Xlint:all`), Go (`go vet`) and Verilog (`-Wall`) produced no warnings in my harnesses.
- **Function-level docstrings in the Python `rest` and `google` styles render cleanly** in Sphinx; rustdoc builds the `rustdoc` style without warnings; jsdoc and docfx blocks are well formed.
- **Reproduce blocks regenerate catalogue files byte for byte when no `symbol=` was involved.** Passing the block's `symbol:` value back as `name=` reproduced the file in every language (Java aside: its stdout output differed from the file; in the case I diffed by hand the only difference was one trailing newline). Passing it back as `symbol=` reproduced the file in C, C#, Python, Rust, Lua, Verilog and VHDL. The exceptions are in Finding 2.
- **crc32-bacnet's parameters agree with RFC 8163** (reflected polynomial 0xEB31D82E, residue 0x0843323B reproduced by the oracle).

## Findings

### Finding 1 (wrong): the crc8-bacnet file says it is the BACnet MS/TP header CRC from reveng, and it computes a different CRC

**Where.** Any `crcglot <lang> crc8-bacnet`, for example `crcglot python crc8-bacnet`. Header line 1, the Parameters line, and the "Generated by" line. Source: `src/crcglot/catalogue.py:723-733` (parameters and description), `src/crcglot/comments/base.py:160` (attribution line).

**Text.**

```text
crc8-bacnet -- BACnet MS/TP frame header (X^8 + X + 1; ANSI/ASHRAE 135 Annex G.1)
Parameters: width=8, poly=0x03, init=0xFF, refin=true, refout=true, xorout=0xFF.
...
Generated by crcglot from reveng/crc8-bacnet -- a verified reference implementation.
```

and, on the self-test: "The references come from two independent engines that had to agree."

**Why it is wrong.** Three separate claims fail.

1. The code does not compute the BACnet header CRC. RFC 8163 Appendix D publishes a decoded MS/TP frame, `55 ff 22 01 02 02 19 1c`, and labels 0x1c "Header CRC [correct]" over the five header octets `22 01 02 02 19`. The generated file returns 0x0E for those octets. The header CRC polynomial is X^8 + X^7 + 1; in the Rocksoft model that is poly=0x81 with refin=refout=true, init=0xFF, xorout=0xFF, and the oracle with those parameters returns 0x1C. The catalogue's poly=0x03 with refin=true is the mirror-image polynomial. The Annex G.1 routine as I know it (`crc ^ (crc<<1) ^ ... ^ (crc<<7)`, then `(crc & 0xfe) ^ ((crc>>8) & 1)`) agrees with poly=0x81 on 300 random inputs and with poly=0x03 on 8 of 299. That routine is quoted from memory, so treat the RFC 8163 frame as the outside reference (one published frame) and the routine as corroboration.
2. The two parameter sets happen to share the check value 0x89 over "123456789", which is why the check anchor did not expose it. They differ on the all-bytes vector (0x4C embedded, 0xB9 for poly=0x81), so the self-test passes while enforcing the wrong algorithm, and "two independent engines that had to agree" only means two engines were handed the same parameters.
3. "from reveng/crc8-bacnet" is false by crcglot's own record. `crcglot info crc8-bacnet` reports `source: ietf:draft-lynn-6lo-rfc8163-bis-01`, and the reveng catalogue page has no BACNET entry. The attribution line is emitted for every non-custom algorithm regardless of its `source`, so crc32-bacnet carries the same false "from reveng" line (its parameters are right).

**Evidence.**

```text
$ printf '\x22\x01\x02\x02\x19' | crcglot compute crc8-bacnet --binary --hex
0x0E
generated crc8_bacnet.py: crc8_bacnet_self_test() -> True
generated crc8_bacnet(bytes([0x22,1,2,2,0x19])) -> 0xe     RFC 8163 App. D: 0x1c
oracle poly=0x03: 0x0e    oracle poly=0x81: 0x1c
```

**Suggested fix.** Change crc8-bacnet to poly=0x81 and regenerate its vectors; add the RFC 8163 Appendix D header as a pinned external vector; correct the description to X^8 + X^7 + 1. Make the attribution line read the entry's `source` instead of hardcoding "reveng". A user who generated this file for BACnet interop today has code that rejects nearly every valid frame.

### Finding 2 (wrong): the `Reproduce with crcglot` block does not identify the request when `symbol=` is used, and its `symbol:` field is not the CLI's `symbol=`

**Where.** Every generated file; source `src/crcglot/comments/base.py:131-143`. Also the linkable `crcglot_provenance_t` record in C.

**Text.**

```text
Reproduce with crcglot:
    version:   0.33.4
    algorithm: crc32
    target:    go
    variant:   slice8
    comment:   plain
    symbol:    crc32
    naming:    pascal
```

**Why it is wrong.**

- Two different files carry this identical block. `crcglot go crc32` emits `Crc32Update`; `crcglot go crc32 symbol=crc32` emits `crc32_update`. `diff` of the two blocks prints nothing, while `cmp` of the files differs from line 3 on. The block cannot tell a reader which request made the file, and "naming: pascal" is false for the second file.
- The same happens in C: `crcglot c --naming pascal crc32 symbol=my_crc` emits `my_crc_update` while both the comment block and the linked record say pascal (`.naming = "pascal"`). Firmware that reports the record over a diagnostic channel reports a naming convention the binary does not use.
- A reader who feeds `symbol: crc32` back as `symbol=crc32` gets a different file in every Go, TypeScript and Zig case I replayed, and an error in Java ("symbol= is not used for Java") even though the Java block prints a `symbol:` line. For customs, `symbol=` fails to reproduce in every language (line 1 comes back as `crc_custom -- ...`). Feeding the value back as `name=` reproduces the file everywhere. The field means "base name"; the CLI token of the same name means "verbatim identifier".
- `variant: bitwise` has no flag of that name; the flag is `--small`.
- For customs the block says `algorithm: custom`; the parameters needed to reproduce live in the Parameters line in a different format, and the C linkable record carries no parameters at all, so at runtime it identifies nothing beyond "custom".
- In a bundle each block reproduces a single-algorithm file, not the bundle, and the Go bundle has only one block (Finding 3).

**Suggested fix.** Either print the literal command line (`crcglot go --slice8 --comment=plain --naming=pascal crc32`), or rename the field to `name:` and add a distinct `symbol:` line only when `symbol=` was given, with `naming:` omitted or marked as bypassed in that case. Print the flag name for the variant. For customs, put the six parameters in the block and in the C record.

### Finding 3 (wrong): a Go bundle keeps the header of the first algorithm only

**Where.** `crcglot go crc32 crc16-modbus crc8 crc12-umts crc64-xz file=bundle` (both styles, both variants). Source: `src/crcglot/lang/go.py:318-341` (`combine_go` keeps the first output intact and appends only what follows `package crc` in the rest).

**Text.** The file opens with

```text
// crc32 -- ISO 3309, ITU-T V.42, Ethernet, PKZIP, PNG
// Parameters: width=32, poly=0x04C11DB7, ...
// check: Crc32(data) over "123456789" == 0xCBF43926
...
//     algorithm: crc32
//     variant:   slice8
```

and contains five CRCs.

**Why it is wrong.** `grep -c "Parameters:" bundle.go` prints 1. The parameters, check value, streaming example and Reproduce block of crc16-modbus, crc8, crc12-umts and crc64-xz are absent, the file presents itself as "crc32", and `variant: slice8` is false for the three table-driven members. Every other language keeps all five headers. The project's docs say every file header carries the block for the resolved request.

**Suggested fix.** Carry each algorithm's banner into the body as an ordinary comment ahead of its first declaration, as the other targets do.

### Finding 4 (wrong): the catalogue description on line 1 misidentifies crc8, crc8-i-432-1 and crc16-usb

**Where.** Line 1 of every file generated for these algorithms. Source: `src/crcglot/catalogue.py:709`, `:819`, `:1420`, `:562`.

| Algorithm | Line 1 says | Reference |
| --- | --- | --- |
| crc8 (poly 0x07, xorout 0x00, check 0xF4) | "ITU-T I.432.1 (ATM HEC), ISDN" | reveng names these parameters CRC-8/SMBUS (alias CRC-8) and cites the SMBus specification. The I.432.1 HEC is the xorout=0x55 entry, CRC-8/I-432-1. |
| crc8-i-432-1 (xorout 0x55) | "ITU-T I.432.1 ATM HEC (alt init)" | It differs from crc8 in xorout, not init; both have init=0x00. |
| crc16-usb | "USB token / data packet CRC" | USB token packets carry CRC-5 (crcglot's own crc5-usb says "USB token/SOF packets"); CRC-16 protects data packets. Stated from the USB specification as I know it; reveng's note for CRC-16/USB does not say. |
| crc4-g-704 | "ITU-T G.704 E1/T1 framing" | G.704's CRC-4 belongs to the 2048 kbit/s (E1) multiframe; the 1544 kbit/s (T1) extended superframe uses CRC-6, the separate crc6-g-704 entry. Lower confidence than the others; stated from the standard as I know it, not fetched. |

**Why it matters.** The bundle I generated puts "crc8 -- ITU-T I.432.1 (ATM HEC), ISDN" at the top of code that fails ATM header checks, because the 0x55 coset is missing. A reader choosing between `crc8` and `crc8-i-432-1` by description is steered to the wrong one.

**Suggested fix.** crc8: "SMBus PEC (CRC-8/SMBUS)". crc8-i-432-1: "ITU-T I.432.1 ATM HEC (xorout 0x55)". crc16-usb: "USB data packet CRC". crc4-g-704: "ITU-T G.704 E1 CRC-4 multiframe".

### Finding 5 (misleading): "~10x throughput vs a plain table" on slice-by-8 files is about three times too high, and appears in only three of seven languages

**Where.** `crcglot rust crc32`, `crcglot typescript crc32`, `crcglot zig crc32` (and every other width-32/64 slice-by-8 file in those three languages). Source: `src/crcglot/lang/rust.py:514`, `typescript.py:542`, `zig.py:530`.

**Text.** "Variant: slice-by-8 (8 tables, ~10x throughput vs a plain table for large buffers)."

**Why it is wrong.** Measured on the generated CRC-32 files on this machine, large buffers, release builds:

| Language | table | slice-by-8 | ratio |
| --- | --- | --- | --- |
| Rust (`rustc -O`, 256 MiB, 3 rounds) | 315 to 326 MB/s | 916 to 1317 MB/s | 2.8x to 4.1x |
| TypeScript (tsx, 64 MiB, 4 rounds) | 27 to 67 MB/s | 131 to 190 MB/s | 2.7x to 5.0x |
| Zig (`ReleaseFast`, 8 passes over 128 MiB) | about 245 to 300 MB/s | about 1000 to 1180 MB/s | 3.8x to 4.3x |

Other work was running on the machine during the Rust and TypeScript runs, so the absolute numbers are noisy, but no round came near 10x. The project's own BENCHMARKS.md table gives 2.8x (Rust), 3.3x (TypeScript) and 3.6x (Zig) at 1 MiB. The C, C#, Go and Java slice-by-8 files carry no such line at all, so sibling files disagree about whether to make the claim.

**Suggested fix.** "about 3x to 4x a single table on large buffers", or drop the number and point at BENCHMARKS.md; emit the line in all slice-by-8 targets or in none.

### Finding 6 (wrong): Verilog comments describe a chunked API the file does not have, and misuse "packed"

**Where.** `crcglot verilog crc32` (all Verilog files). Source: `src/crcglot/comments/model.py:374`, `model.py:184`, `src/crcglot/lang/verilog.py:229`.

**Text and why.**

- "One-shot convenience: init + a single update + finalize." The function directly below it loops `foreach (data[i]) s = crc32_update(s, data[i]);`, one `update` per byte, and the file header says so ("update consumes ONE byte per call -- the one-shot wrapper loops over the array for you"). Two comments in the same file contradict each other.
- "call init once, then update once per chunk in message order ... How the message is split into chunks does not change the result". In Verilog `update` takes exactly one byte; there are no chunks and no choice of split. The next line ("Consumes one byte per call") corrects it, but the reader has to notice that the paragraph above does not apply. The header's "update may be called any number of times over successive chunks of the message" has the same problem.
- "data: the packed message as a byte-unsigned array." The parameter is `input byte unsigned data[]`, a dynamic array, which in SystemVerilog is an unpacked type. "Packed" is a defined term in the language and means the opposite.

**Suggested fix.** For Verilog: "One-shot convenience: init, one update per byte, finalize."; "call init once, then update once per message byte in order, then finalize once."; "data: the message as a dynamic array of bytes (`byte unsigned data[]`)."

### Finding 7 (rendering): bundle headers collapse to one algorithm, or to a jumble, in the doc tools

**Where and evidence.**

- Java, javadoc style (`crcglot java --comment=javadoc crc32 crc16-modbus crc8 crc12-umts crc64-xz file=Bundle`): five `/** ... */` headers are stacked before the class, and javadoc attaches only the last. The rendered class description for `Bundle` reads "crc64-xz -- XZ file format (LZMA2 streams) Parameters: width=64 ..."; the other four headers do not appear in the HTML.
- Python, all styles: only the first header is the module docstring. `bundle.__doc__` begins "crc32 -- ISO 3309 ..." for a module exporting five CRCs; the other four headers are bare string statements that `help()` and Sphinx never show.
- C, doxygen style: five `@file` blocks in one header merge. The rendered file brief is "crc32 ISO 3309 ... crc64-xz XZ file format ... crc12-umts ... crc8 ... crc16-modbus ..." (in that order), followed by five unlabeled "Parameters:" paragraphs.

**Suggested fix.** Emit one bundle-level header listing the members, and demote each algorithm's banner to a plain section comment (or attach it to that algorithm's first function).

### Finding 8 (rendering): Python `rest`, `numpy` and `google` module docstrings are not valid reStructuredText, and `numpy` renders the return description as a type

**Where.** `crcglot python --comment=rest crc32`, likewise `numpy` and `google`. Source: `src/crcglot/comments/rest.py:5` (the module header is inherited from the plain style), `src/crcglot/comments/numpy.py:30`.

**Evidence.** Sphinx 9.2.0 with autodoc and napoleon, `.. automodule:: crc32`:

```text
rest\crc32.py:docstring of crc32:10: ERROR: Unexpected indentation. [docutils]
rest\crc32.py:docstring of crc32:11: WARNING: Block quote ends without a blank line; unexpected unindent. [docutils]
rest\crc32.py:docstring of crc32:15: ERROR: Unexpected indentation. [docutils]
rest\crc32.py:docstring of crc32:19: ERROR: Unexpected indentation. [docutils]
numpy\crc32.py: the same four
google\crc32.py:docstring of crc32:22: ERROR: Unexpected indentation. [docutils]
```

A project that builds docs with `-W` fails on a file generated in the style named after its doc tool. The function docstrings in the same files are clean, so only the module header needs work (the example needs `::`, and the "Verify:" continuation and the Reproduce block need literal blocks).

In the numpy style the Returns section is written as

```text
Returns
-------
    the updated int state (not yet finalized).
```

and napoleon renders it as "Return type: the updated int state (not yet finalized)." numpydoc expects the type on the unindented line and the description indented below it.

**Suggested fix.** Give `rest` and `numpy` their own module header (as `google` already has), with literal blocks; write numpy returns as `int` followed by an indented description.

### Finding 9 (rendering): doc-tool and compiler warnings on files generated in that tool's own style

- **C#, doxygen style.** The file opens with `/** @file ... */`. The C# compiler treats `/** */` as an XML doc comment, so any project with `GenerateDocumentationFile` gets `Crc32.cs(1,1): warning CS1587: XML comment is not placed on a valid language element`, and the build fails under `TreatWarningsAsErrors`. Seen in every C# doxygen case I built. A plain `/* */` or `//` wrapper for the file block avoids it.
- **C#, docfx style.** The class itself has no `/// <summary>`, so the same build reports `warning CS1591: Missing XML comment for publicly visible type or member 'Crc32'`. The header already holds the text a class summary needs.
- **C, doxygen style.** Default doxygen settings report ten warnings per file: `crcglot_provenance_t`, its seven members, and `<symbol>_provenance` (in both `.h` and `.c`) are undocumented.
- **Java and C#, doxygen style.** `warning: Compound Crc32 is not documented.` The header is a `@file` block, so the class has no description.
- **Java, javadoc style.** The class-level header is one `/** */` block with no `<pre>` or `<p>`; javadoc renders it as a single run-on paragraph in which the streaming example reads `int s = Crc32.crc32Init(); for (byte[] chunk : chunks) { // in message order, e.g. from an InputStream s = Crc32.crc32Update(s, chunk); } int crc = ...` on one line, so the trailing comment appears to swallow the loop body, and the Reproduce block reads "version: 0.33.4 algorithm: crc32 target: java ...". The method-level example is correctly wrapped in `<pre>{@code}`; the header is not. javadoc also warns "use of default constructor, which does not provide a comment" because the utility class has no private constructor.
- **Doxygen, all languages.** The Reproduce block sits inside an `@note` with no `@verbatim`, so its seven lines render as one run-on sentence.

### Finding 10 (misleading): two usage hints leave out what the reader needs to act on them

- **VHDL byte order.** "data: the next chunk of the message as a packed std_logic_vector (length a multiple of 8)" and "Input vectors are packed bytes" (`src/crcglot/lang/vhdl.py:247-265`) never say which end of the vector is the first message byte. By experiment the leftmost eight bits are consumed first (`x"3132"` is "1" then "2"). A reader who packs the first byte into bits 7 downto 0 gets a wrong CRC with no diagnostic. One sentence fixes it: "the leftmost 8 bits are the first message byte".
- **C# and Java "e.g. from a Stream / InputStream".** The example comment reads `foreach (byte[] chunk in chunks) {  // in message order, e.g. from a Stream` (`src/crcglot/lang/csharp.py:617`, `java.py:577`). `Update` takes a whole `byte[]` with no offset or count, and `Stream.Read` and `InputStream.read` routinely fill only part of the buffer. The natural code a reader writes from the hint, `while ((n = stream.Read(buf)) > 0) s = Crc32.Update(s, buf);`, silently includes stale bytes on a short read. The C example shows the read loop with its length; C# and Java should either show the copy (`buf.AsSpan(0, n).ToArray()`, `Arrays.copyOf(buf, n)`) or drop the Stream hint.

### Finding 11 (polish): inconsistencies between sibling texts

- **Custom header, adjacent lines disagree in format.** `odd13 -- Custom CRC-13 (poly=0x1CF5, init=0x1ABC, refin=False, refout=True, xorout=0x155)` is followed by `Parameters: width=13, poly=0x1CF5, init=0x1ABC, refin=false, refout=true, xorout=0x0155.` Python booleans and unpadded hex on line 1, lowercase and padded on line 2 (`src/crcglot/catalogue.py:503-504`). Line 1 adds nothing line 2 lacks.
- **"toolchain ... compiler / endianness mismatch" in interpreted targets.** The Python plain, numpy and rest headers and the Lua and TypeScript headers say "run it once on your toolchain to catch a compiler / endianness mismatch" (`src/crcglot/comments/base.py:183`). The Python google header says "run it once on your interpreter to catch a build / width mismatch" (`google.py:58`). The same file in four styles should give the same advice, and the project's own docs say Python is the one target where the self-test run is not needed.
- **"a verified reference implementation."** The sentence "Generated by crcglot from reveng/crc32 -- a verified reference implementation" reads as if reveng/crc32 were the reference implementation. reveng is a catalogue of parameters, "reveng/crc32" is not a reveng name (reveng calls it CRC-32/ISO-HDLC), and the sentence does not say who verified what. In the HDL files it sits two lines under "Simulator reference ..., not a drop-in synthesizable RTL core". Suggested: "Parameters from the reveng catalogue (CRC-32/ISO-HDLC). Self-test vectors cross-checked by two independent CRC engines."
- **File header visibility differs by style.** In the javadoc and jsdoc styles the file header is a doc comment. In the godoc and rustdoc styles it is a plain `//` block, separated from `package crc` by a blank line in Go and not a `//!` block in Rust, so `go doc` and rustdoc show no package or crate documentation, and the check value and streaming overview are invisible in the tool the style is named for.
- **rustdoc section order.** The calling-contract paragraph and the self-test description are emitted after `# Returns`, so rustdoc renders them as part of the Returns section.
- **godoc parameter lines run together.** `go doc` reflows `// state: ...` and `// data: ...` into one paragraph: "state: running uint32 state (from init or a prior update). data: the next chunk of message bytes."
- **Rust example is `ignore`d.** `rustdoc --test` reports `crc32_update (line 337) ... ignored`, and the rendered docs flag it as untested. With a hidden `# let chunks: [&[u8]; 0] = [];` line it could compile under doctest.

### Outside my surface, noted for the reviewer of crcglot's own docs

- `docs/cli.md` gives the synopsis `<algorithm> [options...] [tokens...]`. `crcglot c crc32 --small file=out` fails with "unrecognized arguments: file=out"; options must come before the algorithm or after all tokens.
- `crcglot --help` describes the tool as generating "C, C#, Go, Java, Python, Rust, TypeScript, Verilog, and VHDL", omitting Lua and Zig.
- `file=` given a path silently keeps only a sanitized stem and writes to the current directory.
- `crcglot verilog --slice8 crc32` reports "variant='table' is not supported", naming a variant the user did not ask for.
- Generated Go is indented with spaces, so `gofmt -l` lists every file (the doc-comment code blocks are among the lines gofmt rewrites).

## Bottom line

The examples, check values, self-test descriptions and per-algorithm `finalize` wording held up under execution in all eleven languages; the recent streaming-loop fix is in place and correct everywhere. The serious defects are in the facts around the code: one catalogue entry (crc8-bacnet) is labeled as a published protocol CRC it does not compute and passes its own self-test, three more headers name the wrong standard or packet type, the Reproduce block cannot distinguish a `symbol=` request and loses four of five algorithms in a Go bundle, and the slice-by-8 speed claim is about three times too high. The remaining findings are rendering and consistency problems that show up as soon as a file is run through the doc tool its comment style is named after.

## Resolution

All eleven findings were fixed on 2026-12-10, the day of the review, except one sub-point of Finding 11, which is declined below with the reason. One commit (e0b562f) landed on the reviewed branch, `doc/streaming-loop-example`; the rest are on `bug/fable-review-findings`, cut from it. Each fix commit cites its finding, and each carries a regression test that fails on the reviewed code unless noted below. None of it is released yet; it ships in the release after 0.33.4. Everything above is left as written at review time.

- **Finding 1 (crc8-bacnet): fixed**, together with Finding 1 of [the text review](2026-12-10-fable-text.md), which found it independently. The entry uses poly 0x81, and the tests pin RFC 8163 Appendix D's header and the Annex G.1 example (bad3580). The origin line reads the entry's `source` (e214078): a reveng entry says "Generated by crcglot; parameters from the reveng CRC catalogue.", and the two BACnet entries name their IETF draft, "(not a reveng catalogue entry)". The self-test doc's "two independent engines that had to agree" is unchanged: it describes how the vectors were computed, and the line above it now says where the parameters come from.
- **Finding 2 (Reproduce block): fixed** (c4b3da7). The block is the version and the exact command that regenerates the file, such as `crcglot go crc32 --slice8 --comment=plain --naming=pascal symbol=crc32`. The command always spells out the variant as its flag, `--comment` and `--naming`, adds `name=` and `symbol=` when they were set, and gives a custom as `--custom` with its six parameters. The C record is now `{ .version, .command }`. A bundle gets one command for the whole file (11f337e). Replaying the commands found that the CLI ignored `key=value` tokens after a flag, the synopsis problem this report noted outside its surface; that is fixed in 0344092. Regression: `TestReproduceCommandReplays` generates 87 files through the Python API (65 single files, 22 bundles), runs each block's command through the real CLI and requires the same bytes back.
- **Findings 3 and 7 (bundle headers): fixed** (11f337e). A bundle opens with one header in the requested style. It lists the members, says where each one's documentation is and carries one reproduce command. Each member's own header becomes an ordinary comment above its functions, which no doc tool attaches or merges. Go keeps every member's header, javadoc's class doc is the bundle header, Python's module docstring names every member with no stray strings, and doxygen sees one `@file`. Regression: `TestBundleHeaders` (30 cases). The Go, C, Java, Rust and Zig bundle execution tests now build through `generate_files`, so the tests compile the layout users get.
- **Finding 4 (descriptions): fixed** with Finding 8 of the text review (b697bfa). crc4-g-704 now names the 2048 kbit/s (E1) CRC-4 multiframe, and crc6-g-704 names T1.
- **Finding 5 ("~10x" on slice-by-8): fixed by removal** with Findings 4, 13 and 14 of the text review (6be11d8), which removed every speed figure. The Rust, TypeScript and Zig slice-by-8 files no longer carry the line, so all seven slice-by-8 languages match, and the reproduce command names the variant.
- **Finding 6 (Verilog wording): fixed** (e0b562f). The header, the update contract and the one-shot describe one `update` per message byte, and the one-shot's `data` is no longer called "packed". Regression: `TestStreamingContractMatchesTheTarget`.
- **Finding 8 (Python reST): fixed** (4e8c60d). `rest` and `numpy` have their own module header with the streaming example and the command as `::` literal blocks, and `google` puts its command in a literal block inside its Note. numpy's Returns gives the type (`int`, or `bool` for the self-test) with the description indented below. Checked with Sphinx 9 (autodoc and napoleon, `-W`) over crc32, crc12-umts and a bundle: no warnings. Regression: `TestPythonModuleDocstringIsValidRest` and `TestNumpyReturnsNamesTheType` (29 of 35 cases; the 6 that pass are cases docutils also accepted). docutils is not a dependency, so the tests apply its layout rules directly; out of band they gave the same verdict as napoleon and docutils on all 24 old and new docstrings.
- **Finding 9 (doc-tool warnings): fixed**, every bullet (d1c38d0). C# doxygen's file block opens with `/*!`, which the C# compiler ignores. C# classes get an XML `<summary>` (docfx) or `@brief` (doxygen), and Java's header documents the class. Java classes have a private constructor. The javadoc header uses `<p>`, `<pre>{@code}` and `<pre>`. Doxygen puts the command in `@code{.unparsed}`, and the C provenance record is documented. Checked with doxygen 1.16, javadoc 21 `-Xdoclint:all` and `dotnet build` with `GenerateDocumentationFile`: no warnings, where a C file used to draw 5 to 7. Regression: `TestDocToolStyleLayout`, and `TestDocToolsBuildCleanly`, which runs javadoc and the C# documentation build. doxygen is not a required CI toolchain, so it is covered by the layout tests only.
- **Finding 10 (usage hints): fixed** (e0b562f). VHDL says the leftmost 8 bits of the vector are the first message byte, and the C# and Java examples pass only the bytes read (`buf[..n]`, `Arrays.copyOf(buf, n)`). Regression: `TestStreamingContractMatchesTheTarget`.
- **Finding 11 (sibling texts): fixed, except the Rust example.**
  - Custom header (25f33a1): `custom_algorithm`'s default description is "Custom CRC-*width*", so only the Parameters line states the parameters. Regression: `TestCustomHeaderStatesParametersOnce`.
  - Self-test advice (25f33a1): one sentence per target, the same in every style and in the self-test's own doc comment. Python's says the run is optional; Lua, TypeScript, Verilog and VHDL name their runtime or simulator. Regression: `TestSelfTestAdviceFitsTheTarget`.
  - "a verified reference implementation" (e214078): replaced by the origin line described under Finding 1.
  - Header visibility (ef47fc5): the godoc header is the package doc, sitting on `package crc`, and the rustdoc header is `//!` module documentation, so `go doc` and `cargo doc` show them. A `rustdoc`-style file therefore has to be a module's own source (`mod crc32;`), because rustc rejects `//!` lines in a file brought in with `include!`; docs/generated-code.md says so, and `plain` works either way. Regression: `TestPackageAndModuleDocs`, and `TestPackageAndModuleDocsRender`, which runs `go doc` and rustdoc.
  - rustdoc section order (e0b562f): the notes come before the first section.
  - godoc parameter lines (ef47fc5): a `- name:` list, which `go doc` renders as a list.
  - Rust example `ignore`d: declined. The hidden `let chunks` line would not be enough. A doctest compiles as a separate crate, so the example would also need `use <crate>::...` to reach `crc32_init`, and that path depends on where the user puts the file. The fence stays `ignore`, and `test_rustdoc_test_ignores_the_rust_example` checks that `rustdoc --test` reports the examples as ignored, not failed.
- **Outside this report's surface:** all five items are fixed. The synopsis: generator tokens may follow flags (0344092). `--help` names every language (c16f7f3, text Finding 7). `file=` with a folder in it is refused with the bare name suggested, as is `name=` on every surface (1f6087a). `crcglot verilog --slice8` notes "Verilog has no --slice8; using --small (bit-by-bit) instead" and generates (105495e). Generated Go is gofmt-clean (3bcdd43): a slow test runs `gofmt -l` over every catalogue entry in `plain` style, plus crc32 in every variant and style, a bundle and a custom.

These fixes change generated code or API values:

- The C provenance record holds `.version` and `.command`; code that read `.algorithm`, `.symbol` or `.naming` no longer compiles.
- Generated Java classes have a private constructor, so `new Crc32()` no longer compiles; every method was already static.
- `custom_algorithm()`'s default description is "Custom CRC-*width*" instead of a parameter summary.
- A `rustdoc`-style file must be used as a module.
- A folder in `file=` or `name=` is an error instead of being dropped.
