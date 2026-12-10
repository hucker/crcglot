# Programmatic API

Everything the CLI does is reachable from Python.  `import crcglot` loads only the compute core (the engine, the catalogue, and the streaming API: 4 modules in ~30 ms); detection, reverse-engineering, trailer identification, and the generators load on first use.  The public surface is identical either way.  `from crcglot import ...` covers all of it except the documentation-comment records (`COMMENT_STYLES`, `StyleInfo`, `style_info`, `comment_styles_for_language`, `ProvInfo`, `build_prov`, `AlgoMeta`), which you import from `crcglot.comments`; a language's own styles are also on `LANGUAGES[code].styles`.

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

Every `DetectMatch` carries `.form` -- the input representation the CRC was found in: `"binary"`, `"hex"`, `"text"`, or `"json"`.  It derives from `.padding` (the round-trip detail stays there) and reuses a named form's `category`, so the value set is `{binary, hex, text} ∪ FormatInfo.category` values.

`detect()` also recognises a CRC wrapped in a named **payload form**: a text/JSON envelope such as `{"t":1234,"v":42,"crc":"1352"}` (CRC-16/XMODEM over the JSON prefix), where the CRC is not a bare tail.  Such a match reports `form="json"` (the protocol name stays on `padding.info`).  Pass `form=` (an fnmatch glob) to narrow or disable the form pass; a matched form is a `FormatMatch` on the candidate's `padding`, carrying the `FormatInfo`.  The forms ship as a registry mirroring the catalogue: `FORMATS` (the dict), `FormatInfo` (the record), and `format_info(name)` (the lookup).

## Frames captured off a line-oriented transport

A frame read from a serial link usually keeps the transport's delimiter, and those bytes sit **after** the CRC rather than inside it, which moves the field the matcher is looking for.  `detect()` and `reverse_packets()` handle that without being told: the frames are tried exactly as given first, and only if that finds nothing is a trailing delimiter reconsidered.  Trying as-given first is what keeps the opposite layout working, the `STX payload ETX BCC` framings where the delimiter *is* covered by the CRC.  Those need no special handling at all, since everything before the CRC field is treated as message.

A delimiter is only considered when it appears in the `TERMINATORS` registry **and** ends every frame, and only from three frames up.  Both limits are about accuracy rather than speed: each extra candidate is another hypothesis, and the catalogue's narrow entries are cheap to match by accident (a 3-bit CRC fits random data one time in eight).  When it fires, the delimiter is reported as `padding.trail` and named in `reverse`'s note, because the layout is something the caller has to reproduce to build the other end of the protocol.  Below three frames, a `reverse_packets()` note says which delimiter it saw and how many more frames (with different payloads) would let it test.  The registry follows the same shape as the others: `TERMINATORS`, `TerminatorInfo`, `terminator_info(name)`.

One case is deliberately left alone: leading junk.  A shared *prefix* is often real payload, an address or a function code, so stripping it would fail plausibly rather than obviously.

## When packets disagree about their shape

`separator` and `prefix` on `TextFormat` / `HexFormat` describe the first packet.  When the packets do not all agree, the match still stands but `mixed` names the fields that varied, so the record does not claim a uniformity the input lacked.  `encode_match()` raises `MixedFormatError` rather than rebuild from such a record, since the frame it produced would be in a shape part of the input never had.  (`uppercase` is excluded from this comparison: it is inferred from the digits present, so a CRC of `0x1234` is indistinguishable from a lower-case producer.)

Three registries: languages and algorithms keyed by short code, verbs by verb name.

## `LANGUAGES`: supported target languages

