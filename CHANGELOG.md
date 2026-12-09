# Changelog

ReflexBench versions its benchmark definition separately from its tooling (see [VERSIONING.md](VERSIONING.md)). Every v1.x release keeps the v1.0.0 benchmark definition unchanged: `benchmark_version` stays `1.0.0`.

## v1.1.1 (2026-12-09)

Tooling and documentation only. The v1.0.0 benchmark definition is unchanged: the corpora, frozen procedures, `metrics.py`, the policy, the gate evaluator and the receipts under `results/` are byte-identical to the `v1.0.0` tag.

- **Probability mass is reported, not judged** (`tools/audit_v1_receipt.py`).
  - The 1e-5 check on the sum of a probability vector is removed. It was a tolerance that the v1.0.0 definition does not contain, and it rejected engines that round probabilities.
  - The audit report now includes `probability_mass`: the number of rows with a vector and the largest absolute deviation of a sum from 1.
  - Entries outside [0, 1] are still rejected.
- **No self-reproduction** (`tools/check_submission_index.py`).
  - A reproduction must name its `reproducer` in its review.
  - The reproducer must differ from the engine owner. This includes Brida's own engines, which by convention are catalogued under owner `brida-ai`.
  - The listing shows the reproducer.
  - The rule is a maintainer attestation checked for consistency, not proof of who ran the model.
