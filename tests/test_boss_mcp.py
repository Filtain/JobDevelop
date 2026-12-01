import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import boss_mcp
import search_boards


def tool(name, arg):
    return {'name': name, 'inputSchema': {'properties': {arg: {'type': 'string'}}, 'required': [arg]}}


class BossTests(unittest.TestCase):
    def test_http_search_and_detail_across_rpc_session(self):
        calls = []

        def reply(request, timeout):
            msg = json.loads(request.data)
            calls.append(msg['method'])
            self.assertEqual(request.get_header('Authorization'), 'Bearer boss-fixture')
            if len(calls) > 1:
                self.assertEqual(request.get_header('Mcp-session-id'), 'fixture-session')
            if msg['method'] == 'initialize':
                response = {'protocolVersion': '2025-03-26'}
            elif msg['method'] == 'tools/list':
                response = {'tools': [tool('search_jobs', 'keyword'), tool('get_job_detail', 'id')]}
            elif msg['method'] == 'tools/call':
                params = msg['params']
                if params['name'] == 'search_jobs':
                    self.assertEqual(params['arguments'], {'keyword': '后端'})
                    response = {'structuredContent': {'jobs': [{'id': 'abc', 'title': '后端实习生'}]}}
                else:
                    self.assertEqual(params, {'name': 'get_job_detail', 'arguments': {'id': 'abc'}})
                    row = {'id': 'abc', 'jd': '开发后端服务', 'url': 'https://www.zhipin.com/job_detail/abc.html?session=private'}
                    response = {'content': [{'type': 'text', 'text': json.dumps(row)}]}
            else:
                self.assertEqual(msg['method'], 'notifications/initialized')
                response = {}
            stream = io.BytesIO(json.dumps({'id': msg.get('id'), 'result': response}).encode())
            stream.headers = {'Content-Type': 'application/json', 'Mcp-Session-Id': 'fixture-session'}
            return stream

        env = {'BOSS_MCP_URL': 'http://127.0.0.1:8080/mcp', 'BOSS_MCP_TOKEN': 'boss-fixture', 'XHS_MCP_TOKEN': 'xhs-fixture'}
        with patch.dict(os.environ, env), patch('boss_mcp.build_opener') as opener:
            opener.return_value.open.side_effect = reply
            result = boss_mcp.search('后端')
        self.assertEqual(result['status'], 'details_read')
        self.assertEqual(result['jobs'], [{'title': '后端实习生', 'jd': '开发后端服务', 'url': 'https://www.zhipin.com/job_detail/abc.html'}])
        self.assertEqual(calls, ['initialize', 'notifications/initialized', 'tools/list', 'tools/call', 'tools/call'])

    def test_no_results_distinct_from_failed_search_or_detail(self):
        with patch.dict(os.environ, {'BOSS_MCP_URL': 'https://service.invalid/mcp'}), patch('boss_mcp.connect') as connect:
            client = connect.return_value
            client.tools.return_value = [tool('search_jobs', 'query'), tool('get_job_detail', 'job_id')]
            client.rpc.return_value = {'structuredContent': {'jobs': []}}
            self.assertEqual(boss_mcp.search('后端')['status'], 'no_results')
            client.rpc.side_effect = [{'structuredContent': [{'title': '后端', 'job_id': 'abc'}]}, {'isError': True}]
            partial = boss_mcp.search('后端')
            self.assertEqual((partial['status'], partial['detail_errors']), ('list_only', 1))
            client.tools.return_value = [tool('get_recommend_jobs_tool', 'query'), tool('apply_job', 'keyword')]
            self.assertEqual(boss_mcp.search('后端')['reason'], 'unsupported_search_tool')
            connect.side_effect = HTTPError('https://service.invalid/mcp', 401, 'login', {}, None)
            self.assertEqual(boss_mcp.search('后端')['reason'], 'http_401')

    def test_cli_browser_is_explicit_even_for_interactive_search(self):
        empty = {'status': 'no_results', 'jobs': []}
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True), \
                patch.object(search_boards, 'browser', return_value=empty) as browser, \
                patch.object(search_boards, 'xhs', return_value=empty), contextlib.redirect_stdout(io.StringIO()):
            out = Path(temp) / 'sources.json'
            args = ['search', '--keyword', '招聘', '--english', 'intern', '--board-keyword', '后端',
                    '--interactive', '--out', str(out)]
            with patch.object(sys, 'argv', args):
                search_boards.main()
            browser.assert_called_once_with('shixiseng', '后端', 'default', True, 4)
            pending = json.loads(out.read_text())['BOSS直聘']
            self.assertEqual(pending['status'], 'use_connected_mcp')
            self.assertIn('后端', pending['fallback_query'])
            with patch.object(sys, 'argv', args + ['--boss-source', 'browser']):
                search_boards.main()
            browser.assert_any_call('boss', '后端', 'default', True, 4)

    def test_subset_multi_keyword_limit_and_failure_diagnostic(self):
        url='https://www.zhipin.com/job_detail/abc.html'
        results=[RuntimeError('request to https://user:private@fixture.invalid/path?xsec_token=private failed: forbidden'),
                 {'status':'details_read','jobs':[{'url':url,'jd':'fixture'}]}]
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
                patch.object(boss_mcp,'search',side_effect=results) as boss, \
                patch.object(search_boards,'browser') as browser,patch.object(search_boards,'xhs') as xhs:
            out=Path(temp)/'sources.json'
            with patch.object(sys,'argv',['search','--platforms','boss','--keyword','后端','--keyword','Agent',
                                          '--board-limit','2','--out',str(out)]):
                search_boards.main()
            boss.assert_has_calls([call('后端',2),call('Agent',2)])
            browser.assert_not_called()
            xhs.assert_not_called()
            coverage=json.loads(out.read_text())
        self.assertEqual(set(coverage),{'BOSS直聘'})
        board=coverage['BOSS直聘']
        self.assertEqual(board['jobs'][0]['url'],url)
        self.assertEqual(board['queries'][0]['status'],'unavailable')
        diagnostic=board['queries'][0]['reason']
        self.assertIn('forbidden',diagnostic)
        self.assertNotIn('private',diagnostic)

    def test_insecure_remote_address_rejected_before_request(self):
        with patch('boss_mcp.build_opener') as opener:
            for url in ('http://example.org/mcp', 'https://user:secret@example.org/mcp', 'https://example.org/mcp?token=example'):
                with self.assertRaises(ValueError):
                    boss_mcp.connect(url)
            opener.assert_not_called()

    def test_boss_job_fields_preserve_structured_metadata(self):
        row = {
            'jobName': 'AI Agent 实习生', 'brandName': '示例科技', 'cityName': '上海',
            'postDescription': '负责智能体评测', 'salaryDesc': '300-400/天',
            'publish_time': '2026-11-20', 'degreeName': '本科及以上', 'jobExperience': '在校/应届',
            'jobUrl': 'https://www.zhipin.com/job_detail/xyz.html?session=dropme',
        }
        parsed = boss_mcp.job_fields(row, detail=True)
        self.assertEqual(parsed['salary'], '300-400/天')
        self.assertEqual(parsed['published_at'], '2026-11-20')
        self.assertEqual(parsed['education'], '本科及以上')
        self.assertEqual(parsed['experience'], '在校/应届')
        self.assertEqual(parsed['url'], 'https://www.zhipin.com/job_detail/xyz.html')

    def test_shixiseng_fallback_query_and_multi_keyword_browser_batch(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()), \
                patch.dict(os.environ, {}, clear=True):
            out = Path(temp) / 'sources.json'
            with patch.object(search_boards, 'browser', side_effect=FileNotFoundError('node')), \
                    patch.object(sys, 'argv', ['search', '--platforms', 'shixiseng', '--keyword', '后端', '--out', str(out)]):
                search_boards.main()
            single = json.loads(out.read_text())['实习僧']
            self.assertEqual(single['status'], 'unavailable')
            self.assertEqual(single['fallback_query'], 'site:shixiseng.com/intern/ 后端')

            batch_payload = json.dumps({'site': 'shixiseng', 'queries': [
                {'site': 'shixiseng', 'keyword': '后端', 'status': 'details_read',
                 'jobs': [{'url': 'https://www.shixiseng.com/intern/inn_1', 'jd': 'jd1'}]},
                {'site': 'shixiseng', 'keyword': 'Agent', 'status': 'no_readable_list', 'jobs': []},
            ]})
            fake_proc = unittest.mock.Mock(stdout=batch_payload)
            with patch('search_boards.subprocess.run', return_value=fake_proc) as run_mock, \
                    patch.object(sys, 'argv', ['search', '--platforms', 'shixiseng', '--keyword', '后端',
                                               '--keyword', 'Agent', '--city', '上海', '--out', str(out)]):
                search_boards.main()
            run_mock.assert_called_once()
            cmd = run_mock.call_args.args[0]
            self.assertIn('--batch', cmd)
            self.assertIn('上海', cmd)
            multi = json.loads(out.read_text())['实习僧']
            self.assertEqual(multi['status'], 'details_read')
            self.assertEqual(multi['queries'][1]['fallback_query'], 'site:shixiseng.com/intern/ Agent 上海')
