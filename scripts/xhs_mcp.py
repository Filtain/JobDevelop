#!/usr/bin/env python3
"""Small read-only Streamable HTTP MCP client; no credentials in output."""
import argparse
import base64
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler

from mcp_http import StreamableHTTP, parse_response
import search_errors

READ_TOOLS = {'check_login_status', 'search_feeds', 'get_feed_detail'}
AUTH_TOOLS = {'get_login_qrcode'}


class Client(StreamableHTTP):
    def __init__(self, endpoint='http://127.0.0.1:18060/mcp', timeout=50):
        host = urlsplit(endpoint)
        if host.hostname not in ('localhost', '127.0.0.1', '::1') or host.scheme != 'http':
            raise ValueError('Only a local HTTP MCP endpoint is configured')
        super().__init__(endpoint, build_opener(ProxyHandler({})), os.getenv('XHS_MCP_TOKEN'), timeout)
        self._tools_cache = None

    def tools(self, *, refresh=False):
        if self._tools_cache is None or refresh:
            self._tools_cache = super().tools()
        return self._tools_cache

    def call(self, name, arguments, auth=False):
        if name not in (READ_TOOLS | (AUTH_TOOLS if auth else set())):
            raise ValueError('Tool is outside the search/read allowlist')
        available = {t['name']: t for t in self.tools()}
        if name not in available:
            raise RuntimeError('Tool not advertised by this server: ' + name)
        schema = available[name].get('inputSchema', {})
        missing = set(schema.get('required', [])) - arguments.keys()
        if missing:
            raise ValueError('Missing required arguments: ' + ','.join(sorted(missing)))
        result = self.rpc('tools/call', {'name': name, 'arguments': arguments})
        if result.get('isError'):
            raise RuntimeError('MCP tool failed: ' + json.dumps(result.get('content', []), ensure_ascii=False))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', default='http://127.0.0.1:18060/mcp')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('tools')
    sub.add_parser('status')
    sub.add_parser('search').add_argument('keyword')
    detail = sub.add_parser('detail')
    detail.add_argument('feed_id')
    detail.add_argument('xsec_token')
    sub.add_parser('login').add_argument('--qr-out', type=Path, default=Path('.runtime/xhs-login.png'))
    args = parser.parse_args()
    try:
        client = Client(args.endpoint)
        client.initialize()
        if args.command == 'tools':
            result = [t for t in client.tools() if t['name'] in READ_TOOLS | AUTH_TOOLS]
        elif args.command == 'status':
            result = client.call('check_login_status', {})
        elif args.command == 'search':
            result = client.call('search_feeds', {'keyword': args.keyword})
        elif args.command == 'detail':
            result = client.call('get_feed_detail', {'feed_id': args.feed_id, 'xsec_token': args.xsec_token,
                                                   'load_all_comments': False})
        else:
            result = client.call('get_login_qrcode', {}, auth=True)
            for block in result.get('content', []):
                if block.get('type') == 'image':
                    args.qr_out.parent.mkdir(parents=True, exist_ok=True)
                    args.qr_out.write_bytes(base64.b64decode(block.pop('data')))
                    block['local_path'] = str(args.qr_out.resolve())
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception as exc:
        print(json.dumps({'status': 'unavailable', 'error': search_errors.reason(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(2)


if __name__ == '__main__':
    main()
