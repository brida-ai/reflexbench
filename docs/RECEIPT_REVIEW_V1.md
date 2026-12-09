# Offline review of v1 submissions

This reviewer checks consistency of the current HTTP runner receipts for three
Brida-authored frozen corpora. It is not a model execution, model attestation,
or acceptance decision. The 111-case external public-hard headline lane is
separate and is not handled by this tool.

## Pre-release intake

Restricted weights or a hosted endpoint are not themselves disqualifying.
A pre-release review may remain private. Obtain the submitting team's
authorization before publishing a pre-release result. Use the same evidence
requirements regardless of the model owner.

Keep the original receipt immutable: record its retrieval source, revision,
SHA-256, receipt date, model/checkpoint revision, adapter revision, command,
runtime/hardware, preprocessing, and development-use disclosure. Never replace
an original receipt with a corrected one. A rerun is a new artifact.

## Offline receipt replay

Obtain the pinned public recipe registry separately:

```sh
git clone https://github.com/brida-ai/reflex.git reflex-registry
git -C reflex-registry checkout --detach 8e2eafa413b1312ebc61c93ff4c6ebeb4c6d8ca4
python3 tools/audit_v1_receipt.py --lane public110 --receipt receipt.json --registry reflex-registry
```

Other supported lanes: `workflow-gate-v1` and `workflow-gate-v2`.
The tool checks the frozen corpus and recipe hashes; row-index coverage,
expected branch and metadata; deterministic policy replay; probability
ranges and supplied vector labels/mass; summary and slice consistency; and
request/retry accounting. Missing failure transport metadata remains visible.
It covers the current receipt schema, all questions, no ensemble and no
native permutations. Older receipt formats and other experimental ablations
require separate review, not silent conversion. Of the v1.0.0 reference
receipts in `results/v1/`, only the Workflow Gate v2 receipt is in a format
this tool replays.

The audit is stricter than the frozen policy. The policy clamps the binary
probability and uses every other value as given. Among other things, the
audit rejects:

- a missing or mismatched answer type;
- a confidence or probability outside [0, 1];
- non-numeric or boolean probabilities;
- choice or score labels that differ from the recipe's.

Probability mass is reported, not judged. The policy uses probability
vectors as given, so any threshold on their sum would be a tolerance the
v1.0.0 definition does not contain. The audit report includes
`probability_mass`: the number of rows with a probability vector and the
largest absolute deviation of a vector's sum from 1. Engines that round
probabilities to a few decimals show a small deviation; that is disclosed,
not rejected. This value appears in the audit output only, not in the
catalog listing.

Public110 contains historical repeated case labels: match by frozen row
index, not label alone. The workflow gates require unique case IDs. Rows and
failures must appear in increasing case order, as the runner writes them:
the frozen bootstrap is order-sensitive, so a reordered receipt is rejected.

The original frozen gate evaluator is reused for the workflow lanes.
In particular, workflow-gate-v2 requires two configured transport retries
and 2,000 ms backoff, even if no retry was actually necessary.

Exit zero indicates receipt consistency, not gate passage. Inspect
`formal_gate.pass` and its individual checks separately. No receipt-only
check proves that the declared checkpoint produced the answers, that hidden
adapter behavior preserved the request, or that the run was uncontaminated.

## Review state

- Submitted: receipt and provenance received.
- Receipt consistent: offline checks pass, with scope/limitations recorded.
- Protocol conformant: applicable frozen procedure checks pass and adapter
  behavior/provenance reviewed. A formal gate FAIL remains recorded.
- Independently reproduced: maintainers execute the pinned model or endpoint
  under the declared procedure, and publish a separate reproduction receipt.

Do not use the public badge or canonical leaderboard as an automatic result
of offline review. Publish only after the evidence contract and applicable
permissions are satisfied. Keep raw, policy, and ensemble lanes distinct.
