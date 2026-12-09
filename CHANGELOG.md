# Changelog

ReflexBench versions its benchmark definition separately from its tooling (see [VERSIONING.md](VERSIONING.md)). Every v1.x release keeps the v1.0.0 benchmark definition unchanged: `benchmark_version` stays `1.0.0`.

## v1.1.0 (unreleased)

v1.1.0 is a tooling and catalog release. The v1.0.0 benchmark definition is **unchanged**: corpora, case packs, metrics, scoring, frozen procedures and evaluators, published results, `leaderboards/v1.json` and the `v1.0.0` tag stay exactly as released. Results produced under v1.1.0 are directly comparable with v1.0.0 results.

### Runner

- **Workflow Gate v2 retry preflight** ([#11](https://github.com/brida-ai/reflexbench/pull/11)).
  - **The problem:** the frozen Gate v2 procedure predeclares two transport retries with a 2000 ms backoff, but the runner defaults to zero. Running the documented command therefore produced a receipt that the frozen evaluator records as a formal gate failure on configuration alone.
  - **The fix:** before sending any request, the runner checks the frozen manifests. If the declared retry policy does not match, it stops and prints the exact flags to pass. It also stops if the manifests cannot be found.
  - **Opting out:** `--allow-procedure-deviation` still produces a knowingly non-conformant receipt.
  - **Docs:** `SUBMIT_A_MODEL.md` now lists the flags for each lane and asks for the full commit as `--engine-revision`.
- **Pinned public-hard runner** ([#10](https://github.com/brida-ai/reflexbench/pull/10)): `reflexbench/jevbench_public_http.py` runs the 111-case primary raw lane over `/v1/systemone` against the pinned public task file. See [docs/PUBLIC_HARD_V1.md](docs/PUBLIC_HARD_V1.md).

### Receipt review

- **Offline receipt review** ([#9](https://github.com/brida-ai/reflexbench/pull/9)): `tools/audit_v1_receipt.py` replays Public110 and Workflow Gate receipts against the frozen corpora, the pinned recipe registry and the frozen gate evaluator. `tools/audit_public_hard.py` does the same for public-hard. Receipt consistency is not proof of model identity or independent reproduction. See [docs/RECEIPT_REVIEW_V1.md](docs/RECEIPT_REVIEW_V1.md).
- **Row order is enforced** ([#12](https://github.com/brida-ai/reflexbench/pull/12)): receipt rows and failures must follow corpus order, because the frozen bootstrap depends on row order.
- **Answer forms:** the audit accepts every answer form the frozen policy accepts, including a choice given only as probabilities and a binary probability given as `probabilities.true`.

### Public submission catalog

- **Append-only catalog** ([#10](https://github.com/brida-ai/reflexbench/pull/10)): `submissions/v1/index.json` records reviewer-authorized public receipts. Each record pins its receipt and envelope by SHA-256 and is replayed offline in CI. Published records can't be modified or removed. The catalog does not rank models and does not admit anything to the leaderboard automatically.
- **Self-reported vs reproduced listing** ([#12](https://github.com/brida-ai/reflexbench/pull/12)). Each record is listed in `submissions/v1/listing.json` as `self-reported`, `reproduced`, `superseded` or `withdrawn`.
  - A maintainer reproduction is a separate record that pins the same engine owner, name and full revision on the same lane and corpus.
  - When a current reproduction exists, the listing shows the reproducer's numbers.
  - Row-level agreement between the two receipts is published as measured, with **no tolerance threshold**.
  - Supersede and withdraw statuses are append-only events.
  - See [docs/SUBMISSION_INDEX_V1.md](docs/SUBMISSION_INDEX_V1.md).
- **Hardening from independent review** ([#12](https://github.com/brida-ai/reflexbench/pull/12)):
  - published record order is fixed, and new records can only be appended;
  - a pinned revision must be a full 40-hex commit or a 64-hex digest;
  - a replacement must come later in the index;
  - copied receipts are rejected as reproductions;
  - catalog files must be plain files, not symlinks;
  - CI fails, instead of skipping the append-only comparison, when the base commit is missing.

### Governance

- **CODEOWNERS** ([#13](https://github.com/brida-ai/reflexbench/pull/13)): routes every change to the checker, CI, runner, frozen corpora and manifests, catalog, leaderboards, release manifests and results to a maintainer. `main` is protected: CI is required, and force-push and deletion are disabled.
- **Release manifest:** `release/v1.1-manifest.json` pins the files of this release. `release/v1-manifest.json` still describes the `v1.0.0` tag and is not modified.

## v1.0.0

The initial frozen benchmark definition. See the [`v1.0.0` tag](https://github.com/brida-ai/reflexbench/releases/tag/v1.0.0) and [`release/v1-manifest.json`](release/v1-manifest.json).
