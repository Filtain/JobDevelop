"""Probe selected job search routes and return source evidence for matching."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, build_opener
import webbrowser

import boss_mcp
from connect_xhs import connect, login_ok, payloads, search_notes
import jobdevelop as core
from runtime_deps import node_command
from search_errors import reason
from shixiseng import NoRedirect,make_request


PLATFORMS={'boss':'BOSS直聘','shixiseng':'实习僧','linkedin':'领英','xhs':'小红书'}
SEARCH_FAILURES=(OSError,RuntimeError,ValueError,subprocess.SubprocessError,KeyError,TypeError)
RESULT_PRIORITY=('details_read','provider_results','list_only','use_connected_mcp','use_web_search',
                 'login_required','login_timeout','unavailable','no_readable_list','no_results')


def attempt(fn,*args):
    try:
        return fn(*args)
    except SEARCH_FAILURES as exc:
        return {'status':'unavailable','reason':reason(exc),'jobs':[]}


def combine(results):
    if len(results)==1:
        return results[0]
    outcomes={result['status'] for result in results}
    status=next((name for name in RESULT_PRIORITY if name in outcomes),'unavailable')
    jobs={}
    for result in results:
        for job in result['jobs']:
            url=job.get('url') if isinstance(job,dict) else None
            key=('url',url) if isinstance(url,str) and url else ('row',json.dumps(job,ensure_ascii=False,sort_keys=True))
            if key not in jobs or (isinstance(job,dict) and job.get('jd') and not jobs[key].get('jd')):
                jobs[key]=job
    return {'status':status,'jobs':list(jobs.values()),'queries':results}


def collect(keywords,fn):
    return combine([dict(attempt(fn,keyword),keyword=keyword) for keyword in keywords])


def format_timestamp(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        seconds = value / 1000.0 if value > 10**11 else float(value)
        try:
            return dt.datetime.fromtimestamp(seconds, tz=dt.timezone.utc).date().isoformat()
        except (OSError, OverflowError, ValueError):
            return None
    return None


def extract_xhs_note(result,feed_id):
    for obj in payloads(result):
        data=obj.get('data') if isinstance(obj,dict) else None
        note=data.get('note') if isinstance(data,dict) else None
        if not isinstance(note,dict) or note.get('noteId')!=feed_id:
            continue
        desc=note.get('desc')
        if isinstance(desc,str) and desc.strip():
            item={'url':'https://www.xiaohongshu.com/explore/'+feed_id,'title':note.get('title',''),
                  'jd':desc,'published_time':note.get('time')}
            published_at=format_timestamp(note.get('time'))
            if published_at:
                item['published_at']=published_at
            user=note.get('user') if isinstance(note.get('user'),dict) else {}
            author_id=user.get('userId') or user.get('user_id')
            nickname=user.get('nickname')
            if isinstance(nickname,str) and nickname.strip():
                item['author']=nickname.strip()
            tags=[t.get('name').strip() for t in (note.get('tagList') or [])
                  if isinstance(t,dict) and isinstance(t.get('name'),str) and t.get('name').strip()]
            if tags:
                item['tags']=tags
            comments=data.get('comments')
            comment_list=comments.get('list') if isinstance(comments,dict) else comments
            if author_id and isinstance(comment_list,list):
                author_comments=[c.get('content').strip() for c in comment_list
                                 if isinstance(c,dict) and isinstance(c.get('content'),str) and c.get('content').strip()
                                 and ((c.get('userInfo') or c.get('user') or {}).get('userId')==author_id
                                      or (c.get('userInfo') or c.get('user') or {}).get('user_id')==author_id)]
                if author_comments:
                    item['author_comments']=author_comments[:3]
            return item
    return None


def xhs(keywords,interactive,limit=8):
    client=connect(40)
    if not login_ok(client.call('check_login_status',{})):
        if not interactive:return {'status':'login_required','jobs':[]}
        result=client.call('get_login_qrcode',{},auth=True)
        image=next((v for v in result.get('content',[]) if v.get('type')=='image'),None)
        if not image:return {'status':'login_required','jobs':[]}
        with tempfile.TemporaryDirectory() as tmp:
            qr=Path(tmp)/'login.png'
            qr.write_bytes(base64.b64decode(image['data']))
            webbrowser.open(qr.as_uri())
            print('请用小红书 App 扫描弹出的二维码。',file=sys.stderr)
            for _ in range(24):
                time.sleep(5)
                if login_ok(client.call('check_login_status',{})):break
            else:return {'status':'login_timeout','jobs':[]}
    def list_for(keyword):
        result=client.call('search_feeds',{'keyword':keyword})
        feeds=[p['feeds'] for p in payloads(result) if isinstance(p,dict) and isinstance(p.get('feeds'),list)]
        if feeds and not any(feeds):
            return {'status':'no_results','jobs':[]}
        notes=search_notes(result)
        return {'status':'list_only','list_count':len(notes),'jobs':[],'notes':notes}

    results=[dict(attempt(list_for,keyword),keyword=keyword) for keyword in keywords]
    queues=[result.pop('notes',[]) for result in results]
    read={}
    for batch in zip_longest(*queues):
        for note in batch:
            if note is None or note['id'] in read or len(read)>=limit:
                continue
            try:
                detail=client.call('get_feed_detail',{'feed_id':note['id'],'xsec_token':note['xsec_token'],
                                                      'load_all_comments':False})
                body=extract_xhs_note(detail,note['id'])
                read[note['id']]=(body,None if body else '详情未返回可核对的笔记 ID 和正文')
            except SEARCH_FAILURES as exc:
                read[note['id']]=(None,reason(exc))
        if len(read)>=limit:
            break
    for result,notes in zip(results,queues):
        details=[read[note['id']] for note in notes if note['id'] in read]
        if not details:
            continue
        result['jobs']=[body for body,_ in details if body]
        errors=[error for _,error in details if error]
        if errors:
            result.update(detail_errors=len(errors),detail_error_reasons=list(dict.fromkeys(errors)))
        if result['jobs']:
            result['status']='details_read'
    return combine(results)


def fallback_query_for(site,keyword,city=None):
    prefix='site:zhipin.com/job_detail/ ' if site=='boss' else 'site:shixiseng.com/intern/ '
    return prefix+(f'{keyword} {city}' if city else keyword)


def browser(site,keyword,profile,interactive,limit=4):
    cmd=node_command('board_search.cjs',site,keyword,profile,'interactive' if interactive else 'unattended',str(limit))
    result=subprocess.run(cmd,stdout=subprocess.PIPE,encoding='utf-8',timeout=340,check=True)
    return json.loads(result.stdout)


def browser_batch(site,keywords,profile,interactive,limit=4,city=None):
    if len(keywords)==1 and not city:
        outcome=attempt(browser,site,keywords[0],profile,interactive,limit)
        outcome.setdefault('fallback_query',fallback_query_for(site,keywords[0],city))
        return dict(outcome,keyword=keywords[0])
    cmd=node_command('board_search.cjs','--batch',site,json.dumps(keywords,ensure_ascii=False),
                     profile,'interactive' if interactive else 'unattended',str(limit),city or '')
    try:
        result=subprocess.run(cmd,stdout=subprocess.PIPE,encoding='utf-8',timeout=360,check=True)
        parsed=json.loads(result.stdout)
    except SEARCH_FAILURES as exc:
        err=reason(exc)
        return combine([{'status':'unavailable','reason':err,'jobs':[],'keyword':kw,
                         'fallback_query':fallback_query_for(site,kw,city)} for kw in keywords])
    if isinstance(parsed,dict) and isinstance(parsed.get('queries'),list):
        queries=[dict(item,fallback_query=item.get('fallback_query') or fallback_query_for(site,item.get('keyword',''),city))
                 for item in parsed['queries']]
        return combine(queries)
    err=parsed.get('reason','浏览器检索不可用') if isinstance(parsed,dict) else '浏览器检索响应格式异常'
    status=parsed.get('status','unavailable') if isinstance(parsed,dict) else 'unavailable'
    return combine([{'status':status,'reason':err,'jobs':[],'keyword':kw,
                     'fallback_query':fallback_query_for(site,kw,city)} for kw in keywords])


def merchant(keyword,appid,secret,limit=4):
    def call(kind,value):
        req=make_request(kind,value,limit,appid,secret,str(int(time.time())))
        with build_opener(NoRedirect()).open(req,timeout=18) as res:data=json.load(res)
        if not isinstance(data,dict):
            raise ValueError('实习僧响应格式异常')
        code=data.get('code')
        if code!=100:
            raise ValueError('实习僧平台业务码 '+str(code) if type(code) is int else '实习僧业务响应异常')
        return data['msg']
    result=call('search',keyword)
    if not isinstance(result,list):raise ValueError('实习僧响应格式异常')
    jobs=[]
    errors=[]
    for row in result[:limit]:
        uid=(row.get('uuid') or row.get('intern_id')) if isinstance(row,dict) else None
        if uid:
            try:
                detail=call('detail',uid)
                if not isinstance(detail,dict):
                    raise ValueError('实习僧单岗详情格式异常')
                jobs.append(detail)
            except SEARCH_FAILURES as exc:
                errors.append(reason(exc))
    outcome={'status':('details_read' if jobs else 'list_only') if result else 'no_results','jobs':jobs}
    if errors:
        outcome.update(detail_errors=len(errors),detail_error_reasons=list(dict.fromkeys(errors)))
    return outcome


def linkedin(keyword,limit=4):
    token=os.getenv('FANTASTIC_JOBS_API_KEY')
    if not token:
        return {'status':'use_web_search','query':'site:linkedin.com/jobs/view/ '+keyword,
                'alternate_query':'site:cn.linkedin.com/jobs/view/ '+keyword,'jobs':[]}
    query=urlencode({'source':'linkedin','title':keyword,'time_frame':'7d','limit':limit,'exclude_recruiter_fields':'true'})
    req=Request('https://data.fantastic.jobs/v1/active-jb?'+query,headers={'Authorization':'Bearer '+token})
    with build_opener(NoRedirect()).open(req,timeout=25) as res:data=json.load(res)
    rows=data.get('data') if isinstance(data,dict) else data
    if not isinstance(rows,list):raise ValueError('第三方领英数据源格式异常')
    return {'status':'provider_results' if rows else 'no_results','jobs':rows[:limit]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--keyword',action='append',default=[],help='通用中文检索词，可重传')
    p.add_argument('--english',action='append',default=[],help='领英检索词，可重传')
    p.add_argument('--board-keyword',action='append',default=[],help='BOSS 和实习僧专用岗位词，可重传')
    p.add_argument('--city',default='',help='可选城市筛选（如 上海、北京），用于 BOSS 与实习僧浏览器检索及公开检索词')
    p.add_argument('--platforms',default=','.join(PLATFORMS),help='逗号分隔的 boss,shixiseng,linkedin,xhs')
    p.add_argument('--xhs-limit',type=int,choices=range(1,9),default=8,metavar='1..8',help='小红书所有关键词合计最多读取的笔记数')
    p.add_argument('--board-limit',type=int,choices=range(1,21),default=4,metavar='1..20',help='其余平台每个关键词的结果上限')
    p.add_argument('--profile',default='default')
    p.add_argument('--interactive',action='store_true')
    p.add_argument('--boss-source',choices=('mcp','browser'),default='mcp',
                   help='显式选择 browser 才为 BOSS 启动 Playwright')
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    os.umask(0o077)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',a.profile):
        p.error('档案名只支持字母、数字、下划线、短横线。')

    selected=list(dict.fromkeys(site.strip().lower() for site in a.platforms.split(',')))
    if any(site not in PLATFORMS for site in selected):
        p.error('--platforms 可选 boss,shixiseng,linkedin,xhs')
    keywords=list(dict.fromkeys(word.strip() for word in a.keyword if word.strip()))
    board=list(dict.fromkeys(word.strip() for word in a.board_keyword if word.strip())) or keywords
    english=list(dict.fromkeys(word.strip() for word in a.english if word.strip()))
    if {'boss','shixiseng'}.intersection(selected) and not board:
        p.error('BOSS 和实习僧需要 --keyword 或 --board-keyword。')
    if 'xhs' in selected and not 1<=len(keywords)<=4:
        p.error('小红书需要 1 至 4 个 --keyword。')
    if 'linkedin' in selected and not english:
        p.error('领英需要 --english。')

    aid=os.getenv('SHIXISENG_APP_ID')
    secret=os.getenv('SHIXISENG_APP_SECRET')
    limit=a.board_limit
    city=a.city.strip() or None

    def run_boss():
        if a.boss_source=='browser':
            return browser_batch('boss',board,a.profile,a.interactive,limit,city=city)
        return collect(board,lambda keyword:boss_mcp.search(keyword,limit))

    def run_shixiseng():
        if aid and secret:
            def call_merchant(keyword):
                out=attempt(merchant,keyword,aid,secret,limit)
                out.setdefault('fallback_query',fallback_query_for('shixiseng',keyword,city))
                return out
            return collect(board,call_merchant)
        return browser_batch('shixiseng',board,a.profile,a.interactive,limit,city=city)

    ops={'boss':run_boss,
         'shixiseng':run_shixiseng,
         'linkedin':lambda:collect(english,lambda keyword:linkedin(keyword,limit)),
         'xhs':lambda:xhs(keywords,a.interactive,a.xhs_limit)}
    with ThreadPoolExecutor(max_workers=len(selected)) as pool:
        results=pool.map(attempt,(ops[site] for site in selected))
        coverage={PLATFORMS[site]:result for site,result in zip(selected,results)}
    core.atomic_write(a.out,coverage)
    print(json.dumps({k:{'status':v['status'],'count':len(v['jobs'])} for k,v in coverage.items()},ensure_ascii=False))


if __name__=='__main__':main()
