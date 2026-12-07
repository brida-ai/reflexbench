import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from jevbench_public_http import _parse_probs, evaluate, load_tasks, score_task

class PublicHardTests(unittest.TestCase):
    def setUp(self):
        self.task={"id":"a","family":"synthetic","question":{"type":"choice","criteria":{"a":"A","b":"B"}},
                   "state":"example","labels":["a","b"],"expected":"b"}

    def test_frozen_hash_before_inference(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"tasks.jsonl";p.write_text("{}\n")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                load_tasks(p)

    def test_parse_order_and_binary(self):
        self.assertEqual(_parse_probs({"type":"choice"},{"probabilities":{"b":.7,"a":.3}},["a","b"]),[.3,.7])
        self.assertAlmostEqual(_parse_probs({"type":"noul"},{"noul":.8},["no","yes"])[0],.2)

    def test_reject_invalid_probabilities(self):
        for p in ({"a":0,"b":0},{"a":-.1,"b":1},{"a":True,"b":0},{"a":float("nan"),"b":1},
                  {"a":.2,"b":.8,"c":0},{"a":.2}):
            with self.subTest(p=p),self.assertRaises(ValueError):
                _parse_probs({"type":"choice"},{"probabilities":p},["a","b"])

    def test_score_normalization_and_tie(self):
        score={**self.task,"question":{"type":"score"},"labels":["0","1"],"expected":"1"}
        r=score_task(score,[.49,.49],2.)
        self.assertEqual(r["predicted_index"],0)
        self.assertEqual(r["score_error"],.5)

    def test_request_keeps_original_state_and_question_and_failure(self):
        task2={**self.task,"id":"b","state":"another"}
        calls=[]
        class Client:
            def request(s,state,questions,model=None):
                calls.append((state,questions,model))
                if state=="another":
                    raise RuntimeError("sensitive provider response")
                return SimpleNamespace(payload={"answers":{"decision":{"probabilities":{"a":.1,"b":.9}}}},latency_ms=1.)
        r=evaluate([self.task,task2],Client(),"model")
        self.assertEqual(calls,[("example",{"decision":self.task["question"]},"model")]*2+
                              [("another",{"decision":self.task["question"]},"model")])
        self.assertEqual(r["completion"],{"completed":1,"failed":1,"rate":.5})
        self.assertEqual(r["metrics"]["accuracy"],1.)
        self.assertNotIn("sensitive",str(r))
