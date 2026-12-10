# crcglot documentation

The [README](../README.md) is the overview; the reference lives here, one section per file:

- **[CLI reference](cli.md)**: every subcommand (`list`, `info`, `vectors`, `detect`, `identify`, `reverse`, `verify`, `encode`, `compute`, one generator per target language, `version`, `credits`) with all options and examples, including `--custom` for a polynomial outside the catalogue.
- **[Programmatic API](api.md)**: the `LANGUAGES` / `ALGORITHMS` registries, custom polynomials, the runtime engine, streaming (`CrcStream`) and batch (`generic_crc_many`).
- **[Generated code style](generated-code.md)**: documentation-comment styles per language, naming conventions, provenance, and the embedded self-test.
- **[MCP server](MCP.md)**: exposing crcglot's tools to LLM clients (Claude Desktop, Cursor, …): setup, every tool, resources, prompts.
- **[Certification story](certification.md)**: crcglot is not certified code and not a drop-in certified component; it held itself to some of the same verification methods you would use on real certified software and hands you that evidence.  What you get, what stays yours, what is not claimed.
- **[Architecture](ARCHITECTURE.md)**: how the package is put together.
- **[Verification](verification/index.md)**: the review model (review by evidence, not by reading), the ten-category verification matrix mapped to its tests, and the series of adversarial verification passes with findings and resolutions.

Also in the repository root:

- **[llms.txt](../llms.txt)**: a concise, linked map of crcglot for an LLM or agent to load first, instead of crawling the source.
- **[EXAMPLES.md](../EXAMPLES.md)**: generated source in three tours, one per axis: every language, every implementation variant, every documentation style (auto-generated gallery).
- **[BENCHMARKS.md](../BENCHMARKS.md)**: one run on one machine per language × variant and per runtime path, plus the script to measure your own.
- **[CHANGELOG.md](../CHANGELOG.md)**: release history.
- **[DECISIONS.md](../DECISIONS.md)**: the design decisions behind the releases and the reasoning recorded for each, reconstructed from the commit history.
