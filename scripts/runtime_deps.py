"""Resolve optional runtime dependencies from the standard runtime or explicit overrides."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from urllib.parse import urlsplit

from xhs_mcp import Client

SCRIPTS = Path(__file__).resolve().parent


def node_command(script,*args):
    node=os.getenv('JOBDEVELOP_NODE') or 'node'
    return [node,str(SCRIPTS/script),*args]


def check_node(script):
    try:
        result=subprocess.run(node_command(script,'--check'),capture_output=True,encoding='utf-8',timeout=15,check=True)
        return json.loads(result.stdout)
    except FileNotFoundError:
        return {'available':False,'reason':'找不到 Node。'}
    except subprocess.TimeoutExpired:
        return {'available':False,'reason':'Node 依赖检查超时。'}
    except (OSError, ValueError, subprocess.CalledProcessError):
        return {'available':False,'reason':'Node 未能运行依赖检查。'}


def doctor():
    python={name:importlib.util.find_spec(name) is not None
            for name in ('openpyxl','pypdf','docx','pypdfium2','PIL','lxml')}
    artifact=check_node('jobs_workbook.cjs')
    browser=check_node('board_search.cjs')
    node_export=artifact['available'] and python['lxml']
    endpoint=urlsplit(Client().endpoint)
    try:
        with socket.create_connection((endpoint.hostname,endpoint.port),timeout=0.5):
            xhs_listening=True
    except OSError:
        xhs_listening=False
    return {
        'python':{'executable':sys.executable,'modules':python},
        'resume':{'txt_md':True,'docx':python['docx'],'pdf':python['pypdf'],
                  'scanned_pdf':python['pypdf'] and python['pypdfium2'] and python['PIL']
                                and bool(shutil.which('osascript') or shutil.which('tesseract')),
                  'doc':bool(shutil.which('textutil'))},
        'excel':{'available':python['openpyxl'] or node_export,
                 'backend':'openpyxl' if python['openpyxl'] else 'artifact-tool' if node_export else None,
                 'preview':node_export,'artifact_tool':artifact},
        'browser':browser,
        'platforms':{
            'BOSS直聘':{'primary':'http_mcp' if os.getenv('BOSS_MCP_URL') else 'connected_mcp',
                        'browser_available':browser['available'],'fallback':'web_search'},
            '实习僧':{'primary':'merchant_api' if os.getenv('SHIXISENG_APP_ID') and os.getenv('SHIXISENG_APP_SECRET')
                     else 'browser' if browser['available'] else 'web_search','fallback':'web_search'},
            '领英':{'primary':'provider_api' if os.getenv('FANTASTIC_JOBS_API_KEY') else 'web_search'},
            '小红书':{'local_mcp_listening':xhs_listening,'next':'search' if xhs_listening else 'xhs-setup 或已连接的只读工具'}},
        'workspace':str(Path(os.getenv('JOBDEVELOP_WORKSPACE') or Path.cwd()).resolve()),
        'checks':'执行环境依赖、配置与小红书本机端口。登录、远端可达性及搜索结果由检索验证。'}
