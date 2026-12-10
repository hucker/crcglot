# crcglot MCP server

`crcglot[mcp]` ships a [Model Context Protocol][mcp] server so an assistant can delegate CRC work to crcglot by name instead of computing or guessing it: a deterministic, catalogue-grounded backend it calls for compute, detect, reverse, verify, and code generation.  The server runs as a stdio JSON-RPC process (the standard MCP transport) and is composable with any MCP-aware client (Claude Desktop, Claude Code, Cursor, Cline, mcp-cli, ...).

[mcp]: https://modelcontextprotocol.io

The tools are not a reimplementation: each wraps an already-public Python function whose correctness the test suite asserts, so generated source is identical byte-for-byte to what `crcglot <subcommand>` would emit, and the detector returns the same `(algorithm, byte order)` pairs the CLI does.  The tool schemas are synthesized from the [verb manifest](api.md#verbs-the-verb-manifest) at server construction, so the wire surface cannot drift from `crcglot.VERBS`.

SDK versions: the extra requires **mcp 2.x** (`mcp>=2,<3`).  crcglot 0.29.x is the last release line that runs on mcp 1.x; pin `crcglot<0.30` if your environment cannot take mcp 2.

## Install

```bash
pip install 'crcglot[mcp]'
# or
uv tool install 'crcglot[mcp]'
```

The `mcp` SDK only ships with the extra; the base `pip install crcglot` stays pure-stdlib.

One platform cannot take the extra yet: a free-threaded build of CPython on Windows.  The SDK depends on pywin32 there, which ships no free-threaded wheels, so the resolver refuses the install up front, naming pywin32 and the ABI tags it found.  The core works on that interpreter; for the server, use a GIL build until pywin32 ships them, for example `uvx --python 3.15 --from 'crcglot[mcp]' crcglot-mcp`.  `crcglot-mcp` says the same when started on such a build without the SDK.

## Connect

### Claude Desktop

Edit `claude_desktop_config.json` (Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "crcglot": {
      "command": "uvx",
      "args": ["--from", "crcglot[mcp]", "crcglot-mcp"]
    }
  }
}
```

Restart Claude Desktop.  The `crc_*` tools and `crcglot://` resources show up under the server name `crcglot`.

### Smoke test (Python client)

The MCP SDK that the extra installs is also a client.  Save this as `smoke.py`; it starts the server over stdio, calls one tool, and prints `crc32`:

```python
import asyncio, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    server = StdioServerParameters(
        command=sys.executable, args=["-c", "from crcglot.mcp import main; main()"]
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "crc_detect", {"packet_hex": "31 32 33 34 35 36 37 38 39 cb f4 39 26"}
            )
            print(result.structured_content["candidates"][0]["algorithm"])


asyncio.run(main())
```

```bash
uv run --with 'crcglot[mcp]' python smoke.py    # crc32
```

## Tools

One toolkit, three surfaces.  Every capability has the same name and shape on the CLI, over MCP, and in Python; the same table opens [docs/cli.md](cli.md), [docs/MCP.md](MCP.md), and [docs/api.md](api.md).

| Capability | CLI | MCP tool | Python |
| ---------- | --- | -------- | ------ |
| Browse the catalogue | `list` | `crc_list` | `ALGORITHMS` |
| Algorithm parameters | `info` | `crc_info` | `ALGORITHMS[name]` |
| Self-test vectors | `vectors` | `crc_self_test_vectors` | `self_test_vectors()` |
| Detect a known CRC | `detect` | `crc_detect` | `detect()` |
| Identify a non-CRC trailer | `identify` | `crc_identify_trailer` | `identify_trailer()` |
| Reverse an unknown CRC | `reverse` | `crc_reverse` | `reverse_packets()` |
| Verify a frame | `verify` | `crc_verify` | `verify()` |
| Compute a CRC | `compute` | `crc_compute` | `compute()` |
| Batch compute | — | `crc_compute_many` | `generic_crc_many()` |
| Build a packet | `encode` | `crc_encode` | `encode()` |
| Stream chunked data | — | — | `crc_stream()` |
| Generate verified code | `c` / `rust` / … | `crc_generate` | `generate_c()` … / `LANGUAGES` |
| Custom polynomial | `--custom` tokens | `custom_params` | `custom_algorithm()` |
| Credits | `credits` | `crc_credits` | `ATTRIBUTION` |

