#!/usr/bin/env python3
"""User-run local setup, QR login, and read-only search acceptance.

Run in a normal interactive terminal. No global configuration or startup service
is changed. This process owns only the server it starts and stops it on exit.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from file_lock import exclusive_lock
import jobdevelop as state_io
import search_errors
from xhs_mcp import Client, READ_TOOLS

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = state_io.WORKSPACE / '.runtime'


def payloads(result):
    """Read structured results without treating prose or errors as success."""
    if result.get('isError'):
        raise RuntimeError('MCP工具返回失败，接入未通过验收。')
    output = []
    if isinstance(result.get('structuredContent'), dict):
        output.append(result['structuredContent'])
    for block in result.get('content', []):
        if block.get('type') == 'text':
            try:
                output.append(json.loads(block['text']))
            except (ValueError, KeyError):
                pass
    return output


def login_ok(result):
    flags = []
    for item in payloads(result):
        if isinstance(item, dict) and isinstance(item.get('is_logged_in'), bool):
            flags.append(item['is_logged_in'])
    if flags:
        return all(flags)
    text = '\n'.join(b.get('text', '') for b in result.get('content', []) if b.get('type') == 'text')
    return text.strip().startswith(('✅ 已登录', '已登录')) and not any(s in text for s in ('未登录', '没有登录', '登录失败', '未能确认', 'not logged'))


def search_notes(result):
    notes = {}
    for item in payloads(result):
        if not isinstance(item, dict):
            continue
        for feed in item.get('feeds', []):
            card = feed.get('noteCard') or feed.get('note_card') or {}
            title = card.get('displayTitle') or card.get('display_title') or card.get('title')
            token = feed.get('xsecToken') or feed.get('xsec_token')
            if re.fullmatch(r'[a-fA-F0-9]{24}', str(feed.get('id', ''))) and isinstance(title, str) and title.strip() and isinstance(token, str) and token:
                notes[feed['id']]={'id':feed['id'], 'title':title, 'xsec_token':token}
    if not notes:
        raise RuntimeError('未得到带真实笔记ID的搜索结果；不标记接入成功。')
    return list(notes.values())


def detail_ok(result, feed_id):
    def has_note(value):
        if isinstance(value, dict):
            matching = any(value.get(k) == feed_id for k in ('noteId', 'note_id', 'id'))
            if matching and any(value.get(k) for k in ('desc', 'title', 'displayTitle')):
                return True
            return any(has_note(v) for v in value.values())
        return isinstance(value, list) and any(has_note(v) for v in value)
    return any(has_note(item) for item in payloads(result))


def save_connector(**updates):
    RUNTIME.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=RUNTIME/'xhs-connection.json'
    with exclusive_lock(Path(str(path)+'.lock')):
        record=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
        record.update(updates,checked_at=state_io.now())
        state_io.atomic_write(path,record)


def connect(timeout):
    client = Client(timeout=timeout)
    client.initialize()
    missing = READ_TOOLS - {t['name'] for t in client.tools()}
    if missing:
        raise RuntimeError('服务缺少必要的只读工具：' + ', '.join(sorted(missing)))
    return client


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--keyword', default='Agent 开发 实习 招聘')
    p.add_argument('--timeout', type=int, default=180, help='首次启动浏览器可能需要较长时间')
    p.add_argument('--check-only', action='store_true', help='仅检查现有服务；不安装、不启动、不登录')
    a = p.parse_args()
    if not a.check_only and not sys.stdin.isatty():
        raise SystemExit('请在本机交互终端运行，以便扫码和确认登录；非交互环境可使用 --check-only。')
    os.umask(0o077)
    RUNTIME.mkdir(exist_ok=True)
    server = None
    log = None
    try:
        if not a.check_only:
            if sys.platform!='darwin':
                raise RuntimeError('自动安装和扫码入口适用于 Apple Silicon Mac。可自行启动兼容的本地服务，再用 --check-only 检查。')
            binary = RUNTIME / 'bin/xiaohongshu-mcp-darwin-arm64'
            if not binary.exists():
                print('正在安装固定版本 v2.7.4，下载自项目维护者的 GitHub 发布页。', flush=True)
                subprocess.run([sys.executable, str(ROOT/'scripts/setup_xhs.py')], check=True)
        try:
            client = connect(a.timeout)
        except OSError as exc:
            # A permission denial must never trigger an alternate execution path.
            if a.check_only or isinstance(exc, PermissionError) or getattr(exc, 'errno', None) == 1 or 'Operation not permitted' in str(exc):
                raise
            log = (RUNTIME/'server.log').open('a')
            server = subprocess.Popen(['sh',str(ROOT/'scripts/start_xhs.sh')], stdout=log, stderr=log)
            for _ in range(30):
                if server.poll() is not None:
                    raise RuntimeError('服务启动失败；请检查本机 .runtime/server.log。')
                try:
                    client = connect(a.timeout)
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError('服务启动超时。')
        print('MCP握手和只读工具发现成功；正在检查登录。', flush=True)
        status = client.call('check_login_status', {})
        if not login_ok(status):
            save_connector(status='login_required', blocker='等待本人扫码', tested_search=False)
            if a.check_only:
                raise RuntimeError('服务可达但尚未登录，请去掉 --check-only 后运行。')
            print('即将显示登录二维码。用小红书App扫码，确认后回到终端。', flush=True)
            qr = RUNTIME/'xhs-login.png'
            qr.unlink(missing_ok=True)
            subprocess.run([sys.executable,str(ROOT/'scripts/xhs_mcp.py'),'login','--qr-out',str(qr)],check=True,stdout=subprocess.DEVNULL)
            if not qr.is_file():
                raise RuntimeError('没有取得二维码文件，请重新运行。')
            subprocess.run(['open',str(qr)],check=True)
            input('完成扫码登录后按回车继续；二维码过期可按 Ctrl+C 后重新运行：')
            if not login_ok(client.call('check_login_status', {})):
                raise RuntimeError('未确认登录成功，请重新扫码。')
        print('登录已确认。正在执行真实搜索：' + a.keyword, flush=True)
        notes = search_notes(client.call('search_feeds', {'keyword':a.keyword}))
        note = notes[0]
        detail = client.call('get_feed_detail', {'feed_id':note['id'],'xsec_token':note['xsec_token'],'load_all_comments':False})
        if not detail_ok(detail, note['id']):
            raise RuntimeError('搜索有结果，但笔记详情未通过校验，暂不标记完整接入。')
        public = [{'id':n['id'],'title':n['title'],'url':'https://www.xiaohongshu.com/explore/'+n['id'],'status':'discovery_only'} for n in notes[:8]]
        # Keep source tokens and raw detail only in the package-excluded directory.
        state_io.atomic_write(RUNTIME/'latest-search.json', {'keyword':a.keyword,'notes':notes,'detail':detail})
        result = {'checked_at':state_io.now(),'keyword':a.keyword,'search_count':len(notes),'detail_verified_id':note['id'],'notes':public,'note':'社区线索尚未核验公司、届别与招聘有效性；不是已确认岗位。'}
        discovery=RUNTIME/'xhs-latest-discovery.json'
        state_io.atomic_write(discovery,result)
        save_connector(status='ready',tested_search=True,tested_detail=True,last_attempt_succeeded=True,blocker=None,execution_environment='user_local_terminal',scheduler_mcp_verified=False,discovery_file=str(discovery.relative_to(state_io.WORKSPACE)))
        print('\n接入验收成功：握手、工具发现、登录、搜索、笔记详情均已通过。')
        for n in public[:5]:
            print('- ' + n['title'])
        print(f'搜索线索已写入 {discovery.relative_to(state_io.WORKSPACE)}。定时执行环境仍需验证。',flush=True)
        if server:
            print('请保持本终端开启；Ctrl+C 将停止本次启动的服务。',flush=True)
            server.wait()
            raise RuntimeError('本次启动的服务已经退出。')
    except KeyboardInterrupt:
        print('\n已停止。')
    except Exception as exc:
        detail = search_errors.reason(exc)
        save_connector(status='blocked',blocker=detail,last_attempt_succeeded=False)
        print('接入未完成：' + detail,file=sys.stderr)
        return 2
    finally:
        if server:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill();server.wait()
            save_connector(status='stopped',blocker='本次终端启动的服务已停止；重新运行 connect_xhs.py 可恢复。')
        if log:
            log.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
