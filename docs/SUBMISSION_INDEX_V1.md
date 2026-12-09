# Public submission index v1

`submissions/v1/index.json` is an append-only catalog of public,
reviewer-authorized result receipts. It is separate from
`leaderboards/v1.json` and does not rank or automatically accept models.
The benchmark definition remains 1.0.0.

Each record consists of the original receipt, its result envelope, and a
review snapshot. The record ID is the lowercase SHA-256 of the receipt.
Both artifact references contain a repository-relative path and SHA-256;
put the files under `submissions/v1/`. Paths must be normalized and
cannot traverse directories or reference symlinks. The envelope references
exactly the same receipt.

Example structure (placeholders, not a valid submission):

```json
{
  "id": "RECEIPT_SHA256",
  "envelope": {
    "path": "submissions/v1/example/envelope.json",
    "sha256": "ENVELOPE_SHA256"
  },
  "receipt": {
    "path": "submissions/v1/example/receipt.json",
    "sha256": "RECEIPT_SHA256"
  },
  "review": {
    "publication_authorized": true,
    "receipt_consistent": true,
    "identity": "declared",
    "adapter": "pending",
    "protocol": "pending",
    "formal_gate_pass": null,
    "inference_reproduction": "not_attested",
    "note": "Public reviewer note; no private correspondence or credentials."
  }
}
```

Review fields are independent. Identity can be `declared` or `verified`;
adapter `pending` or `reviewed`; protocol `pending`, `conformant` or
`deviation`. A protocol conformance claim requires adapter review; a formal
gate can fail on quality even with a conformant protocol. Formal gate pass
is boolean for workflow gates and null for public110/public-hard. A
`verified` identity is a maintainer attestation, not established by a
self-reported revision. Offline replay alone never establishes
reproduction: a reproduction is its own record with its own receipt (see
below), and `inference_reproduction` stays `not_attested` on every other
record.

Use the existing result envelope with lane `public-hard`, `public110`,
`workflow-gate-v1` or `workflow-gate-v2`. Include corpus hash/count,
engine and adapter revisions, run command and date, and development-use
disclosure. If used for development, describe it. A publication catalog
entry supports the envelope's defined metrics; additional diagnostics
remain in the raw receipt.

```sh
python3 tools/check_submission_index.py \
  --registry /path/to/pinned/reflex-registry \
  --public-hard-tasks /path/to/hard.jsonl
```

Only required lane inputs need be supplied. The checker validates the
envelope, artifact digests, model/revision association, lane identity,
metric consistency and offline receipt replay. It does not establish
ownership, authorize publication, or verify arbitrary reviewer assertions.
For historical append-only checks, pass an earlier index with
`--previous-index`. Do not mutate previously published records or artifacts.
A rerun has a new receipt ID.

## Listing: self-reported, reproduced, superseded, withdrawn

Records never change after publication. A record's status comes from
later records and events, and is derived into
`submissions/v1/listing.json`:

| Listing | Meaning |
| --- | --- |
| `self-reported` | The submitter ran the model; the receipt replays consistently offline. |
| `reproduced` | A maintainer re-ran the same engine and revision on the same lane and published a second receipt that is still current. Applies to both records, whatever the row-level agreement. |
| `superseded` | A later record of the same engine and lane replaces this one, for example a rerun pinned to a full commit. |
| `withdrawn` | The record no longer counts as a result. It stays in the listing, marked `withdrawn`, with the reason in the event note. |

Precedence is withdrawn, superseded, reproduced, then self-reported.

A reproduction is a normal record with `"reproduces": "<earlier record ID>"`,
`review.inference_reproduction` set to `maintainer_reproduced`, and
`review.reproducer` naming who ran it. **An engine's owner cannot reproduce
its own engine**: `reproducer` must differ from the engine owner (compared
ignoring case and surrounding whitespace). This applies to Brida's own
engines too: by convention they are catalogued with engine owner
`brida-ai`, and Brida maintainers sign reproductions as `brida-ai`. Nothing
enforces this convention, and the comparison does not catch variants such
as `Brida AI` or `brida_ai`. The names are free text, so
the rule is a maintainer attestation that the catalog checks for
consistency, not proof of who ran the model. `reproducer` appears only on reproductions and is shown in the
listing. It must
use the same lane, corpus, engine owner, engine name and a pinned engine
revision. A pinned revision is a full 40-hex commit or a 64-hex SHA-256
(optionally `sha256:`-prefixed); branch names, `local`, `HEAD` and short
hashes are rejected. It must reference an earlier original submission, not
another reproduction. A receipt whose content equals any indexed receipt,
or whose rows equal the original's, is rejected. That is the only automated
check that the reproduction is a separate run. The re-run itself is asserted
by the reviewing maintainer. A withdrawn
or superseded reproduction no longer credits the original.

Each listing entry carries its own replayed `metrics` (completion rate,
semantic and operational accuracy, formal gate status). When a current
reproduction exists, `shown_metrics_from` names it and `shown_metrics`
copies the reproducer's numbers, which are the ones to display; the entry's
own `metrics` remain the self-reported values.

Each reproduction carries row-level agreement with the original:
`rows_compared`, `same_correctness`, `only_in_one`, and
`operational_same_correctness` on workflow lanes. Rows are matched by
frozen case index (workflow lanes) or task ID (public-hard). Disagreement is
published as measured; there is no tolerance threshold that turns a
difference into a pass or a fail.

Status changes are an optional, append-only `events` array in the index;
an earlier index's events must remain an exact prefix:

```json
{"record": "RECEIPT_SHA256", "status": "superseded",
 "replaced_by": "NEWER_RECEIPT_SHA256", "date": "2026-12-09",
 "note": "Rerun pinned to the full model commit."}
```

`superseded` requires a replacement that appears later in the index, with
the same lane and engine; `withdrawn` uses `"replaced_by": null`. A record
has at most one such event.

Published records must stay first and in their original order; new records
are appended. `index.json` and `listing.json` must be plain files: CI rejects
symlinks under `submissions/` and fails, rather than skipping the
append-only comparison, when the base commit cannot be fetched.
After changing the index, regenerate the view:

```sh
python3 tools/check_submission_index.py --write-listing
```

Without the flag, the checker fails if `listing.json` is missing or stale.

See [receipt review](RECEIPT_REVIEW_V1.md) and
[public-hard reproduction](PUBLIC_HARD_V1.md).
