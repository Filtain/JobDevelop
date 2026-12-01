from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import connect_xhs as xhs
import search_boards
import xhs_mcp


def result(value):
    return {'content':[{'type':'text','text':json.dumps(value)}]}


class ConnectionAcceptanceTests(unittest.TestCase):
    def test_login_requires_positive_unambiguous_evidence(self):
        self.assertTrue(xhs.login_ok({'content':[{'type':'text','text':'✅ 已登录\n用户名: fixture'}]}))
        self.assertFalse(xhs.login_ok({'content':[{'type':'text','text':'未登录，请在已登录后重试'}]}))
        self.assertFalse(xhs.login_ok({'structuredContent':{'is_logged_in':False},'content':[{'type':'text','text':'已登录'}]}))

    def test_empty_or_non_note_search_cannot_pass(self):
        for value in ({'feeds':[]}, {'message':'请登录'}, {'feeds':[{'id':'../../x','noteCard':{'displayTitle':'fixture'},'xsecToken':'fixture'}]}):
            with self.assertRaises(RuntimeError):
                xhs.search_notes(result(value))

    def test_real_search_shape_and_matching_detail(self):
        feed_id='0123456789abcdef01234567'
        notes=xhs.search_notes(result({'feeds':[{'id':feed_id,'noteCard':{'displayTitle':'fixture'},'xsecToken':'fixture-token'}]}))
        self.assertEqual(notes[0]['id'],feed_id)
        detail=result({'data':{'note':{'noteId':feed_id,'desc':'fixture text'}}})
        self.assertTrue(xhs.detail_ok(detail,feed_id))
        self.assertFalse(xhs.detail_ok(detail,'ffffffffffffffffffffffff'))

    def test_multi_keyword_budget_deduplicates_detail_requests(self):
        ids=[f'{i:024x}' for i in range(4)]
        def reply(tool,args):
            if tool=='check_login_status':
                return result({'is_logged_in':True})
            if tool=='search_feeds':
                found=ids[:2] if args['keyword']=='后端' else ids[1:]
                return result({'feeds':[{'id':id_,'noteCard':{'displayTitle':'fixture'},'xsecToken':'private'} for id_ in found]})
            return result({'data':{'note':{'noteId':args['feed_id'],'desc':'fixture'}}})
        with patch.object(search_boards,'connect') as connect:
            client=connect.return_value
            client.call.side_effect=reply
            outcome=search_boards.xhs(['后端','Agent'],False,limit=3)
        details=[entry.args[1]['feed_id'] for entry in client.call.call_args_list if entry.args[0]=='get_feed_detail']
        self.assertEqual(details,ids[:3])
        self.assertEqual(len(outcome['jobs']),3)
        self.assertEqual([r['status'] for r in outcome['queries']],['details_read','details_read'])
        self.assertNotIn('private',json.dumps(outcome))

    def test_connection_discovery_is_written_to_private_runtime(self):
        feed='0123456789abcdef01234567'
        with tempfile.TemporaryDirectory() as tmp:
            workspace=Path(tmp)
            runtime=workspace/'.runtime'
            with patch.object(xhs,'RUNTIME',runtime),patch.object(xhs.state_io,'WORKSPACE',workspace), \
                    patch.object(xhs.state_io,'DEFAULT_STATE',workspace/'data/job_search_state.json'), \
                    patch.object(sys,'argv',['xhs-setup','--check-only']),patch.object(xhs,'connect') as connect, \
                    redirect_stdout(io.StringIO()):
                connect.return_value.call.side_effect=[
                    result({'is_logged_in':True}),
                    result({'feeds':[{'id':feed,'noteCard':{'displayTitle':'fixture'},'xsecToken':'private'}]}),
                    result({'data':{'note':{'noteId':feed,'desc':'fixture'}}})]
                self.assertEqual(xhs.main(),0)
            discovery=runtime/'xhs-latest-discovery.json'
            self.assertTrue(discovery.is_file())
            self.assertNotIn('private',discovery.read_text())
            self.assertFalse((workspace/'data').exists())
            connector=json.loads((runtime/'xhs-connection.json').read_text())
            self.assertEqual(connector['discovery_file'],'.runtime/xhs-latest-discovery.json')

    def test_mcp_error_cannot_be_a_success(self):
        failed={'isError':True,'structuredContent':{'is_logged_in':True}}
        with self.assertRaises(RuntimeError):
            xhs.login_ok(failed)

    def test_connect_xhs_sanitizes_error_before_saving_and_printing(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace=Path(tmp)
            runtime=workspace/'.runtime'
            err=io.StringIO()
            leak=RuntimeError('request to https://u:pw@xhs.invalid/mcp?xsec_token=secret_val failed: Bearer tok123')
            with patch.object(xhs,'RUNTIME',runtime),patch.object(xhs.state_io,'WORKSPACE',workspace), \
                    patch.object(xhs.state_io,'DEFAULT_STATE',workspace/'data/job_search_state.json'), \
                    patch.object(sys,'argv',['xhs-setup','--check-only']), \
                    patch.object(xhs,'connect',side_effect=leak),patch.object(sys,'stderr',err):
                self.assertEqual(xhs.main(),2)
            connector=json.loads((runtime/'xhs-connection.json').read_text())
            self.assertNotIn('secret_val',connector['blocker'])
            self.assertNotIn('tok123',connector['blocker'])
            self.assertNotIn('pw',connector['blocker'])
            self.assertNotIn('secret_val',err.getvalue())

    def test_xhs_client_caches_tools_list_and_extracts_metadata(self):
        client=xhs_mcp.Client()
        rpc_calls=[]
        def fake_rpc(method,params=None,notification=False):
            rpc_calls.append(method)
            if method=='tools/list':
                return {'tools':[{'name':'check_login_status','inputSchema':{'properties':{},'required':[]}}]}
            return {'structuredContent':{'is_logged_in':True}}
        with patch.object(client,'rpc',side_effect=fake_rpc):
            client.call('check_login_status',{})
            client.call('check_login_status',{})
        self.assertEqual(rpc_calls.count('tools/list'),1)

        feed_id='0123456789abcdef01234567'
        detail=result({'data':{
            'note':{'noteId':feed_id,'title':'招聘','desc':'后端实习','time':1763856000000,
                    'user':{'userId':'u1','nickname':'HR小王'},
                    'tagList':[{'name':'日常实习'},{'name':'后端'}]},
            'comments':{'list':[
                {'content':'邮箱投递 hr@example.org','userInfo':{'userId':'u1'}},
                {'content':'蹲一个','userInfo':{'userId':'u2'}},
            ]},
        }})
        extracted=search_boards.extract_xhs_note(detail,feed_id)
        self.assertEqual(extracted['published_at'],'2025-11-23')
        self.assertEqual(extracted['author'],'HR小王')
        self.assertEqual(extracted['tags'],['日常实习','后端'])
        self.assertEqual(extracted['author_comments'],['邮箱投递 hr@example.org'])

    def test_save_connector_never_mutates_legacy_default_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace=Path(tmp)
            runtime=workspace/'.runtime'
            legacy=workspace/'data/job_search_state.json'
            legacy.parent.mkdir(parents=True)
            original=json.dumps({'revision':7,'connectors':{'xiaohongshu':{'status':'old'}}})
            legacy.write_text(original,encoding='utf-8')
            with patch.object(xhs,'RUNTIME',runtime),patch.object(xhs.state_io,'WORKSPACE',workspace), \
                    patch.object(xhs.state_io,'DEFAULT_STATE',legacy):
                xhs.save_connector(status='ready',tested_search=True)
            self.assertEqual(legacy.read_text(encoding='utf-8'),original)
            saved=json.loads((runtime/'xhs-connection.json').read_text(encoding='utf-8'))
            self.assertEqual(saved['status'],'ready')
            self.assertTrue(saved['tested_search'])


if __name__ == '__main__':
    unittest.main()
