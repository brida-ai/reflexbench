# Versioning

ReflexBench versions benchmark definitions, not marketing snapshots.

- **v1.0.0** freezes the initial public task/corpus/scoring contract.
- **v1.x** may add new engine runs, new hardware measurements, documentation fixes or additional receipts against the unchanged v1 benchmark.
- **v2.0.0** is required when task cases, expected outputs, scoring semantics, primary selection rules or benchmark composition change in a way that breaks direct comparability.

Two version numbers are in use:

- **Benchmark version** (`1.0.0`): what results are comparable against. It appears in `benchmark.json`, `leaderboards/v1.json`, the submission catalog and schema, and the release manifests' `benchmark_version`.
- **Release version** (`1.1.0` and later): the tagged state of the repository's tooling and documentation. It appears in the Git tag, `pyproject.toml`, `reflexbench/__init__.py` and `CITATION.cff`. A release can change tooling, checks and documentation without changing the benchmark version.

Historical benchmark versions stay available. Newer results do not rewrite old receipts.

A case that has been inspected/tuned against remains development evidence even if a later ReflexBench version reuses it. A new pristine gate requires new uninspected cases.
