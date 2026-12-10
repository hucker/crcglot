# crcglot benchmark gallery

**One run on one machine, best effort.**  The table below records a run on 2026-08-13 on one Windows AMD64 machine; it is not a promise about your machine.  CRC speed depends on the processor, the compiler and its version, what else the machine is doing, and threading, and these numbers move between runs on the same box.  If speed matters to you, run `uv run python scripts/benchmark.py` on your own hardware.  The rest of crcglot's documentation quotes no figures from this table.

The choice the table illustrates holds in general, not in every language:

- **For speed:** slice-by-8.  It uses the most memory, eight lookup tables, and exists for CRC-32 and CRC-64 only.
- **For the smallest footprint:** bit-by-bit.  No table, and generally the slowest.
- **In between:** table-driven, with one 256-entry table.

An optimizing compiler can make bit-by-bit competitive with the table in some languages, so read your own language's rows rather than assuming the ordering.

`crc32` is the test algorithm throughout because it is universal and has the same shape in every language, **not** because it is a speed target (for crc32 itself, use your platform's library; see **Reading the results**).  Numbers are MB/s (MB = 10^6 bytes), median of 3 runs, each an adaptive inner loop on a single buffer (500 ms / 3 iterations minimum).  VHDL and Verilog are excluded: those generators emit simulator references for hardware datapaths, not a software runtime.

## Results

| Language          | Variant / engine            |  Tables | 1 KiB (MB/s) | 1 MiB (MB/s) |
|-------------------|-----------------------------|--------:|-------------:|-------------:|
| C / C++           | bit-by-bit                  |       — |        128.4 |        148.3 |
| C / C++           | table-driven                |   1 KiB |        403.3 |        461.7 |
| C / C++           | slice-by-8                  |   8 KiB |      1,612.4 |      1,959.9 |
| Rust              | bit-by-bit                  |       — |        408.8 |        429.7 |
| Rust              | table-driven                |   1 KiB |        378.4 |        387.8 |
| Rust              | slice-by-8                  |   8 KiB |      1,526.5 |      1,085.5 |
| Go                | bit-by-bit                  |       — |         44.9 |         30.2 |
| Go                | table-driven                |   1 KiB |        455.2 |        462.1 |
| Go                | slice-by-8                  |   8 KiB |      1,537.5 |      1,511.0 |
| C#                | bit-by-bit                  |       — |         28.9 |         28.9 |
| C#                | table-driven                |   1 KiB |        344.9 |        397.5 |
| C#                | slice-by-8                  |   8 KiB |        445.8 |        701.7 |
| Java              | bit-by-bit                  |       — |         77.7 |         83.4 |
| Java              | table-driven                |   1 KiB |        306.4 |        407.0 |
| Java              | slice-by-8                  |   8 KiB |      1,153.9 |        925.5 |
| TypeScript        | bit-by-bit                  |       — |         84.6 |         21.8 |
| TypeScript        | table-driven                |   1 KiB |        195.1 |         83.6 |
| TypeScript        | slice-by-8                  |   8 KiB |        416.5 |        275.0 |
| Zig               | bit-by-bit                  |       — |         87.3 |         86.3 |
| Zig               | table-driven                |   1 KiB |        431.5 |        399.9 |
| Zig               | slice-by-8                  |   8 KiB |      1,329.3 |      1,430.1 |
| Lua               | bit-by-bit                  |       — |          4.1 |          4.6 |
| Lua               | table-driven                |   1 KiB |         14.4 |         14.4 |
| Python            | bit-by-bit                  |       — |          0.8 |          0.8 |
| Python            | table-driven                |   1 KiB |          4.9 |          4.8 |
| Python (runtime)  | C extension (`crcglot._c`)  |   8 KiB |        191.0 |      1,356.1 |
| Python (runtime)  | `generic_crc` → `zlib.crc32` |       — |      1,218.8 |     45,005.1 |

The two **Python (runtime)** rows are crcglot's own engines, not generated source.  `crcglot.generic_crc` runs in the compiled C extension (`crcglot._c`): slice-by-8 for 32- and 64-bit CRCs, one table for other byte-aligned widths, bit-by-bit for the rest.  The C extension row is CRC-32, the best case; other widths run on the slower engines.  For crc32 alone, `generic_crc` hands off to the stdlib's hardware-accelerated `zlib.crc32`.

The same compiled paths back the **streaming** API: `crcglot.crc_stream(name)` / `CrcStream` feed chunks into the C extension's `CrcStream` (or `zlib.crc32` incrementally for crc32), so chunked data (large files, sockets, sensor logs) runs on the same compiled engines, paying the Python/C transition once across the whole message rather than per call.

## Reading the results

Read the table for its shape, not its digits: which variants are faster in your language, and roughly where each language sits.  The exact figures move with the CPU, the compiler, the load on the machine and the buffer size, and a rerun on the same machine will not reproduce them.

### Variants

- **slice-by-8** processes 8 bytes per iteration through 8 independent table lookups, which shortens the serial dependency chain.  A compiled language usually turns that into the fastest variant; a managed runtime (JIT, garbage collection, bounds checks) can erase some or all of the gain.  Python has no slice-by-8: CPython's per-integer overhead cancels the win, so the generator doesn't offer it.
- **table-driven** does one lookup per byte.  It is usually well ahead of bit-by-bit, but not always: an optimizing compiler can unroll the 8-step bit loop into register-only work with no memory loads, and then bit-by-bit can match or beat the table.
- The **Tables** column is the static memory cost for this algorithm (CRC-32): none for bit-by-bit, 256 entries for table-driven, eight times that for slice-by-8.  Compiled code is a few hundred bytes in every case, so this column is most of the footprint difference.

### Buffer size

The two size columns pull in opposite directions.  A 1 KiB buffer stays in L1 cache; a 1 MiB buffer streams from further out in the memory hierarchy.  Fixed per-call overhead amortizes as the buffer grows while the data falls out of cache, so a language can get faster or slower from 1 KiB to 1 MiB.  The 1 KiB column is a best case: real input is rarely already in L1.

### crc32 is the outlier, not the benchmark

Every mainstream runtime ships a hardware-accelerated crc32 in its standard library: Python `zlib.crc32`, Java `java.util.zip.CRC32`, .NET `System.IO.Hashing.Crc32`, Go `hash/crc32`.  They use the CPU's CRC or carry-less multiply instructions and are much faster than any portable software CRC.  If crc32 is what you need and the platform library is available, use it.

crcglot's own Python runtime does: `generic_crc` hands crc32 to `zlib.crc32` and runs the rest of the catalogue in the compiled C extension.

The generated source (the per-language rows) is the other product: a complete, dependency-free CRC for firmware, an air-gapped build, or a language with no CRC library.  For crc32 you would normally use the stdlib instead, but for algorithms with no hardware shortcut, the generated table or slice-by-8 code is the fast path.

### Method limits

Single-threaded, in-process, one identical synthetic buffer, no I/O.  It is not a publication-grade benchmark.  Real throughput also depends on the data source, batch size and allocation pattern.

## Toolchain (this run)

| Tool | Release flags |
|------|----------------|
| `gcc` | `-O3 -DNDEBUG` |
| `rustc` | `-C opt-level=3 -C codegen-units=1` |
| `go build` | `-ldflags="-s -w"` (already optimized by default) |
| `dotnet publish` | `-c Release` (needs SDK, not just runtime) |
| `javac` / `java` | HotSpot, default tiered JIT |
| `tsx` | V8-JIT'd via Node.js |
| `zig build-exe` | `-O ReleaseFast` |
| `lua` | interpreter only |
| `python` | interpreter only |

## Reproduce

```bash
uv run python scripts/benchmark.py
```

Working files land under `benchmarks/<lang>/<variant>/<size>/` (gitignored); the rendered output is this file.
