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
self-reported revision. This first catalog schema deliberately cannot
attest independent inference reproduction: that needs a separate evidence
contract and review. Offline replay alone is insufficient.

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
A rerun has a new receipt ID. Review-state evolution and independent
reproduction links require a future append-only event schema.

See [receipt review](RECEIPT_REVIEW_V1.md) and
[public-hard reproduction](PUBLIC_HARD_V1.md).
