import unittest

from systemone_reflex_runner import source_row_metadata


class SystemOneReflexRunnerMetadataTest(unittest.TestCase):
    def test_legacy_metadata_remains_compatible(self):
        got=source_row_metadata({'caseId':'old-1','difficulty':'fixture'},0)
        self.assertEqual(got,{
            'case_id':'old-1','difficulty':'fixture',
            'language':'unspecified','evidence_class':'unspecified',
        })

    def test_core_v1_gate_metadata_is_normalized_without_payload_change(self):
        row={
            'id':'new-1','caseClass':'boundary','language':'es',
            'evidenceClass':'blind_synthetic_workflow',
            'state':{'x':1},
        }
        before=dict(row)
        got=source_row_metadata(row,7)
        self.assertEqual(got,{
            'case_id':'new-1','difficulty':'boundary','language':'es',
            'evidence_class':'blind_synthetic_workflow',
        })
        self.assertEqual(row,before)

    def test_index_is_last_resort_case_identity(self):
        self.assertEqual(source_row_metadata({},3)['case_id'],'3')


class TransportRetryTest(unittest.TestCase):
    def test_retries_retryable_503_and_preserves_ledger(self):
        from systemone_http import HttpResult, SystemOneHttpError
        from systemone_reflex_runner import call_with_transport_retries
        calls=[]
        def fn():
            calls.append(1)
            if len(calls)==1:
                raise SystemOneHttpError(503,'provider unavailable')
            return HttpResult({'answers':{}},1.0,200,{})
        result, meta = call_with_transport_retries(fn,max_retries=2,backoff_ms=0,sleep_fn=lambda _:None)
        self.assertEqual(result.status,200)
        self.assertEqual(meta['attempts'],2)
        self.assertEqual(meta['retries_used'],1)
        self.assertEqual(meta['retry_statuses'],[503])

    def test_does_not_retry_semantic_4xx(self):
        from systemone_http import SystemOneHttpError
        from systemone_reflex_runner import call_with_transport_retries
        calls=[]
        def fn():
            calls.append(1); raise SystemOneHttpError(422,'bad request')
        with self.assertRaises(SystemOneHttpError):
            call_with_transport_retries(fn,max_retries=2,backoff_ms=0,sleep_fn=lambda _:None)
        self.assertEqual(len(calls),1)

    def test_exhausted_retry_keeps_attempt_metadata_on_original_error(self):
        from systemone_http import SystemOneHttpError
        from systemone_reflex_runner import call_with_transport_retries
        def fn(): raise SystemOneHttpError(503,'still unavailable')
        with self.assertRaises(SystemOneHttpError) as ctx:
            call_with_transport_retries(fn,max_retries=2,backoff_ms=0,sleep_fn=lambda _:None)
        self.assertEqual(ctx.exception.reflexbench_transport_meta['attempts'],3)
        self.assertEqual(ctx.exception.reflexbench_transport_meta['retries_used'],2)
        self.assertEqual(ctx.exception.reflexbench_transport_meta['retry_statuses'],[503,503,503])

    def test_retries_connection_error(self):
        from systemone_http import HttpResult
        from systemone_reflex_runner import call_with_transport_retries
        calls=[]
        def fn():
            calls.append(1)
            if len(calls)<3: raise ConnectionError('reset')
            return HttpResult({'answers':{}},1.0,200,{})
        _, meta = call_with_transport_retries(fn,max_retries=2,backoff_ms=0,sleep_fn=lambda _:None)
        self.assertEqual(meta['attempts'],3)
        self.assertEqual(meta['retries_used'],2)
        self.assertEqual(meta['retry_statuses'],[None,None])


if __name__=='__main__': unittest.main()


class FrozenRetryPolicyPreflightTest(unittest.TestCase):
    ROOT=__import__('pathlib').Path(__file__).resolve().parents[1]

    def sha(self,name):
        import hashlib
        return hashlib.sha256((self.ROOT/'corpora'/name).read_bytes()).hexdigest()

    def test_missing_manifests_directory_is_reported_not_silently_passed(self):
        import tempfile
        from pathlib import Path
        from systemone_reflex_runner import frozen_retry_policy_mismatch
        with tempfile.TemporaryDirectory() as tmp:
            msg=frozen_retry_policy_mismatch(self.sha('reflex-public-fixtures-8e2eafa.jsonl'),0,0.0,Path(tmp)/'absent')
        self.assertIsNotNone(msg)
        self.assertIn('cannot verify',msg)

    def test_gate_v2_with_runner_defaults_is_rejected_with_exact_flags(self):
        from systemone_reflex_runner import frozen_retry_policy_mismatch
        msg=frozen_retry_policy_mismatch(self.sha('reflex-core-v1-workflow-gate-v2.jsonl'),0,0.0)
        self.assertIsNotNone(msg)
        self.assertIn('--transport-retries 2 --transport-retry-backoff-ms 2000',msg)

    def test_gate_v2_partial_match_is_still_rejected(self):
        from systemone_reflex_runner import frozen_retry_policy_mismatch
        sha=self.sha('reflex-core-v1-workflow-gate-v2.jsonl')
        self.assertIsNotNone(frozen_retry_policy_mismatch(sha,2,0.0))
        self.assertIsNotNone(frozen_retry_policy_mismatch(sha,0,2000.0))

    def test_gate_v2_with_frozen_policy_passes(self):
        from systemone_reflex_runner import frozen_retry_policy_mismatch
        self.assertIsNone(frozen_retry_policy_mismatch(self.sha('reflex-core-v1-workflow-gate-v2.jsonl'),2,2000.0))

    def test_corpora_without_predeclared_policy_are_unconstrained(self):
        from systemone_reflex_runner import frozen_retry_policy_mismatch
        for name in ('reflex-core-v1-workflow-gate-v1.jsonl','reflex-public-fixtures-8e2eafa.jsonl'):
            self.assertIsNone(frozen_retry_policy_mismatch(self.sha(name),0,0.0),name)

    def test_cli_fails_closed_before_any_request(self):
        import sys
        from unittest import mock
        import systemone_reflex_runner as runner
        argv=['runner','--corpus',str(self.ROOT/'corpora'/'reflex-core-v1-workflow-gate-v2.jsonl'),
              '--registry','/nonexistent','--base-url','http://127.0.0.1:9','--engine','x',
              '--engine-revision','x','--output','/nonexistent/out.json']
        with mock.patch.object(sys,'argv',argv), \
             mock.patch.object(runner,'SystemOneHttpClient',side_effect=AssertionError('no request expected')):
            with self.assertRaises(SystemExit) as ctx:
                runner.main()
        self.assertIn('--transport-retries 2',str(ctx.exception.code))
