"""Streamable HTTP transport shared by the read-only job connectors."""
import json
from urllib.request import Request


def parse_response(body, content_type, expected_id):
    if not body.strip():
        return {}
    if 'text/event-stream' in content_type:
        events = body.replace('\r\n', '\n').split('\n\n')
        messages = []
        for event in events:
            data = '\n'.join(line[5:].lstrip(' ') for line in event.splitlines() if line.startswith('data:'))
            if data:
                messages.append(json.loads(data))
    else:
        messages = [json.loads(body)]
    for msg in messages:
        if msg.get('id') == expected_id:
            if 'error' in msg:
                raise RuntimeError('MCP RPC error: ' + json.dumps(msg['error'], ensure_ascii=False))
            return msg.get('result', {})
    raise RuntimeError('No matching MCP response')


class StreamableHTTP:
    def __init__(self, endpoint, opener, token, timeout):
        self.endpoint = endpoint
        self.opener = opener
        self.token = token
        self.session = None
        self.sequence = 0
        self.protocol = None
        self.timeout = timeout

    def rpc(self, method, params=None, notification=False):
        self.sequence += 1
        body = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if not notification:
            body['id'] = self.sequence
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.session:
            headers['Mcp-Session-Id'] = self.session
        if self.protocol:
            headers['MCP-Protocol-Version'] = self.protocol
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        req = Request(self.endpoint, json.dumps(body).encode(), headers=headers, method='POST')
        with self.opener.open(req, timeout=self.timeout) as response:
            self.session = response.headers.get('Mcp-Session-Id', self.session)
            # Stop on our matching SSE event even when the stream remains open.
            content_type = response.headers.get('Content-Type', '')
            if notification:
                return {}
            if 'text/event-stream' in content_type:
                event = []
                for raw in response:
                    line = raw.decode('utf-8')
                    event.append(line)
                    if not line.strip():
                        try:
                            return parse_response(''.join(event), content_type, body['id'])
                        except RuntimeError as exc:
                            if str(exc) != 'No matching MCP response':
                                raise
                        event = []
                raise RuntimeError('MCP event stream ended before result')
            return parse_response(response.read().decode(), content_type, body['id'])

    def initialize(self):
        result = self.rpc('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {},
                          'clientInfo': {'name': 'jobdevelop-readonly', 'version': '1.0'}})
        self.protocol = result['protocolVersion']
        self.rpc('notifications/initialized', notification=True)
        return result

    def tools(self):
        found, cursor = [], None
        seen = set()
        while True:
            result = self.rpc('tools/list', {'cursor': cursor} if cursor else {})
            found.extend(result.get('tools', []))
            cursor = result.get('nextCursor')
            if not cursor:
                return found
            if cursor in seen:
                raise RuntimeError('MCP tools/list returned a repeated cursor')
            seen.add(cursor)
