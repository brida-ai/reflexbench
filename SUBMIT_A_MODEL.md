# Submit a model to ReflexBench

ReflexBench accepts reproducible third-party model results against frozen benchmark versions.

The goal is simple: if you maintain a System One model, typed decision model, probabilistic decision engine, or compatible hosted API, you should be able to run the same public protocol and submit evidence without changing benchmark semantics.

## 1. Pick the frozen benchmark version

For v1, do not edit tasks or scoring. Check out a release tag and verify every file against its release manifest before running:

```bash
git checkout v1.1.1
python3 tools/build_release_manifest.py --manifest release/v1.1.1-manifest.json --check
```

`tools/check_public_release.py` is a separate content scan for forbidden paths and secrets; it does not check hashes.

A material task/scoring change belongs in a future benchmark version, not a v1 result submission.

## 2. Implement or configure an adapter

A compatible engine must map the canonical ReflexBench task shapes to the engine's public interface without changing task meaning:

- Binary / Noul
- Choice
- Score

Provider-specific transport/authentication is allowed. Provider-specific semantic rewriting that changes the task is not considered a comparable v1 run.

Use the existing provider-neutral HTTP runner as the reference contract:

```bash
PYTHONPATH=reflexbench python3 reflexbench/systemone_reflex_runner.py --help
```

## 3. Pin identity

Every submitted result must identify, when observable:

- model/engine owner;
- canonical model/engine name;
- immutable model/checkpoint revision;
- adapter/runner code revision;
- benchmark version;
- corpus/manifests SHA-256;
- local hardware or hosted deployment boundary;
- date of execution;
- retry/failure behavior.

Do not use an ambiguous wire alias as model identity. Pass the full repository commit you will publish as `--engine-revision`, not `local` or `main`: a receipt can only be bound to a checkpoint it names, and serving code can change between commits that share the same weights.

### Lane-specific runner flags

Some frozen lanes predeclare their transport behavior. The runner defaults to zero retries, so pass the frozen values explicitly:

| Lane | Corpus | Required transport flags |
| --- | --- | --- |
| Public110 | `corpora/reflex-public-fixtures-8e2eafa.jsonl` | none (defaults) |
| Workflow Gate v1 | `corpora/reflex-core-v1-workflow-gate-v1.jsonl` | none (defaults) |
| Workflow Gate v2 | `corpora/reflex-core-v1-workflow-gate-v2.jsonl` | `--transport-retries 2 --transport-retry-backoff-ms 2000` |

The runner refuses a frozen lane whose predeclared retry policy does not match. The frozen evaluator would otherwise record the receipt as a formal gate failure even if no transport error occurred. `--allow-procedure-deviation` exists only to produce a knowingly non-conformant receipt.

## 4. Keep failures

Do not drop failed rows, unsupported task shapes, timeouts, provider errors or retries from the evidence. Completion rate is part of the result.

## 5. Produce machine-readable receipts

Submit the raw ReflexBench result receipt(s), not only a screenshot or aggregate table. The receipt should preserve per-row outputs/probabilities when the engine exposes them and enough metadata to reproduce the aggregation.

Before submitting:

```bash
python3 tools/check_claims.py .
python3 tools/check_public_release.py .
```

For the three Brida-authored v1 corpus lanes, see the [offline receipt review guide](docs/RECEIPT_REVIEW_V1.md). It separates receipt consistency, formal gate passage, and independent inference reproduction. The primary 111-case public-hard lane is separate; see the [pinned upstream corpus and reproduction guide](docs/PUBLIC_HARD_V1.md).

## 6. Open a result PR

A result PR should contain:

1. raw receipt(s) and the result envelope under `submissions/v1/<lab>/<run>/` (see the [submission catalog](docs/SUBMISSION_INDEX_V1.md));
2. the exact command/procedure used;
3. adapter code if a new public adapter is required;
4. no edits to `RESULTS.md` or `leaderboards/`: leaderboard admission is a separate maintainer review (see [PUBLIC_HARD_V1.md](docs/PUBLIC_HARD_V1.md));
5. a note describing whether the benchmark was used during model/prompt/threshold development.

If the benchmark influenced model selection, tuning, calibration or thresholds, say so. That result may still be useful development evidence, but should not be represented as pristine held-out evidence.

For published external receipts, see the [public submission index](docs/SUBMISSION_INDEX_V1.md). Catalog inclusion alone does not admit a result to the canonical leaderboard.

## 7. Optional badge

After a result is published in the catalog (`submissions/v1/index.json`), model authors may use:

```markdown
[![Evaluated on ReflexBench v1](https://img.shields.io/badge/ReflexBench-v1-2eaadc)](https://github.com/brida-ai/reflexbench)
```

Use the badge to indicate that a result exists in the public ReflexBench record, not as an endorsement or universal quality ranking.

## Questions / pre-release models

For public questions, open a GitHub issue using the **Model / result submission** template.

For a pre-release model where public disclosure is not yet possible, contact Brida through the public contact surface at https://www.brida.ai/ and reference ReflexBench. Private evaluation does not automatically become a public canonical result.
