import copy
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "audit_v1_receipt", Path(__file__).resolve().parents[1]/"tools"/"audit_v1_receipt.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class TestReceiptReplay(unittest.TestCase):
    def setUp(self):
        self.cases = [{"caseId": "same-label", "useCase": "example", "expectedBranch": "yes"},
                      {"caseId": "same-label", "useCase": "example", "expectedBranch": "review"}]
        self.recipes = {"example": {
            "questions": {"q": {"type": "binary", "criteria": {"true": "yes", "false": "no"}}},
            "declarative_policy": {"type": "binary", "questionId": "q", "trueBranch": "yes",
                "falseBranch": "no", "uncertainBranch": "review",
                "trueWhenProbabilityAtLeast": .8, "falseWhenProbabilityAtMost": .2}}}
        rows = []
        for i, (case, p) in enumerate(zip(self.cases, [.9,.6])):
            answer = {"type":"noul","noul":p}
            decision = audit.apply_declarative_policy(self.recipes["example"]["declarative_policy"], answer)
            rows.append({"index":i, **audit.source_row_metadata(case,i), "use_case":"example",
                "answer":answer, "policy_type":"binary", "expected_branch":case["expectedBranch"],
                "semantic_branch":decision.semantic_branch,"operational_branch":decision.operational_branch,
                "selected_probability":decision.selected_probability,
                "semantic_correct":decision.semantic_branch==case["expectedBranch"],
                "operational_correct":decision.operational_branch==case["expectedBranch"],
                "ensemble_used":False,"latency_ms":10.,
                "transport":{"primary":{"attempts":1,"retries_used":0,"retry_statuses":[]},"secondary":None}})
        self.receipt = {"schema":"brida.reflexbench.reflex-http-result/v1alpha1",
            "ablation":{"question_mode":"all","choice_ensemble":"none","native_permutations":None,
                        "transport_retries":0,"transport_retry_backoff_ms":0},
            "rows":rows,"failures":[],"completion":{"completed":2,"failed":0,"rate":1.},
            "run":{"successful_decisions":2,"http_requests":2,"transport_retry_requests":0},
            "summary":audit.summarize(rows)}
        for field,key in (("by_difficulty","difficulty"),("by_case_class","difficulty"),
                          ("by_language","language"),("by_evidence_class","evidence_class"),
                          ("by_policy_type","policy_type"),("by_use_case","use_case")):
            self.receipt[field]=audit.grouped(rows,key)

    def replay(self, receipt=None):
        return audit.replay(self.receipt if receipt is None else receipt,self.cases,self.recipes)

    def test_duplicate_source_labels_preserve_row_index(self):
        result=self.replay()
        self.assertEqual(result["duplicate_source_labels"],1)
        self.assertEqual(result["rescues"],1)
        self.assertEqual(result["summary"]["operational_correct"],2)
        self.assertEqual(set(result["probability_mass"]),{"rows_with_vector","max_abs_deviation"})

    def test_rows_must_follow_corpus_order(self):
        d=copy.deepcopy(self.receipt)
        d["rows"].reverse()
        with self.assertRaisesRegex(ValueError,"increasing case order"):
            self.replay(d)

    def test_accepts_answer_forms_the_frozen_policy_accepts(self):
        binary=self.recipes["example"]
        audit.validate_answer({"type":"noul","probabilities":{"true":.9,"false":.1}},binary,"binary")
        for key in ("noul","probability","probabilityTrue","probability_true"):
            audit.validate_answer({"type":"noul",key:.8},binary,key)
        # Stricter than the policy, which would clamp these: the audit rejects them.
        for bad in (1.5,-0.1,"0.8",None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit.validate_answer({"type":"noul","probabilityTrue":bad},binary,"binary")
        choice={"questions":{"q":{"type":"choice","criteria":{"a":"A","b":"B"}}},
                "declarative_policy":{"type":"choice","questionId":"q","branches":{"a":"x","b":"y"}}}
        audit.validate_answer({"type":"choice","probabilities":{"a":.3,"b":.7}},choice,"choice")
        with self.assertRaises(ValueError):
            audit.validate_answer({"type":"choice"},choice,"choice")

    def test_probability_mass_is_reported_not_judged(self):
        choice={"questions":{"q":{"type":"choice","criteria":{"a":"A","b":"B"}}},
                "declarative_policy":{"type":"choice","questionId":"q","branches":{"a":"x","b":"y"}}}
        # Rounded vectors that the frozen policy uses as given are accepted ...
        self.assertAlmostEqual(audit.validate_answer({"type":"choice","probabilities":{"a":.33,"b":.66}},
                                                     choice,"choice"),0.01)
        self.assertIsNone(audit.validate_answer({"type":"choice","choice":"a"},choice,"choice"))
        # ... while entries outside [0, 1] are still rejected.
        with self.assertRaises(ValueError):
            audit.validate_answer({"type":"choice","probabilities":{"a":1.2,"b":0.0}},choice,"choice")

    def test_rejects_tampering(self):
        mutations = [
            lambda d:d["rows"][1].update(index=0),
            lambda d:d["rows"][1].update(expected_branch="yes"),
            lambda d:d["rows"][1].update(semantic_correct=True),
            lambda d:d["rows"][1]["answer"].update(noul=1.5),
            lambda d:d["rows"][1]["transport"]["primary"].update(attempts=2),
            lambda d:d["run"].update(http_requests=3),
            lambda d:d["summary"].update(semantic_correct=2),
            lambda d:d["by_language"]["unspecified"].update(n=1),
            lambda d:d["rows"].pop(),
            lambda d:d["ablation"].update(choice_ensemble="reverse"),
        ]
        for mutate in mutations:
            d=copy.deepcopy(self.receipt)
            mutate(d)
            with self.subTest(receipt=d), self.assertRaises(ValueError):
                self.replay(d)

    def test_failure_kept_in_denominator(self):
        d=copy.deepcopy(self.receipt)
        row=d["rows"].pop()
        d["failures"].append({**audit.source_row_metadata(self.cases[1],1),
            "index":1,"use_case":"example","error_type":"ValueError","transport":None})
        d["completion"]={"completed":1,"failed":1,"rate":.5}
        d["run"]["successful_decisions"]=1
        d["summary"]=audit.summarize(d["rows"])
        for field,key in (("by_difficulty","difficulty"),("by_case_class","difficulty"),
                          ("by_language","language"),("by_evidence_class","evidence_class"),
                          ("by_policy_type","policy_type"),("by_use_case","use_case")):
            d[field]=audit.grouped(d["rows"],key)
        result=self.replay(d)
        self.assertEqual(result["completion"]["rate"],.5)
        self.assertEqual(result["unknown_failure_transport"],1)

    def test_reject_duplicate_json_and_nonfinite(self):
        for s in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.subTest(s=s),self.assertRaises(ValueError):
                audit.decode(s)


if __name__=="__main__":
    unittest.main()
