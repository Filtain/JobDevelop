"""Read-only job search and detail for the Shixiseng partner API."""
import argparse
import base64
import hashlib
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    # Signed requests belong to the documented endpoint only.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def make_request(operation, value, limit, app_id, secret, timestamp):
    signature = hashlib.md5((app_id + secret + timestamp).encode()).hexdigest().upper()
    if operation == 'search':
        path = '/intern/search'
        fields = {'keyword': value, 'page': 1, 'limit': limit}
    elif operation == 'detail':
        path = '/intern/info'
        fields = {'uuid': value}
    else:
        raise ValueError('Unknown operation')
    fields['sign'] = signature
    auth = base64.b64encode((app_id + ':' + timestamp).encode()).decode()
    return Request('https://open.shixiseng.com' + path, data=urlencode(fields).encode(),
                   headers={'Authorization': auth, 'Accept': 'text/html',
                            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    search = commands.add_parser('search')
    search.add_argument('value', metavar='KEYWORD')
    search.add_argument('--limit', type=int, choices=range(1, 21), default=5, metavar='1..20')
    commands.add_parser('detail').add_argument('value', metavar='JOB_UUID')
    args = parser.parse_args()
    app_id = os.environ.get('SHIXISENG_APP_ID')
    secret = os.environ.get('SHIXISENG_APP_SECRET')
    if not app_id or not secret:
        print('实习僧 API 待开通。运行环境需要 SHIXISENG_APP_ID 和 SHIXISENG_APP_SECRET。', file=sys.stderr)
        return 2
    request = make_request(args.operation, args.value, getattr(args, 'limit', None),
                           app_id, secret, str(int(time.time())))
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise ValueError
        if result.get('code') != 100:
            print('实习僧业务返回码', result.get('code'), file=sys.stderr)
            return 2
        payload = result.get('msg')
        if not isinstance(payload, list if args.operation == 'search' else dict):
            raise ValueError
    except HTTPError as exc:
        print('实习僧 HTTP 状态码', exc.code, file=sys.stderr)
        return 2
    except (URLError, OSError, ValueError):
        print('实习僧连接失败或响应格式异常。', file=sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
