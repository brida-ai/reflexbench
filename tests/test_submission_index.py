import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import check_submission_index as index
import audit_public_hard as hard
from jevbench_public_http import evaluate, TASKS_SHA256
from types import SimpleNamespace


class PublicHardReplayTests(unittest.TestCase):
    def setUp(self):
        self.tasks=[{"id":str(i),"family":"synthetic","question":{"type":"choice"},
                    "state":str(i),"labels":["a","b"],"expected":"b"} for i in range(111)]
        class Client:
            def request(s,state,questions,model=None):
                if state=="5":
                    raise RuntimeError("test failure")
                return SimpleNamespace(payload={"answers":{"decision":{"probabilities":{"a":.1,"b":.9}}}},latency_ms=1.)
        self.receipt=json.loads(json.dumps(evaluate(self.tasks,Client())))

    def test_replay_and_failures(self):
        self.assertEqual(hard.replay(self.receipt,self.tasks)["completion"]["completed"],110)

    def test_tamper_rejected(self):
        for mutate in (
            lambda d:d["rows"][0].update(correct=False),
            lambda d:d["rows"][0].update(raw_probabilities=[.9,.1]),
            lambda d:d["rows"][0].update(id=d["rows"][1]["id"]),
            lambda d:d["failures"].clear(),
            lambda d:d["metrics"].update(ece=.5),
            lambda d:d["latency_ms"].update(p50=99),
            lambda d:d["ablation"].update(native_permutations=2),
        ):
            d=copy.deepcopy(self.receipt); mutate(d)
            with self.subTest(mutate=mutate),self.assertRaises((ValueError,KeyError)):
                hard.replay(d,self.tasks)


class SubmissionIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"submissions/v1").mkdir(parents=True)
        self.receipt={"engine":{"model":"example-system-one-model","revision":"abc123"}}
        self.rref=self.write("receipt.json",self.receipt)
        self.env=json.loads((ROOT/"templates/result-submission-v1.json").read_text())
        self.env["engine"]["revision"]="abc123"
        self.env["corpus"]["sha256"]=TASKS_SHA256
        self.env["metrics"]={"semantic_accuracy":.75,"completion_rate":1.}
        self.env["evidence"]["receipt_paths"]=[self.rref["path"]]
        self.eref=self.write("envelope.json",self.env)
        self.review={"publication_authorized":True,"receipt_consistent":True,"identity":"declared",
            "adapter":"pending","protocol":"pending","formal_gate_pass":None,
            "inference_reproduction":"not_attested","note":"synthetic test"}
        self.record={"id":self.rref["sha256"],"receipt":self.rref,"envelope":self.eref,"review":self.review}
        self.data={"schema":index.SCHEMA,"benchmark_version":"1.0.0","records":[self.record]}
        self.report={"declared_engine":self.receipt["engine"],"metrics":{"accuracy":.75,"ece":.1},
                     "completion":{"rate":1.},"latency_ms":{"p50":1.}}

    def write(self,name,value):
        p=self.root/"submissions/v1"/name
        p.write_text(json.dumps(value))
        return {"path":p.relative_to(self.root).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}

    def check(self,data=None,previous=None):
        with patch.object(index,"audit_hard",return_value=self.report):
            return index.check_index(self.root,self.data if data is None else data,
                                     tasks=Path("unused-test-task-file"),previous=previous)

    def test_empty_and_valid(self):
        self.assertEqual(self.check({**self.data,"records":[]}),0)
        self.assertEqual(self.check(),1)

    def test_review_boundaries(self):
        for k,v in (("publication_authorized",False),("receipt_consistent",False),
                    ("inference_reproduction","reproduced"),("formal_gate_pass",True),
                    ("protocol","conformant")):
            d=copy.deepcopy(self.data);d["records"][0]["review"][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                self.check(d)

    def test_content_integrity_and_paths(self):
        for ref in ({"path":"../secret.json","sha256":self.rref["sha256"]},
                    {**self.rref,"sha256":"f"*64}):
            d=copy.deepcopy(self.data);d["records"][0]["receipt"]=ref
            with self.assertRaises(ValueError):self.check(d)
        self.assertRaises(ValueError,self.check,{**self.data,"records":[self.record,self.record]})

    def test_metadata_mismatch(self):
        for change in (lambda e:e["metrics"].update(semantic_accuracy=.8),
                       lambda e:e["engine"].update(revision="different"),
                       lambda e:e["corpus"].update(rows=110),
                       lambda e:e["evidence"].update(benchmark_used_for_development=True)):
            e=copy.deepcopy(self.env);change(e)
            d=copy.deepcopy(self.data);d["records"][0]["envelope"]=self.write("envelope.json",e)
            with self.assertRaises(ValueError):self.check(d)

    def test_append_only(self):
        self.assertRaises(ValueError,self.check,{**self.data,"records":[]},self.data)
        d=copy.deepcopy(self.data);d["records"][0]["review"]["note"]="edited"
        self.assertRaises(ValueError,self.check,d,self.data)


class ReproductionListingTests(unittest.TestCase):
    """Self-reported vs maintainer-reproduced listing, events and the generated view."""

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/"submissions/v1").mkdir(parents=True)
        self.template=json.loads((ROOT/"templates/result-submission-v1.json").read_text())
        self.reports={}
        self.original=self.add("orig",[("0",True),("1",False),("2",True),("3",True)])
        self.repro=self.add("repro",[("0",True),("1",True),("2",True),("4",False)],reproduces=self.original["id"])
        self.data={"schema":index.SCHEMA,"benchmark_version":"1.0.0",
                   "records":[self.original,self.repro]}

    def write(self,name,value):
        p=self.root/"submissions/v1"/name
        p.write_text(json.dumps(value))
        return {"path":p.relative_to(self.root).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}

    def add(self,tag,rows,reproduces=None,name="example-system-one-model",revision="abc123",lane="public-hard"):
        receipt={"engine":{"model":name,"revision":revision},"tag":tag,
                 "rows":[{"id":i,"correct":c} for i,c in rows]}
        rref=self.write(f"{tag}-receipt.json",receipt)
        env=copy.deepcopy(self.template)
        env["lane"]=lane
        env["engine"].update(name=name,revision=revision)
        if lane=="public-hard":
            env["corpus"]["sha256"]=TASKS_SHA256
        else:
            env["corpus"].update(rows=index.ALLOWED[lane][0],sha256=index.ALLOWED[lane][1])
        env["metrics"]={"semantic_accuracy":.75,"completion_rate":1.}
        env["evidence"]["receipt_paths"]=[rref["path"]]
        eref=self.write(f"{tag}-envelope.json",env)
        self.reports[rref["path"].rsplit("/",1)[1]]={"declared_engine":receipt["engine"],"metrics":{"accuracy":.75},
                                                      "completion":{"rate":1.},"latency_ms":{"p50":1.}}
        record={"id":rref["sha256"],"receipt":rref,"envelope":eref,
                "review":{"publication_authorized":True,"receipt_consistent":True,"identity":"declared",
                          "adapter":"pending","protocol":"pending","formal_gate_pass":None,
                          "inference_reproduction":"maintainer_reproduced" if reproduces else "not_attested",
                          "note":"synthetic test"}}
        if reproduces:
            record["reproduces"]=reproduces
        return record

    def check(self,data=None,previous=None):
        with patch.object(index,"audit_hard",side_effect=lambda rp,tasks:self.reports[rp.name]):
            return index.check_index(self.root,self.data if data is None else data,
                                     tasks=Path("unused-test-task-file"),previous=previous)

    def event(self,record,status,replaced_by=None,note="synthetic event"):
        return {"record":record,"status":status,"replaced_by":replaced_by,"date":"2026-12-09","note":note}

    def listing(self,data=None):
        return {r["id"]:r for r in index.build_listing(self.root,self.data if data is None else data)["records"]}

    def test_valid_reproduction_pair_and_agreement_counts(self):
        self.assertEqual(self.check(),2)
        view=self.listing()
        orig,repro=view[self.original["id"]],view[self.repro["id"]]
        self.assertEqual((orig["listing"],repro["listing"]),("reproduced","reproduced"))
        self.assertEqual(orig["reproduced_by"],[self.repro["id"]])
        self.assertEqual(orig["shown_metrics_from"],self.repro["id"])
        self.assertEqual(repro["reproduces"],self.original["id"])
        self.assertEqual(repro["agreement"],{"rows_compared":3,"same_correctness":2,"only_in_one":2})
        self.assertIsNone(orig["agreement"])

    def test_self_reported_without_reproduction(self):
        data={**self.data,"records":[self.original]}
        self.assertEqual(self.check(data),1)
        self.assertEqual(self.listing(data)[self.original["id"]]["listing"],"self-reported")

    def test_workflow_agreement_matches_by_frozen_index(self):
        a={"rows":[{"index":0,"semantic_correct":True,"operational_correct":True},
                   {"index":1,"semantic_correct":False,"operational_correct":True}]}
        b={"rows":[{"index":0,"semantic_correct":True,"operational_correct":False},
                   {"index":1,"semantic_correct":False,"operational_correct":True},
                   {"index":2,"semantic_correct":True,"operational_correct":True}]}
        self.assertEqual(index.agreement("workflow-gate-v2",a,b),
                         {"rows_compared":2,"same_correctness":2,"only_in_one":1,"operational_same_correctness":1})

    def test_invalid_reproduction_references(self):
        cases={
            "missing":(lambda: {**self.repro,"reproduces":"f"*64},"earlier record"),
            "other lane":(lambda: self.add("lane",[("0",True)],reproduces=self.original["id"],lane="public110"),
                          "same lane"),
            "other engine":(lambda: self.add("engine",[("0",True)],reproduces=self.original["id"],name="other-model"),
                            "same engine"),
            "chained":(lambda: self.add("chain",[("0",True)],reproduces=self.repro["id"]),"original submission"),
        }
        for label,(make,message) in cases.items():
            records=[self.original,self.repro,make()] if label!="missing" else [self.original,make()]
            with self.subTest(label),self.assertRaisesRegex(ValueError,message):
                self.check({**self.data,"records":records})

    def test_reproduction_requires_pinned_revision(self):
        original=self.add("o-local",[("0",True)],revision="local")
        repro=self.add("r-local",[("0",True)],reproduces=original["id"],revision="local")
        with self.assertRaisesRegex(ValueError,"pinned"):
            self.check({**self.data,"records":[original,repro]})

    def test_reproduction_state_requires_reproduces_field(self):
        d=copy.deepcopy(self.data)
        d["records"][0]["review"]["inference_reproduction"]="maintainer_reproduced"
        with self.assertRaisesRegex(ValueError,"unsupported review state"):
            self.check(d)
        d=copy.deepcopy(self.data)
        d["records"][1]["review"]["inference_reproduction"]="not_attested"
        with self.assertRaisesRegex(ValueError,"unsupported review state"):
            self.check(d)

    def test_events_are_append_only(self):
        first={**self.data,"events":[self.event(self.original["id"],"withdrawn")]}
        self.assertEqual(self.check(first),2)
        rewritten={**self.data,"events":[self.event(self.original["id"],"withdrawn",note="edited")]}
        with self.assertRaisesRegex(ValueError,"events removed or modified"):
            self.check(rewritten,previous=first)
        with self.assertRaisesRegex(ValueError,"events removed or modified"):
            self.check({**self.data,"events":[]},previous=first)

    def test_invalid_events(self):
        other=self.add("other",[("0",True)],name="other-model")
        records=[self.original,self.repro,other]
        bad={
            "superseded without replacement":(self.event(self.original["id"],"superseded"),"existing replacement"),
            "superseded by other engine":(self.event(self.original["id"],"superseded",other["id"]),"same lane and engine"),
            "withdrawn with replacement":(self.event(self.original["id"],"withdrawn",self.repro["id"]),"cannot name"),
            "unknown record":(self.event("f"*64,"withdrawn"),"unknown record"),
            "unknown status":(self.event(self.original["id"],"retracted"),"superseded or withdrawn"),
        }
        for label,(event,message) in bad.items():
            with self.subTest(label),self.assertRaisesRegex(ValueError,message):
                self.check({**self.data,"records":records,"events":[event]})
        twice=[self.event(self.original["id"],"withdrawn"),self.event(self.original["id"],"withdrawn")]
        with self.assertRaisesRegex(ValueError,"already has a terminal event"):
            self.check({**self.data,"events":twice})
        bad_date=self.event(self.original["id"],"withdrawn"); bad_date["date"]="2026-02-30"
        with self.assertRaisesRegex(ValueError,"calendar date"):
            self.check({**self.data,"events":[bad_date]})

    def test_withdrawn_takes_precedence_and_drops_reproduction_credit(self):
        d={**self.data,"events":[self.event(self.original["id"],"withdrawn")]}
        self.check(d)
        view=self.listing(d)
        self.assertEqual(view[self.original["id"]]["listing"],"withdrawn")
        self.assertEqual(view[self.repro["id"]]["listing"],"reproduced")
        d={**self.data,"events":[self.event(self.repro["id"],"withdrawn")]}
        self.check(d)
        view=self.listing(d)
        self.assertEqual(view[self.original["id"]]["listing"],"self-reported")
        self.assertEqual(view[self.original["id"]]["shown_metrics_from"],self.original["id"])

    def test_superseded_by_same_engine_rerun(self):
        rerun=self.add("rerun",[("0",True)])
        d={**self.data,"records":[self.original,self.repro,rerun],
           "events":[self.event(self.original["id"],"superseded",rerun["id"])]}
        self.assertEqual(self.check(d),3)
        view=self.listing(d)
        self.assertEqual(view[self.original["id"]]["listing"],"superseded")
        self.assertEqual(view[self.original["id"]]["event"]["replaced_by"],rerun["id"])
        self.assertEqual(view[rerun["id"]]["listing"],"self-reported")

    def test_generated_listing_must_be_current(self):
        with self.assertRaisesRegex(ValueError,"missing"):
            index.check_listing(self.root,self.data)
        (self.root/index.LISTING).write_text(index.render_listing(index.build_listing(self.root,self.data)))
        index.check_listing(self.root,self.data)
        stale={**self.data,"events":[self.event(self.original["id"],"withdrawn")]}
        with self.assertRaisesRegex(ValueError,"stale"):
            index.check_listing(self.root,stale)

    def test_index_and_listing_cannot_be_artifacts(self):
        for path in (index.INDEX,index.LISTING):
            p=self.root/path
            p.write_text("{}")
            with self.subTest(path),self.assertRaisesRegex(ValueError,"cannot be artifacts"):
                index.artifact(self.root,{"path":path,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
