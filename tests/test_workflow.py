import copy
import datetime as dt
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import jobdevelop as jd
import xhs_mcp as xhs


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            'resume': {'evidence': [{'id': 'E1'}]},
            'taste': {'seed_feature_weights': {}, 'hard_constraints': [
                {'field':'job_type','operator':'allow','values':['日常实习']}]},
            'opportunities': {}, 'feedback': [], 'runs': [],
        }
        self.job = {
            'company':'测试公司','team':'测试团队','title':'测试岗位','job_type':'unknown',
            'role_family':'研发','location':'unknown','official_job_id':'test-123',
            'status':'unverified','features':['agent_evaluation'],
            'sources':[{'url':'https://example.org/jobs/123','checked_at':'2026-01-01','source_type':'job_board'}],
            'requirements':[{'requirement':'测试开发','rationale':'测试项目','support':'direct','evidence_ids':['E1']}],
            'eligibility':[{'state':'pending','reason':'时长未知'}],
        }

    def test_same_official_id_is_deduplicated(self):
        key = jd.upsert(self.state, self.job)
        self.job['title'] += '（更新）'
        self.assertEqual(key, jd.upsert(self.state, self.job))
        self.assertEqual(len(self.state['opportunities']), 1)

    def test_unknown_constraints_never_become_passed(self):
        key = jd.upsert(self.state, self.job)
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'needs_verification')

    def test_high_fit_cannot_override_hard_mismatch(self):
        self.job['job_type'] = '全职'
        key = jd.upsert(self.state, self.job)
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'excluded')

    def test_unverified_source_cannot_claim_open(self):
        self.job['status'] = 'verified_open'
        with self.assertRaises(ValueError):
            jd.upsert(self.state, self.job)

    def test_fabricated_evidence_is_rejected(self):
        self.job['requirements'][0]['evidence_ids'] = ['made-up']
        with self.assertRaises(ValueError):
            jd.upsert(self.state, self.job)

    def test_rejection_does_not_generalize_and_retraction_restores(self):
        key = jd.upsert(self.state, self.job)
        self.job['official_job_id'] = 'test-only-other-role'
        key2 = jd.upsert(self.state, self.job)
        before = jd.rank_job(self.state, self.state['opportunities'][key2])['taste_score']
        event = jd.feedback(self.state, {'type':'decision','job_id':key,'decision':'reject',
                            'quote':'TEST FIXTURE: skip this role','source_ref':'unit-test'})
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key2])['taste_score'], before)
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'excluded')
        jd.feedback(self.state, {'type':'retract','target_id':event,'quote':'TEST FIXTURE: undo','source_ref':'unit-test'})
        self.assertNotEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'excluded')

    def test_feedback_idempotent_and_reversible(self):
        key = jd.upsert(self.state, self.job)
        before = jd.rank_job(self.state, self.state['opportunities'][key])['taste_score']
        e = {'type':'dimension','feature':'agent_evaluation','direction':1,'quote':'TEST FIXTURE','source_ref':'unit-test'}
        key_event = jd.feedback(self.state, e)
        jd.feedback(self.state, e)
        self.assertEqual(len(self.state['feedback']), 1)
        self.assertGreater(jd.rank_job(self.state, self.state['opportunities'][key])['taste_score'], before)
        jd.feedback(self.state, {'type':'retract','target_id':key_event,'quote':'TEST FIXTURE: undo','source_ref':'unit-test'})
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key])['taste_score'], before)

    def test_explicit_constraint_replacement_can_widen_search(self):
        jd.feedback(self.state, {'type':'constraint','field':'job_type','operator':'allow','values':['全职','日常实习'],
                     'supersedes_same_field':True,'quote':'TEST FIXTURE: full-time also','source_ref':'unit-test'})
        self.job['job_type'] = '全职'
        key = jd.upsert(self.state, self.job)
        self.assertNotEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'excluded')

    def test_sse_and_rpc_errors(self):
        self.assertEqual(xhs.parse_response('event: message\ndata: {"id":2,"result":{"ok":true}}\n\n',
                         'text/event-stream', 2), {'ok':True})
        with self.assertRaises(RuntimeError):
            xhs.parse_response('{"id":1,"error":{"code":-1}}','application/json',1)

    def test_mcp_write_denied_before_network(self):
        client = xhs.Client()
        with self.assertRaises(ValueError):
            client.call('publish_content', {'title':'test'})

    def test_run_retry_does_not_duplicate_history(self):
        run = {'id':'test-only-run','report_file':'test-only.md','shortlist':[]}
        jd.record_run(self.state, run)
        jd.record_run(self.state, run)
        self.assertEqual(len(self.state['runs']), 1)

    def test_canonical_url_strips_userinfo_and_sensitive_query_params(self):
        dirty = ('https://user:secret@Example.ORG:8443/jobs/123/'
                 '?access_token=abc&session=xyz&api_key=k&auth_token=t&client_secret=s&utm_source=app&page=2')
        self.assertEqual(jd.canonical_url(dirty), 'https://example.org:8443/jobs/123?page=2')
        self.assertEqual(jd.canonical_url('https://Example.ORG:443/jobs/123?ticket=9&id=42'),
                         'https://example.org/jobs/123?id=42')

    def test_normalized_location_and_company_constraints(self):
        jd.feedback(self.state, {'type':'constraint','field':'location','operator':'allow','values':['上海'],
                                 'quote':'只看上海','source_ref':'unit-test'})
        jd.feedback(self.state, {'type':'constraint','field':'company','operator':'allow','values':['字节跳动'],
                                 'quote':'看字节','source_ref':'unit-test'})
        self.job.update(job_type='日常实习',company='北京字节跳动科技有限公司',location='上海-徐汇区')
        key = jd.upsert(self.state, self.job)
        self.assertNotEqual(jd.rank_job(self.state, self.state['opportunities'][key])['gate'], 'excluded')

        self.job.update(official_job_id='multi-city',location='北京/上海市')
        key2 = jd.upsert(self.state, self.job)
        self.assertNotEqual(jd.rank_job(self.state, self.state['opportunities'][key2])['gate'], 'excluded')

        self.job.update(official_job_id='other-city',location='深圳-南山区')
        key3 = jd.upsert(self.state, self.job)
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key3])['gate'], 'excluded')

        # Excluding Beijing blocks Beijing-only roles, not Beijing/Shanghai dual-city roles.
        jd.feedback(self.state, {'type':'constraint','field':'location','operator':'exclude','values':['北京'],
                                 'supersedes_same_field':True,'quote':'不去北京','source_ref':'unit-test'})
        self.job.update(official_job_id='bj-only',location='北京-海淀区')
        key4 = jd.upsert(self.state, self.job)
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key4])['gate'], 'excluded')
        self.assertNotEqual(jd.rank_job(self.state, self.state['opportunities'][key2])['gate'], 'excluded')

    def test_category_default_weights_and_expired_deadline(self):
        self.job.update(job_type='日常实习',location='上海',requirements=[
            {'category':'must_have','requirement':'Python 核心能力','rationale':'缺失','support':'missing','evidence_ids':[]},
            {'category':'nice_to_have','requirement':'加分项','rationale':'具备','support':'direct','evidence_ids':['E1']},
        ])
        key = jd.upsert(self.state, self.job)
        # must_have=3 (missing=0), nice_to_have=1 (direct=1) => 1/(3+1) = 25.0
        self.assertEqual(jd.rank_job(self.state, self.state['opportunities'][key])['fit_score'], 25.0)

        now = dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
        self.job['deadline_at'] = '2026-11-30'
        key = jd.upsert(self.state, self.job)
        ranked = jd.rank_job(self.state, self.state['opportunities'][key], as_of=now)
        self.assertEqual(ranked['gate'], 'excluded')
        self.assertTrue(any('已过截止日期' in msg for msg in ranked['blocked']))
        ranked_before = jd.rank_job(self.state, self.state['opportunities'][key],
                                    as_of=dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc))
        self.assertNotEqual(ranked_before['gate'], 'excluded')


if __name__ == '__main__':
    unittest.main()