```pycon
>>> from crcglot import LANGUAGES
>>> for code, info in LANGUAGES.items():
...     print(
...         f"{info.emoji} {info.display_name:<10}  "
...         f"{str(info.extensions):<13} {sorted(info.variants)}"
...     )
⚙️ C / C++     ('.h', '.c')  ['bitwise', 'slice8', 'table']
#️⃣ C#          ('.cs',)      ['bitwise', 'slice8', 'table']
🚦 Go          ('.go',)      ['bitwise', 'slice8', 'table']
☕ Java        ('.java',)    ['bitwise', 'slice8', 'table']
🌙 Lua         ('.lua',)     ['bitwise', 'table']
🐍 Python      ('.py',)      ['bitwise', 'table']
🦀 Rust        ('.rs',)      ['bitwise', 'slice8', 'table']
🔷 TypeScript  ('.ts',)      ['bitwise', 'slice8', 'table']
🔧 Verilog     ('.sv',)      ['bitwise']
🔌 VHDL        ('.vhd',)     ['bitwise']
⚡ Zig         ('.zig',)     ['bitwise', 'slice8', 'table']
```

Each entry is a frozen `LanguageInfo` dataclass with:

- `code`: dispatch key (`"c"`, `"csharp"`, ..., `"typescript"`, `"verilog"`)
- `extensions`: file extension tuple (`(".h", ".c")` for C; single-element for the rest)
- `variants`: subset of `{"bitwise", "table", "slice8"}` that the generator accepts
- `generator(name, ...)`: name-lookup callable (returns source string, or `(header, source)` tuple for C)
- `generator_from_entry(name, algo, ...)`: bypass the catalogue with a custom `AlgorithmInfo`
- `combiner(outputs, stem)`: merge several generator outputs into one file (powers multi-algorithm bundling); per-symbol tables keep the merge collision-free
- `module`: dotted path of the language's generator module.  The three callables above are read-only properties that import it on first access, so `LANGUAGES` itself (and everything built from it: `VERBS`, the CLI parser, the MCP tool list) loads no generator.  A frontend can describe every target at startup and pays for a language only when it generates code
- `emoji`: single-grapheme pictographic identifier for terminals / docs
- `display_name`: human-readable name (e.g. `"C / C++"`, `"TypeScript"`), distinct from `code`
- UI helpers: `generate_files(...)` returns ready-to-write `GeneratedFile`s; `format_name(stem, kind)` / `format_filename(stem)` case a stem to the identifier or filename crcglot will emit; `validate_symbol(stem)` pre-checks a name (identifier shape only — it does not know any target's keywords, so a `symbol=` that collides with one is emitted verbatim and fails at compile time); module-level `default_stem(algorithm)` gives crcglot's default stem (the algorithm name, or `crc_bundle` for a bundle).  A UI reads its name field from these instead of hardcoding per-language rules

Every generated file header carries a `Reproduce with crcglot` provenance block (the producing crcglot version and the `crcglot` command that regenerates the file; details in [generated-code.md](generated-code.md#provenance)).  On the API side the record is the public `ProvInfo(version, command)` dataclass in `crcglot.comments` (built via `build_prov(...)`, carried on `AlgoMeta.provenance`), and its `version` is `crcglot.__version__`.

## `ALGORITHMS`: the CRC catalogue

```python
from crcglot import ALGORITHMS

modbus = ALGORITHMS["crc16-modbus"]
print(modbus.width, hex(modbus.check), modbus.desc)
# → 16 0x4b37 Modbus RTU serial protocol

# Filter to CRC-32 only.
crc32_family = [a for a in ALGORITHMS.values() if a.width == 32]
```

Each entry is a frozen `AlgorithmInfo` dataclass carrying the full Rocksoft / Williams parameter set (`width`, `poly`, `init`, `refin`, `refout`, `xorout`) plus `check`, `desc`, and `source`.  The algorithm name is the `ALGORITHMS` dict key, not a field on the record.

## `VERBS`: the verb manifest

Every crcglot verb (detect, reverse, generate, ...) described as plain data: a frozen `VerbSpec` with a one-line summary, the full guidance prose, `ParamSpec` parameters (type, required, default, one-line help, `ChoiceInfo` choices), mutual-exclusion groups, result fields, and the verb's name on each surface (`mcp_tool` / `cli_command` / `python_api`).  A frontend renders typed tools from it instead of hand-rolling parameter metadata that drifts; crcglot's own MCP server builds its tool descriptions from these records, and a drift test pins the live schemas to them.

```python
from crcglot import VERBS, verb_info

for verb, spec in VERBS.items():
    params = ", ".join(f"{p.name}{'' if p.required else '?'}" for p in spec.params)
    print(f"{verb}({params})  # {spec.summary}")

spec = verb_info("detect")  # UnknownVerbError with a did-you-mean on a miss
endian = next(p for p in spec.params if p.name == "endian")
[c.name for c in endian.choices]  # ['big', 'little', 'both']
```

Choices for registry-backed parameters (language, variant, naming, comment_style) are derived from `LANGUAGES` / `VARIANT_ORDER` / `NAMING_ORDER` / `COMMENT_STYLES`, so a new language or style reaches the manifest with no manifest edit.  Everything JSON-serializes for non-Python consumers (`json.dumps(dataclasses.asdict(spec))`), and the same data is served over MCP as the `crcglot://verbs.json` resource.  Defaults are the tool-surface defaults: where a Python function's own default deliberately differs (`reverse_packets(std_algo_only=True)` vs the tool's `False`), the manifest records the tool surface.

### `call_verb`: the manifest's execution half

`call_verb(name, **params)` invokes any verb by its `VERBS` name with the manifest's parameter names and returns the JSON-ready dict the spec's `result_fields` describe.  It runs the exact implementation crcglot's MCP tools wrap (an equivalence test holds the two dict-equal), so a frontend's whole loop is: render the tool declaration from the `VerbSpec`, call `call_verb` in the handler, return the dict.

```python
from crcglot import call_verb

call_verb("compute", algorithm="crc16-modbus", data_text="123456789")
# {'crc': 19255, 'crc_hex': '0x4B37', 'width': 16}

call_verb("detect", packet_hex="313233343536373839cbf43926")
# {'matched': True, 'candidates': [{'algorithm': 'crc32', ...}], 'trailer_hint': None}
```

An unknown verb raises `UnknownVerbError` with a did-you-mean (and passing the `crc_`-prefixed MCP tool name gets an explicit hint to use the verb name); an unknown parameter raises `UnknownParamError` (a `TypeError`, Python's convention for an unexpected keyword) naming the close match and the verb's valid parameters.  Bad values raise the same errors the MCP tools raise, except that unknown-algorithm messages point at `crcglot.ALGORITHMS` rather than the `crc_list` tool.  The native dataclass API (`crcglot.detect()`, `reverse_packets()`, ...) remains the right surface when you want typed results instead of wire dicts; `VerbSpec.python_api` names it per verb.

## `self_test_vectors`: the four self-test goldens

`check` is one of four fixed vectors the generated `self_test` drives; the other three (`empty`, `all_bytes`, `binary_1k`) were computed the same way (two independent engines agreeing, `check` anchored to reveng's published value for the entries reveng lists) but only lived inside the generated code. `self_test_vectors(name)` exposes all four as a typed record, and `SELF_TEST_INPUTS` gives the inputs, so you can validate any implementation:

```pycon
>>> from crcglot import self_test_vectors, SELF_TEST_INPUTS
>>> v = self_test_vectors("crc32")
>>> v
SelfTestVectors(empty=0, check=3421780262, all_bytes=688229491, binary_1k=1833259739)
>>> hex(v.check), hex(v.all_bytes)
('0xcbf43926', '0x29058c73')
```

Then check your own implementation against each one:

```python
for name, data in SELF_TEST_INPUTS.items():
    # each field is the CRC of that input
    assert my_crc32(data) == getattr(v, name), name
```

It accepts a catalogue name or an `AlgorithmInfo`, and returns `None` for a custom polynomial that is not in the catalogue (no independently-generated goldens). `v.check` always equals `ALGORITHMS[name].check`.  The same vectors are reachable from the CLI (`crcglot vectors <name>`) and over MCP (`crc_self_test_vectors`), so an assistant can fetch them to audit an implementation.

## Custom polynomials

One call builds a ready-to-use entry; the check value is computed for you, and the result plugs into every generator and compute function:

```python
from crcglot import LANGUAGES, custom_algorithm

algo = custom_algorithm(
    width=16, poly=0x1234, init=0xFFFF, refin=True, refout=True, desc="My custom CRC-16"
)
code = LANGUAGES["rust"].generator_from_entry("my_crc16", algo, variant="table")
```

This is the Python twin of the CLI's `--custom width=... poly=...` tokens and the MCP tools' `custom_params` argument; all three build their entries through the same helper.  (The pieces stay public if you need them: `Crc` is the bare parameter set, `generic_crc(b"123456789", spec)` computes a check value, and `AlgorithmInfo` can be constructed field by field.)

## Runtime CRC computation

Beyond *generating* code, crcglot can *compute* CRCs at runtime.  The everyday form is by name, sharing the verb with `crcglot compute` and the MCP `crc_compute` tool:

```python
from crcglot import compute

compute(b"123456789", "crc16-modbus")  # 0x4B37; any catalogue name or Crc/AlgorithmInfo
```

There is no variant knob: `compute` (and `generic_crc`, its typed twin taking a `Crc` or `AlgorithmInfo`) picks the fastest path available on your machine, and the speed you get depends only on whether the C extension is installed.  Under the hood it dispatches three ways, and you never select among them:

1. **IEEE CRC-32 / JAMCRC → stdlib `zlib.crc32`** (hardware CRC folding: PCLMULQDQ on x86, PMULL / `crc32` instructions on ARM), the fastest path by far.  No software CRC out-runs silicon, so crcglot borrows the stdlib's path for the algorithms it covers.
2. **Everything else → the optional C extension** (`crcglot._c`): compiled slice-by-8 for 32- and 64-bit CRCs, one table for other byte-aligned widths, bit-by-bit for the rest.  It is far faster than pure Python, and the gap widens with the width (a 64-bit CRC's pure-Python loop is far slower than a 16-bit one).
3. **No extension built → pure Python**: always works, just slow.

The extension ships in the prebuilt wheels; `uv add crcglot` gets it on common platforms, with no extra to enable.  To force a build from source instead of using a prebuilt wheel:

```bash
pip install --no-binary crcglot crcglot
```

Three wheels per platform cover every CPython from 3.11 on, free-threaded builds included: a `cp311-abi3` wheel for GIL builds, a `cp315-abi3.abi3t` wheel that GIL and free-threaded 3.15+ interpreters both load (PEP 803), and a version-specific `cp314t` wheel for free-threaded 3.14.  The extension declares itself GIL-free, so a free-threaded interpreter keeps the GIL off after `import crcglot`, and independent calls and streams run in parallel; a single `CrcStream` is still single-owner, like a hashlib object.  Free-threaded 3.13 has no wheel (cibuildwheel no longer builds for it) and installs from the sdist, as does any platform without a matching wheel.  The sdist compiles the extension when a C compiler is present and installs without it when not, so crcglot stays fully functional in pure Python wherever no wheel matches.  pip and uv cache the wheel they built: after adding a compiler, reinstall with the cache bypassed (`pip install --no-cache-dir --force-reinstall crcglot`) to get the accelerator.  `backend()` tells you which engine you got:

```python
import crcglot

crcglot.backend()  # "c" with the accelerator loaded, "python" on the pure fallback
```

A deployment that relies on the speed can assert `crcglot.backend() == "c"` once at startup instead of discovering a slow path later.  IEEE CRC-32 and JAMCRC go through `zlib` either way.

```python
from crcglot import Crc, generic_crc

# One-shot.  crc32 here rides the zlib hardware path automatically.
ieee = Crc(
    width=32,
    poly=0x04C11DB7,
    init=0xFFFFFFFF,
    refin=True,
    refout=True,
    xorout=0xFFFFFFFF,
)
crc = generic_crc(b"123456789", ieee)
```

## Streaming and batch

> **Don't call `generic_crc` in a hot loop.**  It is a one-shot: for any table/slice-by-8 algorithm (everything byte-aligned except IEEE crc32 / jamcrc, which ride zlib) it rebuilds the lookup table on every call, so looping it over many messages of one algorithm is much slower than necessary on small buffers, where the table build dominates.  For repetition, build the table once: a `CrcStream` with one `update` per message (independent streams run in parallel across threads), or `generic_crc_many` for a batch.

Two reasons to use the **streaming** API instead of `generic_crc`: **chunked data** (a message arriving in pieces, such as large files, sockets, or sensor logs) and **repetition** (many messages of the same algorithm, so you build the table once, not per call).  It's the runtime counterpart to the generated `init → update* → finalize` triple.  Bind the algorithm once by catalogue name, feed chunks, and read the finalized value on demand (hashlib idiom: `update` / `digest` / `reset` / `copy`):

```python
from crcglot import crc_stream

s = crc_stream("crc32")  # by catalogue name
for chunk in chunks:  # any chunking; the answer never changes
    s.update(chunk)
s.digest()  # 0xCBF43926 (an int; non-destructive, call it again)
s.hexdigest()  # 'cbf43926'
```

`crc_stream` takes the same three-tier dispatch as `generic_crc`: stdlib `zlib.crc32` for IEEE crc32 / jamcrc, the C extension when built, pure-Python otherwise.  A stream is single-owner, like a hashlib object: feed one stream from one thread at a time and build one per thread.  Independent streams share nothing, so on a free-threaded build they run in parallel.  For a custom (non-catalogue) CRC, build it from a `Crc` value object (or its raw keyword parameters), or from an `AlgorithmInfo`:

```python
from crcglot import CrcStream, Crc, ALGORITHMS

CrcStream.from_crc(
    Crc(width=16, poly=0x8005, init=0xFFFF, refin=True, refout=True, xorout=0)
)
CrcStream(
    width=16, poly=0x8005, init=0xFFFF, refin=True, refout=True, xorout=0
)  # raw kwargs
CrcStream.from_info(ALGORITHMS["crc16-modbus"])
```

For high-volume small-buffer workloads (framed protocols, packet streams, bulk validation) where you have a list of payloads up front, **`generic_crc_many`** CRCs them all in one call, building the lookup table **once** for the whole batch and paying the Python↔C transition once, instead of rebuilding per call the way a loop of `generic_crc` would:

```python
from crcglot import generic_crc_many, ALGORITHMS

a = ALGORITHMS["crc16-modbus"]
results = generic_crc_many(list_of_packets, a)  # one CRC per packet, in order
```

It uses the same dispatch as `generic_crc` (zlib for crc32 / jamcrc, the C extension's `c_crc_many` otherwise, pure-Python fallback), and is exposed over MCP as the `crc_compute_many` tool, so an agent can CRC a whole batch of captured frames in a single tool call.

For generated code the choice is speed against memory: slice-by-8 is generally the fastest and uses the most memory (eight tables), bit-by-bit is the smallest and generally the slowest, and table-driven sits between.  That ordering is general, not guaranteed: an optimizing compiler can make bit-by-bit competitive with the table (Rust at `-O3` is one case).  Speed depends on the processor, compiler, load and threading, so measure on your hardware if it matters.  [BENCHMARKS.md](../BENCHMARKS.md) records one run on one machine, with the script to run your own.
