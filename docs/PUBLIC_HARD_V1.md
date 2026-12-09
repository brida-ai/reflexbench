# Reproduce the v1 primary raw-engine lane

The launch leaderboard uses 111 decisions from Benchmark Heaven's public
JevBench hard tier, not the 110 Brida product fixtures. The source project is
[fstandhartinger/jevbench](https://github.com/fstandhartinger/jevbench),
not an identically named benchmark maintained elsewhere.

The upstream [hard-tier data card](https://github.com/fstandhartinger/jevbench/blob/609a664e81f46e03731600bd7bd9f1b7a61257c5/datasets/HARD-TIER.md)
declares MIT for the public split. Keep upstream attribution and license;
this repository does not redistribute the tasks or request the upstream
held-out split.

## Obtain exactly the historical bytes

```sh
curl --fail --location --output hard.jsonl \
  https://raw.githubusercontent.com/fstandhartinger/jevbench/609a664e81f46e03731600bd7bd9f1b7a61257c5/datasets/public/hard.jsonl
python3 -c 'import hashlib,pathlib; p=pathlib.Path("hard.jsonl"); assert hashlib.sha256(p.read_bytes()).hexdigest()=="89e9e6becb33ed88c1de7d42dcc87531b2fb64cfaef4e1986faf7c37b3f80ebb"'
```

This exact SHA-256 appears in all seven historical primary-lane receipts.
The file has 111 rows: 67 Choice, 38 Noul and 6 Score. Preserve state,
question, label order, expected outputs and row order. Do not reserialize
the file before validating its hash.

## Run one explicitly configured endpoint

Use the included Python standard-library runner against your reviewed
System One adapter. For example, for a local endpoint:

```sh
PYTHONPATH=reflexbench python3 reflexbench/jevbench_public_http.py \
  --tasks hard.jsonl --base-url http://127.0.0.1:8000 \
  --engine example-engine --model example-model \
  --engine-revision YOUR_IMMUTABLE_REVISION \
  --output results-public-hard.json
```

The runner checks the hash before inference, makes one separate warm-up
call and one measured request per task, and retains failed rows. It sends
the original state and question using the historical decision question ID.
There is no order ensemble or semantic rewrite. The frozen scorer
normalizes valid probability vectors in the upstream label order and uses
first-index tie breaking. Score error uses the expected ordinal level.
New receipts preserve raw probabilities as well as the normalized vector.
Invalid probabilities are recorded as failures rather than repaired.

For a hosted endpoint use `--auth-mode bearer` or `x-api-key` and set
`REFLEXBENCH_API_KEY` in the environment. Never include credentials in
a submission. Hosted data transfer, endpoint access and costs are your
responsibility. Use a distinct output path for every attempt; an incomplete
run exits nonzero after writing the failure ledger.

## Offline review and submission

```sh
python3 tools/audit_public_hard.py --tasks hard.jsonl --receipt results-public-hard.json
```

This audit supports new raw receipts produced by the runner, not historical
consolidated or experimental receipts. It verifies task identity, case
coverage, stored probabilities, predictions, metrics and latency
aggregation. It does not establish that a particular checkpoint generated
the probabilities. Include your adapter revision, exact command, deployment
boundary, hardware, and benchmark-use disclosure in the submission envelope.

Completion and raw accuracy remain separate. Do not insert incomplete,
development-tuned, unreviewed or supplemental workflow scores in the
canonical board by editing the table. Any leaderboard admission requires a
separate maintainer review under the frozen v1 methodology.