Resources: `crcglot://catalogue.json`, `crcglot://languages.json`, `crcglot://variants.json`, `crcglot://verbs.json`.  Two prompts, `design-a-crc` and `generate-crc-code`.  Details for each tool follow.

Tool descriptions (the guidance prose plus a rendered per-parameter block) come from [`crcglot.VERBS`](api.md), the verb manifest, and a drift test holds every live input schema (parameter names, required set, enums, defaults) to the same records, so the manifest and the shipped schemas cannot diverge silently.  The tool bodies themselves are thin wrappers over [`crcglot.call_verb`](api.md#call_verb-the-manifests-execution-half)'s implementations, so an external frontend calling `call_verb` gets dict-identical results to these tools by construction.

Each tool maps to the CLI subcommand in the table above: usually the same name without the `crc_` prefix, except `crc_self_test_vectors` (`vectors`), `crc_identify_trailer` (`identify`) and `crc_generate` (one subcommand per language); `crc_compute_many` is the one MCP-only batch form.  Every tool is annotated **read-only / idempotent** (`readOnlyHint`, `idempotentHint`, `destructiveHint=false`, `openWorldHint=false`): they only list / compute / generate, never mutate state or touch the network, so clients can auto-approve them without prompting per call.

The three **packet tools** (`crc_detect`, `crc_reverse`, `crc_verify`) all take the same input shape (a whole frame with the CRC as the trailing field), so an agent learns one convention: `crc_detect` names a *known* CRC, `crc_reverse` recovers an *unknown* one, `crc_verify` checks a frame against a named algorithm.  `crc_encode` is the inverse of `crc_verify` (it builds the frame `crc_verify` checks).

### `crc_list(glob=None)`

Browse the catalogue.  Optional `glob` filters with shell-glob syntax (`crc16-*`, `crc32*`).  Mirrors `crcglot list`.

### `crc_info(name)`

Full Rocksoft/Williams parameters for one algorithm.  Numeric fields appear in both decimal (`poly`) and hex (`poly_hex`).  Mirrors `crcglot info`.

### `crc_self_test_vectors(algorithm)`

The four self-test vectors for one algorithm: the CRC it must produce for the empty message, the check string `123456789`, all 256 byte values, and a 1 KiB pattern.  Use them to check a CRC implementation against a known-good answer; the values are independently generated, not crcglot grading itself ([provenance](generated-code.md#the-embedded-self-test)).  Each vector carries its input bytes (hex) and expected CRC (decimal + hex), so the check is runnable.  Mirrors `crcglot vectors`.

### `crc_detect(packets | packet_hex | packet_text | packet_b64, ...)`

Identify the catalogue CRC of captured packets.  Accepts exactly one packet form; optional `target_crc` / `target_crc_hex` for the out-of-band-CRC use case; optional `algorithms` glob to narrow the scan; `endian` selector and `match` mode pass through to [`crcglot.detect`][det].

**Pass `packets` when you have more than one frame.**  A single frame is often ambiguous: several algorithms fit it by coincidence, and which one gets reported is then arbitrary.  Six Modbus frames identify as `crc16-modbus`; any one of them on its own also fits `crc6-cdma2000-a`, and that is what a single-packet call returns.  Only algorithms consistent with every frame survive, so two or three frames usually collapse the answer to one.  `packets` takes the same frames and `packet_format` (`hex` / `base64` / `text`) as `crc_reverse`, so a miss here passes straight on to it.

Every candidate reports `form` -- the input representation the CRC was found in: `binary`, `hex`, `text`, or `json` (`packet_hex` reads as `hex`, `packet_b64` and a binary file as `binary`).  A CRC wrapped in a JSON **form** is recognised too: pass `{"t":1234,"v":42,"crc":"1352"}` as `packet_text` and the candidate carries `form="json"` plus a `form_detail` with the embedded `crc` and the covered `message`.  The `form` argument (distinct from the result field) is an fnmatch glob over the named payload forms to try (default: all).

**Wire-format note**: the result's `crc_byte_order` describes the byte order of the CRC field *within the packet*, not the byte order of the surrounding protocol.  A big-endian protocol can serialize its CRC little-endian (and vice versa); the two are independent.

[det]: ../src/crcglot/_detect.py

### `crc_reverse(packets, crc_bytes=None, crc_byte_order="both", packet_format="hex", ...)`

Recover the parameters of an **unknown / custom** CRC from captured packets: the recovery counterpart to `crc_detect`, which only identifies CRCs already in the catalogue.  Use it when a device's CRC isn't any known algorithm.  Takes the **same packet shape as `crc_detect`**: whole frames with the CRC as the trailing field.

`packets` is a list of frames; `packet_format` selects the encoding: `hex` (default, any common formatting tolerated), `base64`, or `text` for a `data <sep> hexcrc` line (the trailing hex CRC is peeled structurally, the same way `crc_detect` reads it; handy for log lines / NMEA-style frames).  Supply several **varied** frames: varied in *content* (so the polynomial converges) and in *length* (to separate `init` from `xorout`); ~6+ is typical, more is better.  `crc_bytes` is the trailing field size for binary frames (null auto-detects it; largest consistent cut wins; ignored for text, where the hex field is already delimited); `crc_byte_order` is `both` (the default: big-endian first, then little-endian at each size), `big`, or `little`.  Fix any known parameter (`width` / `refin` / `refout` / `poly` / `init` / `xorout`) to reduce how many frames are needed.

Frames captured off a serial link usually keep the transport's delimiter, and those bytes land *after* the CRC, which moves the field being looked for.  You do not have to strip them: the frames are tried exactly as given first, and only if that finds nothing is a trailing delimiter reconsidered (from three frames up, and only for a delimiter that appears in the `TERMINATORS` registry **and** ends every frame).  Trying as-given first is what keeps the opposite layout working, the `STX payload ETX BCC` framings where the delimiter is covered by the CRC.  When a delimiter is set aside, `note` says which one and that it is not covered by the CRC, which is a fact about the frame layout you need to build the other end.  Below three frames `note` instead names the delimiter it saw and how many more frames (with **different** payloads) would let it test.

Returns `{status, candidates, catalogue_name, ambiguity_bits, validated_frames, note}`.  `status` is `catalogue` (matched a known algorithm), `unique`, `equivalent` (several `(init, xorout)` labellings are observationally identical; **all** are returned, a complete and provably-exhaustive set of size `2 ** ambiguity_bits`; the polynomial is always unique), `underdetermined`, or `none`.  When the field size / byte order was auto-detected, `note` records the split chosen.  Every returned model is self-verified against the engine and validated against a held-out frame: a recovered model is correct on unseen data, or reports underdetermined, never confidently wrong.  Clean-room (derived from CRC linearity over GF(2), not from reveng).  Mirrors [`crcglot.reverse_packets`][rev].

[rev]: ../src/crcglot/_reverse.py

### `crc_identify_trailer(packets, packet_format="hex", endian="both", trailers=None, ...)`

Identify a **non-CRC** trailing field: the heads-up for when `crc_detect` and `crc_reverse` come up empty.  Recognises simple checksums (8-bit sum / LRC / one's-complement / XOR, 16-bit sum, the Internet checksum, Fletcher-16/32, Adler-32) and **cryptographic digests** (MD5, SHA-1, the SHA-2 and SHA-3 families, BLAKE2, double SHA-256; full length or the common 4/8-byte leading truncations, e.g. base58check's `sha256d[:4]`).  Identification only: the result exists to give the agent (or the human it's helping) the next move with an unfamiliar packet: it ends the CRC parameter hunt, names the likely protocol family, and says whether verification is even possible without a key.

Takes the same frame list as `crc_reverse`.  Returns `{matched, frames_agreed, candidates, note}` where each candidate carries `{trailer, kind, label, width, crc_byte_order, truncated_to}`.  `frames_agreed` is the confidence signal (one 8-bit-checksum frame is weak, ~1/256 by chance; several agreeing frames are a finding).  Keyed MACs (HMAC / CMAC) are undetectable without the key; when a delimited digest-sized field matches nothing, `note` reports e.g.  *"found a 32-byte trailing field matching no unkeyed digest; could be a MAC"*.  Mirrors [`crcglot.identify_trailer`][idt] (CLI: `crcglot identify`).

[idt]: ../src/crcglot/_trailers.py

### `crc_verify(algorithm | custom_params, packet_hex | packet_text | packet_b64, ...)`

Check whether a frame's trailing CRC is valid: the inverse of `crc_encode` (which builds the frame) and the natural follow-up to `crc_detect` (which names the algorithm).  Peels the trailing CRC field, recomputes the CRC over the message, and compares.  Identify the CRC with `algorithm` (a catalogue name) **or** `custom_params` (see below), so you can validate further frames against a CRC `crc_reverse` recovered.  Accepts the same frame shapes as `crc_detect`: `packet_hex` / `packet_b64` (binary) or `packet_text` (`data <sep> hexcrc`).  Returns `{valid, expected, expected_hex, actual, actual_hex, width, algorithm}`; comparing `expected` with `actual` shows *how* a bad frame is wrong.  Mirrors [`crcglot.verify`][vfy].

[vfy]: ../src/crcglot/_encode.py

### `crc_encode(algorithm | custom_params, data_text | data_b64, ...)`

Append a freshly-computed CRC to data and return the packet.  Pairs round-trip with `crc_detect` / `crc_verify`.  `crc_byte_order` controls the CRC bytes only.  Takes `algorithm` or `custom_params` (see below).  Mirrors `crcglot encode`.

### `crc_compute(algorithm | custom_params, data_text | data_b64, ...)`

Compute the raw CRC integer of data without packet framing.  Returns `{crc, crc_hex, width}`.  Mirrors `crcglot compute`.

**Custom / recovered CRCs**: `crc_compute`, `crc_compute_many`, `crc_encode`, and `crc_verify` each take **either** `algorithm` (a catalogue name) **or** `custom_params`, a Rocksoft tuple `{width, poly, init, refin, refout, xorout}` (`width` + `poly` required), the same shape `crc_generate` accepts and the shape `crc_reverse` returns.  This closes the loop: recover a vendor's custom CRC with `crc_reverse`, then compute / verify / build packets with it directly, without ever adding it to the catalogue.

> **Perf note for `crc32` / `crc32-jamcrc`:** these two algorithms run much faster via your target language's stdlib (Python: `zlib.crc32`; C: zlib + PCLMULQDQ; Rust: `crc32fast`) because they use CPU CRC instructions.  crcglot internally delegates them to zlib already; the MCP round-trip is wasteful for hot paths.

### `crc_compute_many(algorithm | custom_params, data_texts | data_b64s, ...)`

Compute the CRC of **many** messages with one algorithm in a single call, the batch form of `crc_compute`.  Each message is CRC'd independently (not concatenated); results return in order as `{algorithm, width, count, results: [{crc, crc_hex}, ...]}`.  Supply exactly one of `data_texts` / `data_b64s` (a list).

Prefer this over looping `crc_compute`: it builds the lookup table once for the whole batch (via the C extension's `c_crc_many`) and pays the Python↔C transition once, so it is far faster for many small messages of the same algorithm: packet streams, framed protocols, bulk validation.  One MCP call instead of N round-trips.

### `crc_generate(language, algorithm, variant="auto", ...)`

Emit verified source code for a (language, variant) cell.  The default `variant="auto"` picks the fastest variant the target supports at the algorithm's width (for a bundle, at every member's width); pass `bitwise`, `table` or `slice8` to choose.  `language` ∈ {`c`, `csharp`, `go`, `java`, `lua`, `python`, `rust`, `typescript`, `verilog`, `vhdl`, `zig`}.  Variants validated against `LanguageInfo.variants_for_width(width)`; invalid combinations return a structured error listing the valid options.  `custom_params` enables off-catalogue Rocksoft tuples.  Mirrors `crcglot <lang>`.

`algorithm` accepts **one name, a list of names, or a space-separated string** (`"crc32 crc16-modbus crc8"`); multiple names bundle into one file with the same rules as the CLI bundle ([cli.md](cli.md)).  The chosen `variant` must be legal for every algorithm's width (`slice8` is width 32/64 only, `table` width 8 and up), `symbol` is rejected with more than one algorithm, and the response's `algorithms` field lists what was generated.  Mirrors `crcglot <lang> crc32 crc16-modbus … file=STEM`.

Every generated file header carries a `Reproduce with crcglot` block (the producing crcglot version and the `crcglot` command that regenerates the file), and C additionally emits both as a linkable provenance record; details in [generated-code.md](generated-code.md#provenance).

### `crc_credits()`

Attribution for reveng, zlib, and the Rocksoft/Williams parameterization.  Mirrors `crcglot credits`.

## Resources

Read-only JSON snapshots the LLM can ingest once and reason from.

| URI                        | Contents                                                        |
| -------------------------- | --------------------------------------------------------------- |
| `crcglot://catalogue.json` | Every algorithm with full parameters (decimal + hex)            |
| `crcglot://languages.json` | Per-target metadata: extensions, variants, comment styles and naming conventions (with labels), default naming, emoji |
| `crcglot://variants.json`  | `variants_for_width(width)` cross-product for every width in the catalogue |
| `crcglot://verbs.json`     | The verb manifest: every verb's parameters, choices, defaults, and result fields (same data as `crcglot.VERBS`) |

The variants resource preempts invalid `crc_generate` calls: the LLM can check `variants_by_width["32"]["python"]` before asking for `slice8` on Python.  The verbs resource lets a non-Python consumer render typed tools from the same manifest crcglot's own tools are described by.

## Prompts

### `design-a-crc(use_case="")`

A user-invokable template for the open-ended *"I need a CRC"* / *"add a checksum to my protocol"* ask, the case where someone would otherwise grab an arbitrary algorithm.  It expands to a guided message that walks the **match-vs-choose** decision: if the CRC must interoperate with something you don't control, *match* it (`crc_detect` / `crc_reverse`); if the protocol is yours, *choose* by sizing the CRC to the payload and overhead budget (`crc32` for large / unconstrained transfers, `crc16` for small framed or serial protocols à la XMODEM / Modbus, `crc8` for tiny payloads), then `crc_generate` / `crc_encode` / `crc_verify`.  The optional `use_case` string is folded in.  The same guidance lives ambiently in the server instructions, so the model steers correctly even without the explicit prompt.

### `generate-crc-code(algorithm="")`

A template for *"give me code for this CRC in my language"*.  It walks the choices in order (language, then naming convention, then comment style) and asks only where the chosen language offers more than one option; the per-language lists in the message are built from `crcglot.LANGUAGES`, so they match what `crc_generate` accepts.  It leaves `variant` unset (the fastest the target supports) unless the user wants the smallest code.  The optional `algorithm` string is folded in.

## End-to-end examples

### Naming a known CRC and generating code

```text
USER:  Here's a packet from my Modbus device:
       01 03 00 00 00 0A C5 CD
       Give me C code I can drop into my STM32 firmware.

LLM →  crc_detect(packet_hex="01 03 00 00 00 0A C5 CD")
   ←  { matched: true,
        candidates: [{ algorithm: "crc16-modbus", crc_byte_order: "little" }] }

LLM →  crc_generate(language="c", algorithm="crc16-modbus", variant="table")
   ←  { files: [{extension:".h", content:"..."},
                {extension:".c", content:"..."}] }

LLM:   It's CRC-16/Modbus.  The CRC field is little-endian on the wire
       (matches Modbus RTU).  Here's the C table-driven implementation
       with an embedded self-test.  Drop crc16_modbus.h + .c into your
       STM32 project.
```

### Recovering an unknown custom CRC (chat session)

The case where the judgment/arithmetic split matters most: recovering *unknown* CRC parameters is a search, not a generation task, and a hand-written searcher that's subtly wrong fails silently.  Every value below is a real tool output; paste the same frames at a connected client and you get the same answers.

> **You:** I captured these frames from a serial link.  Last two bytes look like a CRC but nothing standard matches: `5057523a31322e3430569771`, `544d503a34382e31433d4d`, `52504d3a303031343530da2e`, `5354413a4f4bea3b`
>
> **Claude** *(calls `crc_detect`)*: No catalogue algorithm matches, and it's not a common non-CRC trailer (checksum or digest) either; this is a custom CRC.  *(calls `crc_reverse`)*  Four frames aren't enough to pin it down.  The tool says the gap is length variety: frames that share a length can't separate `init` from `xorout`, so I need a few more captures of **different lengths**.
>
> **You:** Here are six more: `5057523a31322e333856b10d`, `544d503a34382e3343bde8`, `52504d3a303031343438eebc`, `5354413a52554e0492`, `5057523a31322e3431565723`, `4552523a4e4f4e458030`
>
> **Claude** *(calls `crc_reverse`)*: Recovered it: **CRC-16, poly 0xA097, init 0x1D0F, refin/refout true, xorout 0**, CRC field 2 bytes little-endian, verified against a held-out frame.  (Three algebraically equivalent init/xorout labellings also reproduce every frame; all predict identical CRCs, so any of them interoperates.)  Want a drop-in implementation?
>
> **You:** C, for an STM32.
>
> **Claude** *(calls `crc_generate`)*: Here's `vendor_crc.h` / `vendor_crc.c`: table-driven CRC-16 with your recovered parameters and an embedded `vendor_crc_self_test()` you can call at boot.

Four tool calls, no hand-rolled bit arithmetic anywhere, and the artifact carries its own evidence.  Note the middle beat: when the data couldn't support an answer, the tool said so and named exactly what was missing.  A deterministic "underdetermined" beats a confident guess.

## Troubleshooting

- **`crcglot-mcp needs the MCP SDK, which ships with the 'mcp' extra`**: crcglot is installed but the `[mcp]` extra isn't.  Use `pip install 'crcglot[mcp]'` (note the quotes; the bracket is shell-meaningful).  `crcglot-mcp: command not found` means crcglot itself isn't installed in the environment on your PATH.
- **Claude Desktop doesn't list `crcglot` tools**: check the desktop logs (`~/Library/Logs/Claude/mcp.log` on macOS, `%LOCALAPPDATA%\Claude\logs\mcp.log` on Windows).  Most failures are `uvx` not on PATH for the Claude Desktop process; install crcglot into the user environment instead and use `"command": "crcglot-mcp"` with no `args`.
- **`variant='slice8' is not valid for 'crc32' (width 32) in language='python'; valid here: ['bitwise', 'table']`**: expected; Python doesn't ship a slice-by-8 generator (CPython's per-integer overhead cancels its gain).  Leave `variant` unset, use one of the listed variants, or read `crcglot://variants.json` first.

## What's deliberately *not* here (v1)

- **Multi-packet session state**: every MCP call is stateless.
- **Reverse lookup by check value alone**: interesting, but not the workflow people actually ask for.
- **Polynomial selection**: crcglot computes, generates and recovers any CRC you name (from the catalogue or as `custom_params`), but it does not search for a new polynomial with the best error detection for your frame length.  Philip Koopman's published CRC polynomial tables cover that.
