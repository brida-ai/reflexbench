#!/usr/bin/env python3
"""Validate the stable v1 envelope (structure, not provenance or receipt truth)."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

SCHEMA = "reflexbench.result-submission/v1"
REQUIRED_TOP = {"schema", "benchmark_version", "lane", "engine", "adapter", "corpus",
                "deployment", "run", "metrics", "evidence"}
HEX64 = re.compile(r"[0-9a-f]{64}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SECTIONS = {
    "engine": ({"owner", "name", "revision"}, {"url"}),
    "adapter": ({"revision"}, {"repository"}),
    "corpus": ({"name", "sha256", "rows"}, set()),
    "deployment": ({"kind"}, {"hardware", "provider", "region"}),
    "run": ({"date", "command", "retry_policy"}, set()),
    "evidence": ({"receipt_paths", "benchmark_used_for_development"}, {"development_note"}),
}


def nonempty(v):
    return isinstance(v, str) and bool(v.strip())


def finite(v):
    if type(v) is int:
        return True
    return type(v) is float and math.isfinite(v)


def _object(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k}")
        out[k] = v
    return out


def _constant(s):
    raise ValueError(f"non-finite JSON number: {s}")


def load_json(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=_object, parse_constant=_constant)


def _check_finite(v, path, errors):
    if type(v) is float and not math.isfinite(v):
        errors.append(f"{path}: non-finite number")
    elif isinstance(v, dict):
        for k, x in v.items():
            _check_finite(x, f"{path}.{k}", errors)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _check_finite(x, f"{path}[{i}]", errors)


def validate(d: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(d, dict):
        return ["submission must be a JSON object"]
    _check_finite(d, "submission", errors)
    for k in sorted(REQUIRED_TOP - d.keys()):
        errors.append(f"{k} is required")
    for k in sorted(d.keys() - REQUIRED_TOP):
        errors.append(f"unknown top-level key: {k}")
    if d.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA}")
    if d.get("benchmark_version") != "1.0.0":
        errors.append("benchmark_version must be 1.0.0")
    if not nonempty(d.get("lane")):
        errors.append("lane must be a non-empty string")

    for section, (required, optional) in SECTIONS.items():
        obj = d.get(section)
        if not isinstance(obj, dict):
            errors.append(f"{section} must be an object")
            continue
        for k in sorted(required - obj.keys()):
            errors.append(f"{section}.{k} is required")
        for k in sorted(obj.keys() - required - optional):
            errors.append(f"unknown field: {section}.{k}")
        for k in sorted((required - {"rows", "receipt_paths", "benchmark_used_for_development"}) & obj.keys()):
            if not nonempty(obj[k]):
                errors.append(f"{section}.{k} must be a non-empty string")
        for k in sorted(optional & obj.keys()):
            if not isinstance(obj[k], str):
                errors.append(f"{section}.{k} must be a string")
        if section == "corpus":
            h, n = obj.get("sha256"), obj.get("rows")
            if not isinstance(h, str) or not HEX64.fullmatch(h):
                errors.append("corpus.sha256 must be 64 lowercase hex chars")
            if type(n) is not int or n < 1:
                errors.append("corpus.rows must be a positive integer")
        elif section == "deployment":
            if obj.get("kind") not in ("hosted-api", "local-cpu", "local-gpu", "other"):
                errors.append("deployment.kind is invalid")
        elif section == "run":
            date = obj.get("date")
            try:
                if not isinstance(date, str) or not DATE.fullmatch(date):
                    raise ValueError
                dt.date.fromisoformat(date)
            except ValueError:
                errors.append("run.date must be a valid YYYY-MM-DD")
        elif section == "evidence":
            paths = obj.get("receipt_paths")
            if not isinstance(paths, list) or not paths or not all(nonempty(x) for x in paths):
                errors.append("evidence.receipt_paths must be a non-empty list of paths")
            elif len(paths) != len(set(paths)):
                errors.append("evidence.receipt_paths contains duplicates")
            if type(obj.get("benchmark_used_for_development")) is not bool:
                errors.append("evidence.benchmark_used_for_development must be boolean")

    metrics = d.get("metrics")
    if not isinstance(metrics, dict):
        errors.append("metrics must be an object")
    else:
        for k in ("completion_rate", "semantic_accuracy", "operational_accuracy"):
            if k not in metrics:
                if k != "operational_accuracy":
                    errors.append(f"metrics.{k} is required")
                continue
            v = metrics[k]
            if not finite(v) or not 0 <= v <= 1:
                errors.append(f"metrics.{k} must be a number in [0,1]")
        for k in ("ece", "p50_latency_ms"):
            if k in metrics and metrics[k] is not None:
                v = metrics[k]
                if not finite(v) or v < 0:
                    errors.append(f"metrics.{k} must be null or non-negative")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", type=Path)
    args = parser.parse_args()
    try:
        data = load_json(args.submission)
    except (ValueError, OSError) as exc:
        print(f"invalid JSON: {exc}", file=sys.stderr)
        return 2
    errors = validate(data)
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"ReflexBench submission envelope: PASS ({args.submission}); structure only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
