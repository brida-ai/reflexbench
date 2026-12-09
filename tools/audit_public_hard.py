#!/usr/bin/env python3
"""Replay current public-hard raw receipts without inference; never attest model identity."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from audit_v1_receipt import equal, require, number, count, sha256_file
from validate_submission import load_json
from jevbench_public_http import load_tasks, score_task, TASK_COUNT, TASKS_SHA256
from systemone_reflex_runner import percentile
from metrics import summarize


def replay(receipt, tasks):
    require(receipt.get("schema")=="brida.reflexbench.external-http-result/v1alpha1",
            "unsupported public-hard receipt schema (consolidated historical runs are separate)")
    require(receipt.get("tasks_sha256")==TASKS_SHA256 and receipt.get("tasks")==TASK_COUNT,
            "public-hard identity mismatch")
    ablation=receipt["ablation"]
    require("native_permutations" in ablation and ablation["native_permutations"] is None,
            "raw lane must not use native permutations")
    rows,failures=receipt["rows"],receipt["failures"]
    require(isinstance(rows,list) and isinstance(failures,list),"invalid rows/failures")
    by_id={t["id"]:(i,t) for i,t in enumerate(tasks)}
    seen=set()
    last=-1
    normalized=[]
    for row in rows:
        i,task=by_id[row["id"]]
        require(i>last and i not in seen,"duplicate or reordered completed row")
        last=i
        seen.add(i)
        raw=row.get("raw_probabilities")
        require(isinstance(raw,list),"current raw receipt must preserve input probability vector")
        require(number(row["latency_ms"]) and row["latency_ms"]>=0,"invalid latency")
        scored=score_task(task,raw,row["latency_ms"])
        for k,v in scored.items():
            if k=="probabilities":
                actual=row.get(k)
                require(isinstance(actual,list) and len(actual)==len(v)
                        and all(equal(a,b) for a,b in zip(actual,v)),f"{row['id']}: probability mismatch")
            else:
                require(k in row and equal(row[k],v),f"{row['id']}: {k} mismatch")
        normalized.append(scored)
    last=-1
    for f in failures:
        i,task=by_id[f["id"]]
        require(count(f["index"]) and i==f["index"] and i>last and i not in seen,
                "duplicate/reordered failure or case index drift")
        require(isinstance(f.get("error_type"),str) and bool(f["error_type"]),"missing failure type")
        last=i
        seen.add(i)
    require(seen==set(range(TASK_COUNT)),"incomplete case coverage")
    completion={"completed":len(rows),"failed":len(failures),"rate":len(rows)/TASK_COUNT}
    require(equal(receipt["completion"],completion),"completion mismatch")
    # JSON converts numeric class-index dictionary keys into strings.
    metrics=json.loads(json.dumps(summarize(normalized),allow_nan=False))
    def compare(a,b):
        if isinstance(b,list):
            return isinstance(a,list) and len(a)==len(b) and all(compare(x,y) for x,y in zip(a,b))
        if isinstance(b,dict):
            return isinstance(a,dict) and a.keys()==b.keys() and all(compare(a[k],v) for k,v in b.items())
        return equal(a,b)
    require(compare(receipt["metrics"],metrics),"metric summary mismatch")
    lat=[r["latency_ms"] for r in normalized]
    latency={"mean":statistics.fmean(lat) if lat else None,"p50":percentile(lat,.50),
             "p95":percentile(lat,.95),"p99":percentile(lat,.99)}
    require(equal(receipt["latency_ms"],latency),"latency summary mismatch")
    return {"completion":completion,"metrics":metrics,"latency_ms":latency}


def audit(path,tasks_path):
    tasks=load_tasks(tasks_path)
    d=load_json(path)
    return {"lane":"public-hard","receipt_sha256":sha256_file(path),
            "receipt_consistent":True,"model_identity_verified":False,
            "inference_reproduced":False,"declared_engine":d["engine"],**replay(d,tasks)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--tasks",type=Path,required=True)
    a=p.parse_args()
    try:
        print(json.dumps(audit(a.receipt,a.tasks),indent=2,allow_nan=False))
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as exc:
        print(f"Public-hard audit failed: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
