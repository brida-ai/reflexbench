#!/usr/bin/env python3
"""Offline consistency review of current-runner receipts for three v1 lanes.

Does not execute a model, attest its identity, or establish benchmark eligibility.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "reflexbench"))
from evaluate_core_v1_workflow_gate import evaluate
from reflexbench_policy import apply_declarative_policy
from registry_identity import registry_identity
from systemone_reflex_runner import grouped, sha256_file, source_row_metadata, summarize

REGISTRY = "8e2eafa413b1312ebc61c93ff4c6ebeb4c6d8ca4"
LANES = {
    "public110": ("reflex-public-fixtures-8e2eafa.jsonl", 110,
                  "06b87e1285bf0385478a0c48b2254d1925f8f98a45b215abce4a60ad08df98b7",
                  "8a23b8ed5c55b7c3a7f24de8639ec4f67b536c6eb2867130b754e755baf12b86"),
    "workflow-gate-v1": ("reflex-core-v1-workflow-gate-v1.jsonl", 150,
                         "f6b84150f3a626e61323383e1fed85615202be1dc6bef3f6682cbc9bf87bbec4",
                         "a0d21582d44ada9063b818e930a0d0d0dedfac56547d9fdb09825c13dd2a181e"),
    "workflow-gate-v2": ("reflex-core-v1-workflow-gate-v2.jsonl", 150,
                         "059208437813359a2cf47cab7238c7fe6d8e2f27b4b2d87337b3d2c809bafbea",
                         "807d41f757849806409928da0c451ea2e1078a579535840679ab9317ea6a5d62"),
}
MANIFESTS = {
    "workflow-gate-v1": ("2026-09-22-reflex-core-v1-workflow-gate",
                         "5f485d1bb424df59482f9eef633b560df58c3797990a0142a2b4199bec7edf60",
                         "9f7c79c3ac7e735bcd42ae640b2155a35f5cff63b6c2e32f09da32283dbd4a66"),
    "workflow-gate-v2": ("2026-09-22-reflex-core-v1-workflow-gate-v2",
                         "8e5120af9be0a1a1dd3c7958763745eb4c530a2629b5e27c25ea16eaa7f83279",
                         "048c7db3843562f028e328127f18bce65d32446cd15248b5d3c16c529874f715"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, f"duplicate JSON key: {key}")
        out[key] = value
    return out


def reject_constant(value):
    raise ValueError(f"non-finite JSON: {value}")


def decode(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def count(x):
    return type(x) is int and x >= 0


def equal(a, b):
    if isinstance(b, dict):
        return isinstance(a, dict) and a.keys() == b.keys() and all(equal(a[k], v) for k, v in b.items())
    if type(b) is float:
        return number(a) and math.isclose(a, b, abs_tol=1e-10, rel_tol=1e-10)
    return type(a) is type(b) and a == b


def validate_answer(answer, recipe, label):
    """Check an answer's form. Returns |sum(probabilities) - 1|, or None without a vector.

    The frozen policy uses probability vectors as given, so the mass deviation is
    reported, not judged: any threshold here would be a tolerance the v1.0.0
    definition does not contain."""
    deviation = None
    policy = recipe["declarative_policy"]
    question = recipe["questions"][policy["questionId"]]
    kind = policy["type"]
    require(answer.get("type") in (("binary", "noul") if kind == "binary" else (kind,)),
            f"{label}: answer type mismatch")
    if "confidence" in answer:
        c = answer["confidence"]
        require(number(c) and 0 <= c <= 1, f"{label}: invalid confidence")
    if kind == "binary":
        # The frozen policy accepts these keys. The audit takes the first one present
        # and, unlike the policy, requires it to be a number in [0, 1].
        p = next((answer[k] for k in ("noul", "probability", "probabilityTrue", "probability_true")
                  if k in answer), None)
        if p is None and isinstance(answer.get("probabilities"), dict):
            p = answer["probabilities"].get("true")  # the frozen policy accepts this form too
        require(number(p) and 0 <= p <= 1, f"{label}: invalid binary probability")
    if kind == "score":
        score = answer.get("score")
        require(number(score) and 0 <= score <= len(question["criteria"]) - 1, f"{label}: invalid score")
    if "probabilities" in answer:
        probs = answer["probabilities"]
        require(isinstance(probs, dict) and probs and all(number(v) and 0 <= v <= 1 for v in probs.values()),
                f"{label}: invalid probability vector")
        deviation = abs(sum(probs.values()) - 1.0)
        if kind == "choice":
            require(set(probs) == set(question["criteria"]), f"{label}: choice label drift")
        if kind == "score":
            require(set(probs) == {str(i) for i in range(len(question["criteria"]))},
                    f"{label}: score level drift")
    if kind == "choice":
        choice = answer.get("choice")
        if choice is None:
            # The frozen policy selects the argmax when only probabilities are given.
            require(isinstance(answer.get("probabilities"), dict) and answer["probabilities"],
                    f"{label}: choice answer has neither a choice nor probabilities")
        else:
            require(isinstance(choice, str) and choice in question["criteria"], f"{label}: invalid choice")
    return deviation


def replay(receipt, cases, recipes):
    require(receipt["schema"] == "brida.reflexbench.reflex-http-result/v1alpha1", "receipt schema")
    ab = receipt["ablation"]
    require(ab.get("question_mode") == "all" and ab.get("choice_ensemble") == "none"
            and "native_permutations" in ab and ab["native_permutations"] is None,
            "unsupported ablation: audit covers all questions, no ensemble/permutations")
    max_retries, backoff = ab["transport_retries"], ab["transport_retry_backoff_ms"]
    require(count(max_retries) and number(backoff) and backoff >= 0, "invalid retry configuration")
    rows, failures = receipt["rows"], receipt["failures"]
    require(isinstance(rows, list) and isinstance(failures, list), "rows/failures must be arrays")
    ids = [source_row_metadata(c, i)["case_id"] for i, c in enumerate(cases)]
    # Public110 has historical duplicate case labels; the frozen row index is
    # the identity for replay. Workflow gate evaluator separately requires unique IDs.
    duplicate_source_labels = len(cases) - len(set(ids))
    seen = set()
    attempts = retries = unknown_transport = 0
    mass_deviations = []
    for completed, items in ((True, rows), (False, failures)):
        previous = -1
        for row in items:
            i = row["index"]
            require(count(i) and i < len(cases) and i not in seen, "unknown or duplicate case index")
            # The runner writes corpus order; the frozen bootstrap depends on row order.
            require(i > previous, "rows and failures must be in increasing case order")
            previous = i
            seen.add(i)
            case = cases[i]
            label = ids[i]
            for k, v in {**source_row_metadata(case, i), "use_case": case["useCase"]}.items():
                require(row.get(k) == v, f"{label}: {k} drift")
            transport = row.get("transport")
            if completed:
                require(isinstance(transport, dict) and transport.get("secondary") is None,
                        f"{label}: unexpected secondary call")
                transport = transport.get("primary")
            if transport is None and not completed:
                # A semantic failure after HTTP response may lack transport metadata in v1.
                unknown_transport += 1
            else:
                require(isinstance(transport, dict), f"{label}: missing transport ledger")
                a, r = transport["attempts"], transport["retries_used"]
                require(count(a) and count(r) and a == r + 1 and r <= max_retries,
                        f"{label}: invalid retry ledger")
                attempts += a
                retries += r
            if not completed:
                require(isinstance(row.get("error_type"), str) and bool(row["error_type"]),
                        f"{label}: missing failure type")
                continue
            recipe = recipes[case["useCase"]]
            answer = row["answer"]
            deviation = validate_answer(answer, recipe, label)
            if deviation is not None:
                mass_deviations.append(deviation)
            dec = apply_declarative_policy(recipe["declarative_policy"], answer)
            expected = case["expectedBranch"]
            fields = {"expected_branch": expected, "policy_type": recipe["declarative_policy"]["type"],
                      "semantic_branch": dec.semantic_branch, "operational_branch": dec.operational_branch,
                      "selected_probability": dec.selected_probability,
                      "semantic_correct": dec.semantic_branch == expected,
                      "operational_correct": dec.operational_branch == expected, "ensemble_used": False}
            for k, v in fields.items():
                require(k in row and equal(row[k], v), f"{label}: {k} mismatch")
            require(number(row["latency_ms"]) and row["latency_ms"] >= 0, f"{label}: invalid latency")
    require(len(seen) == len(cases), "missing cases")
    completion = {"completed": len(rows), "failed": len(failures), "rate": len(rows)/len(cases)}
    require(equal(receipt["completion"], completion), "completion mismatch")
    run = receipt["run"]
    require(equal(run["successful_decisions"], len(rows)), "successful decision count mismatch")
    require(count(run["http_requests"]) and count(run["transport_retry_requests"]), "invalid run counters")
    require(run["http_requests"] == len(cases) + run["transport_retry_requests"], "request count mismatch")
    if unknown_transport == 0:
        require(run["http_requests"] == attempts and run["transport_retry_requests"] == retries,
                "transport aggregate mismatch")
    else:
        require(attempts <= run["http_requests"] <= attempts + unknown_transport*(max_retries+1)
                and retries <= run["transport_retry_requests"] <= retries + unknown_transport*max_retries,
                "partial transport ledger inconsistent")
    summary = summarize(rows)
    require(equal(receipt["summary"], summary), "summary mismatch")
    for field, key in (("by_difficulty","difficulty"),("by_case_class","difficulty"),
                       ("by_language","language"),("by_evidence_class","evidence_class"),
                       ("by_policy_type","policy_type"),("by_use_case","use_case")):
        require(equal(receipt[field], grouped(rows,key)), f"{field} mismatch")
    return {"completion": completion, "summary": summary, "unknown_failure_transport": unknown_transport,
            "duplicate_source_labels": duplicate_source_labels,
            # Reported as measured, with no threshold (see docs/RECEIPT_REVIEW_V1.md).
            "probability_mass": {"rows_with_vector": len(mass_deviations),
                                 "max_abs_deviation": max(mass_deviations, default=None)},
            "rescues": sum(not r["semantic_correct"] and r["operational_correct"] for r in rows),
            "harms": sum(r["semantic_correct"] and not r["operational_correct"] for r in rows)}


def audit(lane, path, registry):
    name, n, digest, registry_digest = LANES[lane]
    corpus = ROOT / "corpora" / name
    require(sha256_file(corpus) == digest, "local frozen corpus hash mismatch")
    cases = [decode(line) for line in corpus.read_text().splitlines() if line.strip()]
    require(len(cases) == n, "frozen corpus size mismatch")
    receipt = decode(path.read_text())
    require(equal(receipt["corpus"], {"path_name": name, "rows": n, "sha256": digest}),
            "receipt corpus identity mismatch")
    workflows = {c["useCase"] for c in cases}
    identity = registry_identity(registry, workflows)
    require(identity["revision"] == REGISTRY and identity["custom_reflex_manifest_sha256"] == registry_digest
            and equal(receipt["registry"], identity), "frozen registry identity mismatch")
    recipes = {w: decode((registry/"examples"/"use-cases"/w/"custom-reflex.json").read_text())
               for w in workflows}
    result = replay(receipt, cases, recipes)
    report = {"lane": lane, "receipt_sha256": sha256_file(path), "receipt_consistent": True,
              "model_identity_verified": False, "inference_reproduced": False,
              "declared_engine": receipt["engine"], **result}
    if lane in MANIFESTS:
        base, case_sha, proc_sha = MANIFESTS[lane]
        m = ROOT/"manifests"/(base+"-cases.json")
        p = ROOT/"manifests"/(base+"-procedure.json")
        require(sha256_file(m) == case_sha and sha256_file(p) == proc_sha, "frozen gate manifest drift")
        gate = evaluate(decode(p.read_text()), decode(m.read_text()), corpus, receipt, registry)
        report["formal_gate"] = {"pass": gate["gate_pass"], "checks": gate["gate_checks"],
                                 "same_response": gate["same_response_invariant"],
                                 "overall": gate["overall"], "bootstrap": gate["bootstrap_delta"]}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", required=True, choices=LANES)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--registry", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.lane, args.receipt, args.registry)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
        print(f"Receipt audit failed: {e}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
