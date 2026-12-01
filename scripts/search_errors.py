"""Keep useful search diagnostics without exposing connector credentials."""
from http import HTTPStatus
import json
import os
import re
import subprocess
from urllib.error import HTTPError, URLError

SECRETS=('BOSS_MCP_TOKEN','XHS_MCP_TOKEN','SHIXISENG_APP_ID','SHIXISENG_APP_SECRET',
         'FANTASTIC_JOBS_API_KEY')
URL=re.compile(r'https?://[^\s<>"\x27]+',re.I)
AUTH=re.compile(r'\b(?:Bearer\s+[^\s,;}]+|(?:authorization|cookie|[\w-]*token|[\w-]*secret|'
                r'api[_-]?key|password|session[_-]?id|sign)["\x27]?\s*[:=]\s*(?:"[^"]*"|\x27[^\x27]*\x27|[^\s,;&}]+))',re.I)


def reason(exc):
    if isinstance(exc,HTTPError):
        try:
            return f'HTTP {exc.code} {HTTPStatus(exc.code).phrase}'
        except ValueError:
            return f'HTTP {exc.code}'
    if isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)):
        return '连接或查询超时'
    if isinstance(exc,subprocess.CalledProcessError):
        return f'浏览器进程执行失败（退出码 {exc.returncode}）'
    if isinstance(exc,json.JSONDecodeError):
        return f'响应 JSON 格式异常（第 {exc.lineno} 行）'
    message=str(exc.reason if isinstance(exc,URLError) else exc)
    if message.startswith(('MCP tool failed:', 'MCP RPC error:')):
        return 'MCP 工具或服务返回错误'
    if isinstance(exc,FileNotFoundError) and exc.filename:
        return '缺少可执行文件，请运行 doctor 检查运行环境'
    message=URL.sub('[URL]',message)
    message=AUTH.sub('[凭据已隐藏]',message)
    for name in SECRETS:
        value=os.getenv(name)
        if value:
            message=message.replace(value,'[凭据已隐藏]')
    message=' '.join(message.split())[:180]
    return f'{type(exc).__name__}: {message}' if message else type(exc).__name__
