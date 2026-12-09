#!/usr/bin/env python3
"""Check public submission index, pinned artifacts and offline receipt replay.

Only reviewer-approved public records belong here. Receipt consistency is
not proof of model identity, adapter semantics or independent reproduction.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path, PurePosixPath
from validate_submission import load_json, validate, HEX64, nonempty
from audit_v1_receipt import audit as audit_workflow, LANES, require, sha256_file, equal
from audit_public_hard import audit as audit_hard
from jevbench_public_http import TASKS_SHA256, TASK_COUNT

ROOT=Path(__file__).resolve().parents[1]
INDEX="submissions/v1/index.json"
SCHEMA="reflexbench.public-submissions/v1"
ALLOWED={k:(v[1],v[2]) for k,v in LANES.items()}
ALLOWED["public-hard"]=(TASK_COUNT,TASKS_SHA256)


def fields(value,expected,label):
    require(isinstance(value,dict) and set(value)==set(expected),f"{label}: unexpected/missing fields")


def artifact(root,ref):
    fields(ref,{"path","sha256"},"artifact")
    path,sha=ref["path"],ref["sha256"]
    require(isinstance(path,str) and isinstance(sha,str) and HEX64.fullmatch(sha),
            "artifact: path/digest invalid")
    posix=PurePosixPath(path)
    require(not posix.is_absolute() and path==posix.as_posix()
            and ".." not in posix.parts and len(posix.parts)>2 and posix.parts[:2]==("submissions","v1"),
            "artifact must be a normalized relative submissions/v1 path")
    p=root/posix
    for parent in [p,*p.parents]:
        if parent==root:
            break
        require(not parent.is_symlink(),"symlink artifact path forbidden")
    require(p.is_file() and p.suffix==".json" and p.stat().st_size<=8*1024*1024,
            "artifact missing, too large, or not JSON")
    require(sha256_file(p)==sha,"artifact hash mismatch")
    return p


def basic_index(d):
    fields(d,{"schema","benchmark_version","records"},"index")
    require(d["schema"]==SCHEMA and d["benchmark_version"]=="1.0.0","index version mismatch")
    require(isinstance(d["records"],list),"records must be an array")
    ids=set()
    for r in d["records"]:
        fields(r,{"id","envelope","receipt","review"},"record")
        require(isinstance(r["id"],str) and HEX64.fullmatch(r["id"]) and r["id"] not in ids,
                "invalid or duplicate receipt ID")
        ids.add(r["id"])
    return {r["id"]:r for r in d["records"]}


def check_index(root,index,registry=None,tasks=None,previous=None):
    root=root.resolve()
    records=basic_index(index)
    if previous is not None:
        for ident,old in basic_index(previous).items():
            require(records.get(ident)==old,"published record removed or modified")
    for ident,r in records.items():
        env=load_json(artifact(root,r["envelope"]))
        errors=validate(env)
        require(not errors,"invalid envelope: "+"; ".join(errors))
        rp=artifact(root,r["receipt"])
        require(ident==r["receipt"]["sha256"],"record ID must equal receipt SHA-256")
        require(env["evidence"]["receipt_paths"]==[r["receipt"]["path"]],
                "envelope must reference exactly the indexed receipt")
        lane=env["lane"]
        require(lane in ALLOWED,"unsupported lane for catalog review")
        require((env["corpus"]["rows"],env["corpus"]["sha256"])==ALLOWED[lane],
                "envelope corpus hash/count mismatch")
        ev=env["evidence"]
        require(not ev["benchmark_used_for_development"] or nonempty(ev.get("development_note")),
                "development use requires explanation")
        review=r["review"]
        fields(review,{"publication_authorized","receipt_consistent","identity","adapter",
                       "protocol","formal_gate_pass","inference_reproduction","note"},"review")
        require(review["publication_authorized"] is True and review["receipt_consistent"] is True,
                "public index requires authorized publication and receipt consistency")
        require(review["identity"] in ("declared","verified") and review["adapter"] in ("pending","reviewed")
                and review["protocol"] in ("pending","conformant","deviation")
                and review["inference_reproduction"]=="not_attested" and nonempty(review["note"]),
                "unsupported review state or absent note")
        if review["protocol"]=="conformant":
            require(review["adapter"]=="reviewed","protocol review requires adapter review")
        if review["identity"]=="verified":
            rev=env["engine"]["revision"].strip().lower()
            require(rev not in ("local","main","master","latest","unknown") and not rev.startswith("not-exposed"),
                    "ambiguous revision cannot be identity verified")
        if lane=="public-hard":
            require(tasks is not None,"public-hard task file required for replay")
            report=audit_hard(rp,tasks)
            raw=report["metrics"]["accuracy"]
            operational=None
            formal=None
        else:
            require(registry is not None,"frozen recipe registry required for replay")
            report=audit_workflow(lane,rp,registry)
            raw=report["summary"]["semantic_accuracy"]
            operational=report["summary"]["operational_accuracy"]
            formal=report.get("formal_gate",{}).get("pass")
        require(equal(review["formal_gate_pass"],formal),"formal gate status mismatch")
        if formal is False and review["protocol"]=="conformant":
            # Formal quality failure alone is not a protocol deviation.
            require(report["formal_gate"]["same_response"]["holds"],
                    "formal protocol invariant does not hold")
        engine=report["declared_engine"]
        require(engine["revision"]==env["engine"]["revision"],"receipt/model revision mismatch")
        require(engine["model"] in (env["engine"]["name"],env["engine"]["owner"]+"/"+env["engine"]["name"]),
                "receipt/model name mismatch")
        require(raw is not None and equal(env["metrics"]["semantic_accuracy"],raw)
                and equal(env["metrics"]["completion_rate"],report["completion"]["rate"]),
                "envelope accuracy/completion mismatch")
        if "operational_accuracy" in env["metrics"]:
            require(operational is not None and equal(env["metrics"]["operational_accuracy"],operational),
                    "envelope operational accuracy mismatch")
        # Optional extra metrics cannot assert a value this replay does not calculate.
        metrics=env["metrics"]
        require(set(metrics)<={"completion_rate","semantic_accuracy","operational_accuracy","ece","p50_latency_ms"},
                "catalog v1 only certifies declared supported metrics; additional metrics remain in the receipt")
        for key,expected in (("ece",report.get("metrics",{}).get("ece")),
                             ("p50_latency_ms",report.get("summary",{}).get("latency_ms",{}).get("p50")
                              if lane!="public-hard" else report["latency_ms"]["p50"])):
            if metrics.get(key) is not None:
                require(expected is not None and equal(metrics[key],expected),f"envelope {key} mismatch")
    return len(records)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--registry",type=Path)
    p.add_argument("--public-hard-tasks",type=Path)
    p.add_argument("--previous-index",type=Path)
    a=p.parse_args()
    try:
        previous=load_json(a.previous_index) if a.previous_index else None
        n=check_index(a.root,load_json(a.root/INDEX),a.registry,a.public_hard_tasks,previous)
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as exc:
        print(f"Submission index FAIL: {exc}",file=sys.stderr)
        return 1
    print(f"Submission index PASS: {n} public records; no automatic leaderboard admission")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
