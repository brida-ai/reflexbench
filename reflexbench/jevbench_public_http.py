#!/usr/bin/env python3
"""Run the frozen v1 public-hard cohort against a System One HTTP endpoint.

The scoring and request shape are the historical v1 protocol. This runner
does not fetch tasks, load model code, or retry measured requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import time
from pathlib import Path
from typing import Mapping

from metrics import decision_record, summarize
from systemone_http import SystemOneHttpClient, SystemOneHttpError
from systemone_reflex_runner import percentile

TASKS_SHA256 = "89e9e6becb33ed88c1de7d42dcc87531b2fb64cfaef4e1986faf7c37b3f80ebb"
TASK_COUNT = 111
UPSTREAM_REVISION = "609a664e81f46e03731600bd7bd9f1b7a61257c5"


def load_tasks(path):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != TASKS_SHA256:
        raise ValueError("public-hard frozen task hash mismatch")
    tasks = [json.loads(line) for line in data.splitlines() if line.strip()]
    if len(tasks) != TASK_COUNT or len({t["id"] for t in tasks}) != TASK_COUNT:
        raise ValueError("public-hard task count or identity mismatch")
    return tasks


def _probability(v):
    if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1:
        raise ValueError("invalid probability")
    return float(v)


def _parse_probs(question, answer, labels):
    if question["type"] == "noul":
        raw = answer.get("noul", answer.get("probability", answer.get("probabilityTrue")))
        if raw is None and isinstance(answer.get("probabilities"), Mapping):
            raw = answer["probabilities"].get("yes", answer["probabilities"].get("true"))
        p = _probability(raw)
        aliases = {"no": 1-p, "false": 1-p, "yes": p, "true": p}
        return [aliases[label.lower()] for label in labels]
    probs = answer.get("probabilities")
    if not isinstance(probs, Mapping) or set(probs) != set(labels):
        raise ValueError("missing or unexpected probability labels")
    values = [_probability(probs[label]) for label in labels]
    if sum(values) <= 0:
        raise ValueError("non-positive probability mass")
    return values


def score_task(task, probs, latency_ms):
    labels = [str(x) for x in task["labels"]]
    gold = labels.index(str(task["expected"]))
    if len(probs) != len(labels) or not math.isfinite(latency_ms) or latency_ms < 0:
        raise ValueError("invalid row shape or latency")
    raw = [_probability(p) for p in probs]
    if sum(raw) <= 0:
        raise ValueError("non-positive probability mass")
    # The v1 scorer normalizes the vector in frozen label order; preserve raw
    # values so rounding/normalization remain visible for new runs.
    record = decision_record(raw, gold, id=str(task["id"]), family=str(task["family"]),
                             question_type=str(task["question"]["type"]), labels=labels,
                             latency_ms=latency_ms)
    if task["question"]["type"] == "score":
        record["score_error"] = abs(sum(i*p for i,p in enumerate(record["probabilities"]))-gold)
    return record


def evaluate(tasks, client, model=None, delay_ms=0):
    rows, failures = [], []

    def request(task):
        try:
            return client.request(task["state"], {"decision":task["question"]}, model=model)
        finally:
            if delay_ms:
                time.sleep(delay_ms/1000)

    def failure(exc):
        # Do not publish provider error bodies or credentials.
        out = {"error_type":type(exc).__name__}
        if isinstance(exc, SystemOneHttpError):
            out["http_status"] = exc.status
        return out

    warmup = {"attempted":True,"ok":False}
    try:
        warmup.update(ok=True, latency_ms=request(tasks[0]).latency_ms)
    except Exception as exc:
        warmup.update(failure(exc))

    for i, task in enumerate(tasks):
        try:
            response = request(task)
            answer = response.payload["answers"]["decision"]
            probs = _parse_probs(task["question"], answer, task["labels"])
            row = score_task(task, probs, response.latency_ms)
            row["raw_probabilities"] = probs
            rows.append(row)
        except Exception as exc:
            failures.append({"index":i,"id":task["id"],**failure(exc)})

    lat = [r["latency_ms"] for r in rows]
    return {
        "schema":"brida.reflexbench.external-http-result/v1alpha1",
        "benchmark":"JevBench public cohort",
        "tasks_sha256":TASKS_SHA256,"tasks":len(tasks),
        "ablation":{"native_permutations":None,"inter_request_delay_ms":delay_ms},
        "warmup":warmup,
        "completion":{"completed":len(rows),"failed":len(failures),"rate":len(rows)/len(tasks)},
        "metrics":summarize(rows),
        "latency_ms":{"mean":statistics.fmean(lat) if lat else None,
                      "p50":percentile(lat,.50),"p95":percentile(lat,.95),"p99":percentile(lat,.99)},
        "rows":rows,"failures":failures,
    }


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tasks",required=True,type=Path)
    ap.add_argument("--base-url",required=True)
    ap.add_argument("--endpoint",default="/v1/systemone")
    ap.add_argument("--auth-mode",choices=("none","bearer","x-api-key"),default="none")
    ap.add_argument("--api-key-env",default="REFLEXBENCH_API_KEY")
    ap.add_argument("--model",required=True)
    ap.add_argument("--engine",required=True)
    ap.add_argument("--engine-revision",required=True)
    ap.add_argument("--inter-request-delay-ms",type=float,default=0)
    ap.add_argument("--output",required=True,type=Path)
    args=ap.parse_args()
    if not math.isfinite(args.inter_request_delay_ms) or args.inter_request_delay_ms<0:
        ap.error("delay must be finite and non-negative")
    if args.output.exists():
        ap.error("output exists; preserve the original receipt and choose another path")
    if not all(x.strip() for x in (args.engine,args.model,args.engine_revision)):
        ap.error("engine, model and revision must be non-empty")
    key=os.environ.get(args.api_key_env) if args.auth_mode!="none" else None
    if args.auth_mode!="none" and not key:
        ap.error("required API key environment variable is missing")
    try:
        tasks=load_tasks(args.tasks)
    except (ValueError,OSError) as exc:
        ap.error(str(exc))
    with SystemOneHttpClient(args.base_url,endpoint=args.endpoint,auth_mode=args.auth_mode,api_key=key) as client:
        payload=evaluate(tasks,client,args.model,args.inter_request_delay_ms)
    payload["engine"]={"id":args.engine,"revision":args.engine_revision,"model":args.model}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x") as f:
        json.dump(payload,f,indent=2,sort_keys=True,allow_nan=False)
        f.write("\n")
    print(json.dumps({k:payload[k] for k in ("engine","completion","metrics","latency_ms")},indent=2))
    return 0 if payload["completion"]["failed"]==0 else 1


if __name__=="__main__":
    raise SystemExit(main())
