#!/usr/bin/env python3
"""Check public submission index, pinned artifacts and offline receipt replay.

Only reviewer-approved public records belong here. Receipt consistency is
not proof of model identity, adapter semantics or independent reproduction.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path, PurePosixPath
from validate_submission import load_json, validate, HEX64, nonempty
from audit_v1_receipt import audit as audit_workflow, LANES, require, sha256_file, equal
from audit_public_hard import audit as audit_hard
from jevbench_public_http import TASKS_SHA256, TASK_COUNT

ROOT=Path(__file__).resolve().parents[1]
INDEX="submissions/v1/index.json"
LISTING="submissions/v1/listing.json"
LISTING_SCHEMA="reflexbench.public-listing/v1"
AMBIGUOUS_REVISIONS=("local","main","master","latest","unknown")
DATE=re.compile(r"\d{4}-\d{2}-\d{2}")
SCHEMA="reflexbench.public-submissions/v1"
ALLOWED={k:(v[1],v[2]) for k,v in LANES.items()}
ALLOWED["public-hard"]=(TASK_COUNT,TASKS_SHA256)


def fields(value,expected,label,optional=()):
    require(isinstance(value,dict) and set(expected)<=set(value)<=set(expected)|set(optional),
            f"{label}: unexpected/missing fields")


def pinned(revision):
    rev=revision.strip().lower()
    return rev not in AMBIGUOUS_REVISIONS and not rev.startswith("not-exposed")


def artifact(root,ref):
    fields(ref,{"path","sha256"},"artifact")
    path,sha=ref["path"],ref["sha256"]
    require(isinstance(path,str) and isinstance(sha,str) and HEX64.fullmatch(sha),
            "artifact: path/digest invalid")
    posix=PurePosixPath(path)
    require(not posix.is_absolute() and path==posix.as_posix()
            and ".." not in posix.parts and len(posix.parts)>2 and posix.parts[:2]==("submissions","v1"),
            "artifact must be a normalized relative submissions/v1 path")
    require(path not in (INDEX,LISTING),"the index and the generated listing cannot be artifacts")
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
    fields(d,{"schema","benchmark_version","records"},"index",optional={"events"})
    require(d["schema"]==SCHEMA and d["benchmark_version"]=="1.0.0","index version mismatch")
    require(isinstance(d["records"],list),"records must be an array")
    require(isinstance(d.get("events",[]),list),"events must be an array")
    ids=set()
    for r in d["records"]:
        fields(r,{"id","envelope","receipt","review"},"record",optional={"reproduces"})
        require(isinstance(r["id"],str) and HEX64.fullmatch(r["id"]) and r["id"] not in ids,
                "invalid or duplicate receipt ID")
        ids.add(r["id"])
    return {r["id"]:r for r in d["records"]}


def check_events(events,records,envelopes):
    """Superseded/withdrawn statuses are append-only events; records never change."""
    terminal=set()
    for e in events:
        fields(e,{"record","status","replaced_by","date","note"},"event")
        ident,status,new=e["record"],e["status"],e["replaced_by"]
        require(ident in records,"event refers to an unknown record")
        require(ident not in terminal,"record already has a terminal event")
        terminal.add(ident)
        require(isinstance(e["date"],str) and DATE.fullmatch(e["date"]),"event date must be YYYY-MM-DD")
        try:
            date.fromisoformat(e["date"])
        except ValueError:
            raise ValueError("event date must be a real calendar date") from None
        require(nonempty(e["note"]),"event note required")
        if status=="withdrawn":
            require(new is None,"withdrawn event cannot name a replacement")
        else:
            require(status=="superseded","event status must be superseded or withdrawn")
            require(new in records and new!=ident,"superseded event requires an existing replacement record")
            old_env,new_env=envelopes[ident],envelopes[new]
            require(old_env["lane"]==new_env["lane"] and old_env["engine"]["name"]==new_env["engine"]["name"],
                    "replacement must be the same lane and engine")


def check_index(root,index,registry=None,tasks=None,previous=None):
    root=root.resolve()
    records=basic_index(index)
    events=index.get("events",[])
    if previous is not None:
        for ident,old in basic_index(previous).items():
            require(records.get(ident)==old,"published record removed or modified")
        old_events=previous.get("events",[])
        require(events[:len(old_events)]==old_events,"published events removed or modified")
    order=list(records)
    envelopes={}
    for ident,r in records.items():
        env=load_json(artifact(root,r["envelope"]))
        envelopes[ident]=env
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
                and review["inference_reproduction"]==("maintainer_reproduced" if "reproduces" in r else "not_attested")
                and nonempty(review["note"]),
                "unsupported review state or absent note")
        if "reproduces" in r:
            target=r["reproduces"]
            require(target in records and order.index(target)<order.index(ident),
                    "reproduction must reference an earlier record in this index")
            original=records[target]
            require("reproduces" not in original,"a reproduction must reference an original submission")
            old_env=envelopes[target]
            require(old_env["lane"]==env["lane"] and old_env["corpus"]["sha256"]==env["corpus"]["sha256"],
                    "reproduction must use the same lane and corpus")
            require(old_env["engine"]["name"]==env["engine"]["name"]
                    and old_env["engine"]["revision"]==env["engine"]["revision"],
                    "reproduction must name the same engine and revision")
            require(pinned(env["engine"]["revision"]),"reproduction requires a pinned engine revision")
        if review["protocol"]=="conformant":
            require(review["adapter"]=="reviewed","protocol review requires adapter review")
        if review["identity"]=="verified":
            require(pinned(env["engine"]["revision"]),"ambiguous revision cannot be identity verified")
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
    check_events(events,records,envelopes)
    return len(records)


def agreement(lane,original,reproduction):
    """Row-level agreement between two receipts. Published as measured; no tolerance is applied."""
    key,flags=(("id",("correct",)) if lane=="public-hard"
               else ("index",("semantic_correct","operational_correct")))
    a={row[key]:row for row in original["rows"]}
    b={row[key]:row for row in reproduction["rows"]}
    shared=[k for k in a if k in b]
    out={"rows_compared":len(shared),
         "same_correctness":sum(bool(a[k][flags[0]])==bool(b[k][flags[0]]) for k in shared),
         "only_in_one":len(set(a)^set(b))}
    if len(flags)>1 and all(flags[1] in a[k] and flags[1] in b[k] for k in shared):
        out["operational_same_correctness"]=sum(bool(a[k][flags[1]])==bool(b[k][flags[1]]) for k in shared)
    return out


def build_listing(root,index):
    """Derive the public listing from an index that check_index has accepted."""
    root=root.resolve()
    records=basic_index(index)
    status={e["record"]:e for e in index.get("events",[])}
    load=lambda ref:load_json(root/PurePosixPath(ref["path"]))
    envelopes={ident:load(r["envelope"]) for ident,r in records.items()}
    reproduced_by={ident:[] for ident in records}
    for ident,r in records.items():
        if "reproduces" in r and status.get(ident,{}).get("status")!="withdrawn":
            reproduced_by[r["reproduces"]].append(ident)
    out=[]
    for ident,r in records.items():
        env=envelopes[ident]
        if ident in status:
            listing=status[ident]["status"]
        elif "reproduces" in r or reproduced_by[ident]:
            listing="reproduced"
        else:
            listing="self-reported"
        metrics={k:env["metrics"][k] for k in ("semantic_accuracy","operational_accuracy") if k in env["metrics"]}
        entry={"id":ident,"lane":env["lane"],
               "engine":{"owner":env["engine"]["owner"],"name":env["engine"]["name"],
                         "revision":env["engine"]["revision"]},
               "listing":listing,"metrics":metrics,
               "reproduces":r.get("reproduces"),"reproduced_by":reproduced_by[ident],
               "shown_metrics_from":reproduced_by[ident][-1] if reproduced_by[ident] else ident,
               "agreement":None}
        if "reproduces" in r:
            original=records[r["reproduces"]]
            entry["agreement"]=agreement(env["lane"],load(original["receipt"]),load(r["receipt"]))
        if ident in status:
            entry["event"]={k:status[ident][k] for k in ("replaced_by","date","note")}
        out.append(entry)
    return {"schema":LISTING_SCHEMA,"benchmark_version":"1.0.0",
            "generated_from":INDEX,"records":out}


def render_listing(listing):
    return json.dumps(listing,indent=2,sort_keys=True,ensure_ascii=False)+"\n"


def check_listing(root,index):
    path=root/LISTING
    require(path.is_file() and not path.is_symlink(),
            f"{LISTING} missing; run tools/check_submission_index.py --write-listing")
    require(path.read_text()==render_listing(build_listing(root,index)),
            f"{LISTING} is stale; run tools/check_submission_index.py --write-listing")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--registry",type=Path)
    p.add_argument("--public-hard-tasks",type=Path)
    p.add_argument("--previous-index",type=Path)
    p.add_argument("--write-listing",action="store_true",
                   help=f"regenerate {LISTING} after the index passes")
    a=p.parse_args()
    try:
        previous=load_json(a.previous_index) if a.previous_index else None
        index=load_json(a.root/INDEX)
        n=check_index(a.root,index,a.registry,a.public_hard_tasks,previous)
        if a.write_listing:
            (a.root/LISTING).write_text(render_listing(build_listing(a.root,index)))
        check_listing(a.root,index)
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as exc:
        print(f"Submission index FAIL: {exc}",file=sys.stderr)
        return 1
    print(f"Submission index PASS: {n} public records; listing current; no automatic leaderboard admission")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
