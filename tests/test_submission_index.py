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