- **Release:** versions set to 1.1.1, and `release/v1.1.1-manifest.json` pins this release. The `v1.0.0` and `v1.1.0` manifests are unchanged.
- **Hugging Face:** three of the frozen corpora (Public110 and Workflow Gates v1 and v2) are also published as [`brida-ai/reflexbench`](https://huggingface.co/datasets/brida-ai/reflexbench), linked from the README, `docs/INTEGRATORS.md` and `benchmark.json` (`huggingface_dataset`).

## v1.1.0 (2026-12-09)

v1.1.0 is a tooling and catalog release. The v1.0.0 benchmark definition is **unchanged**. The following are byte-identical to the `v1.0.0` tag, which has not moved:

- the corpora and case packs;
- the frozen procedures;
- `metrics.py`, the policy and the gate evaluator;
- the published receipts under `results/`.

The runner gained only a retry pre-check (see below); its scoring functions are unchanged. Two files were added after the tag (see below): `leaderboards/v1.json`, a machine-readable view of those same receipts, and `benchmark.json`, discovery metadata.

New results on the same lanes are comparable with the published ones, with one caveat. The top public-hard entry (TypeSafe Jev, 73.0%) completed after one explicit retry of a row that had failed with a provider HTTP 503. The retry is recorded in its consolidated receipt. The public-hard runner added in this release does not retry.

### Since v1.0.0

These changes landed on `main` after the `v1.0.0` tag and before the work below. None of them changes the benchmark definition.

- **Headline:** the README headline now shows the raw public-hard leaderboard instead of the Reflex Core results, and `RESULTS.md` was reordered to match ([#5](https://github.com/brida-ai/reflexbench/pull/5)).
- **Submission contract:** `SUBMIT_A_MODEL.md`, `FOR_LABS.md`, the result-submission JSON Schema, the template, `tools/validate_submission.py`, the result-submission issue template and a link from `CONTRIBUTING.md`.
- **Discovery files:** `benchmark.json`, `leaderboards/v1.json`, `docs/INTEGRATORS.md` and the badge.
- **Links:** links to the AlignmentBench evaluation layers.
- **Notice:** hosted Brida Reflex is archived; the benchmark is unaffected ([#7](https://github.com/brida-ai/reflexbench/pull/7)).

### Runner

- **Workflow Gate v2 retry preflight** ([#11](https://github.com/brida-ai/reflexbench/pull/11)).
  - **The problem:** the frozen Gate v2 procedure predeclares two transport retries with a 2000 ms backoff, but the runner defaults to zero. Running the documented command therefore produced a receipt that the frozen evaluator records as a formal gate failure on configuration alone.
  - **The fix:** before sending any request, the runner checks the frozen manifests. If the declared retry policy does not match, it stops and prints the exact flags to pass. It also stops if the manifests cannot be found.
  - **Opting out:** `--allow-procedure-deviation` still produces a knowingly non-conformant receipt.
  - **Docs:** `SUBMIT_A_MODEL.md` now lists the flags for each lane and asks for the full commit as `--engine-revision`.
- **Pinned public-hard runner** ([#10](https://github.com/brida-ai/reflexbench/pull/10)): `reflexbench/jevbench_public_http.py` runs the 111-case primary raw lane over `/v1/systemone` against the pinned public task file. It uses the frozen `metrics.py` and does not retry. See [docs/PUBLIC_HARD_V1.md](docs/PUBLIC_HARD_V1.md).

### Receipt review

- **Offline receipt review** ([#9](https://github.com/brida-ai/reflexbench/pull/9)): `tools/audit_v1_receipt.py` replays Public110 and Workflow Gate receipts against the frozen corpora, the pinned recipe registry and the frozen gate evaluator. `tools/audit_public_hard.py` does the same for public-hard. Receipt consistency is not proof of model identity or independent reproduction. See [docs/RECEIPT_REVIEW_V1.md](docs/RECEIPT_REVIEW_V1.md).
- **Row order is enforced** ([#12](https://github.com/brida-ai/reflexbench/pull/12)): receipt rows and failures must follow corpus order, because the frozen bootstrap depends on row order.
- **Answer forms:**
  - The audit accepts a choice given only as probabilities, and a binary probability given as `noul`, `probability`, `probabilityTrue`, `probability_true` or `probabilities.true`, as the frozen policy does.
  - The audit is stricter than the frozen policy in several ways. The policy clamps the binary probability and uses every other value as given. Among other things, the audit rejects:
    - a missing or mismatched answer type;
    - a confidence or probability outside [0, 1];
    - non-numeric or boolean probabilities;
    - choice or score labels that differ from the recipe's;
    - probability vectors whose sum differs from 1 by more than 1e-5.
  - The 1e-5 threshold is a format check of this tool, not part of the v1.0.0 definition. Receipts from engines that round probabilities to two to four decimals fail it.
- **Scope:** the audit tools read the current receipt format.
  - Of the v1.0.0 reference receipts in `results/v1/`, only the Workflow Gate v2 receipt replays with them. None of the seven public-hard leaderboard receipts does.
  - The others predate the current format, use another format, or are ablations the tools do not cover.
  - The reference receipts are not in the catalog and are not replayed in CI.

### Public submission catalog

- **Append-only catalog** ([#10](https://github.com/brida-ai/reflexbench/pull/10)): `submissions/v1/index.json` records reviewer-authorized public receipts. Each record pins its receipt and envelope by SHA-256, and CI replays every catalog record offline. Published records can't be modified or removed. The catalog does not rank models and does not admit anything to the leaderboard automatically. It starts empty.
- **Self-reported vs reproduced listing** ([#12](https://github.com/brida-ai/reflexbench/pull/12)). Each record is listed in `submissions/v1/listing.json` as `self-reported`, `reproduced`, `superseded` or `withdrawn`.
  - A maintainer reproduction is a separate record that pins the same engine owner, name and full revision on the same lane and corpus. The reviewing maintainer asserts that they re-ran the model. The catalog does not record who submitted a record.
  - `reproduced` means a maintainer re-ran the pinned revision. The label does not depend on how closely the two receipts agree.
  - When a current reproduction exists, the listing shows the reproducer's numbers.
  - Row-level agreement between the two receipts is published as measured, with **no tolerance threshold**.
  - Supersede and withdraw statuses are append-only events. A withdrawn record stays in the listing, marked `withdrawn`.
  - See [docs/SUBMISSION_INDEX_V1.md](docs/SUBMISSION_INDEX_V1.md).
- **Hardening from code review** ([#12](https://github.com/brida-ai/reflexbench/pull/12)):
  - published record order is fixed, and new records can only be appended;
  - a pinned revision must be a full 40-hex commit or a 64-hex digest;
  - a replacement must come later in the index;
  - a reproduction is rejected if its receipt content equals any indexed receipt, or if its rows equal the original's;
  - catalog files must be plain files, not symlinks;
  - CI fails, instead of skipping the append-only comparison, when the base commit is missing.

### Governance

- **CODEOWNERS** ([#13](https://github.com/brida-ai/reflexbench/pull/13)): every change requests review from a maintainer.
- **Branch protection:** `main` is protected. The CI check is required and the branch must be up to date. Force-push and deletion are disabled. With a single maintainer, code-owner approval is not required.
- **Release manifest:** `release/v1.1-manifest.json` pins the files of this release. `release/v1-manifest.json` still describes the `v1.0.0` tag and is not modified. `tools/build_release_manifest.py` now requires `--manifest`, so it cannot overwrite the frozen v1.0.0 manifest by default.
- **Versions:** the release version (1.1.0) is separate from the benchmark version (1.0.0); see [VERSIONING.md](VERSIONING.md).

## v1.0.0

The initial frozen benchmark definition. See the [`v1.0.0` tag](https://github.com/brida-ai/reflexbench/releases/tag/v1.0.0) and [`release/v1-manifest.json`](release/v1-manifest.json).
