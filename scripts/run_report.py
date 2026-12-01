"""Build a comparison of material job changes and platform coverage for each run."""
import datetime as dt
from difflib import SequenceMatcher
import re
import unicodedata

import jobdevelop as core
import job_status

COVERAGE_LABELS={'complete':'已查','partial':'部分覆盖','blocked':'受阻','not_searched':'未查','legacy':'旧记录'}
HEADERS=['类别','岗位 ID','公司或平台','岗位','说明','岗位或平台状态','来源链接','时间']
WIDTHS=[19,21,23,33,68,21,48,22]
CHANGE_ORDER=('新增','JD 变化','门槛变化','截止日期变化','确认下线','恢复在招','确认在招','状态待复核')


def validate_coverage(coverage,platforms):
    if not isinstance(coverage,dict) or set(coverage)!=set(platforms):
        raise ValueError('请分别记录四个平台的搜索或阻塞结果。')
    for value in coverage.values():
        if isinstance(value,str) and value.strip():
            continue
        if (not isinstance(value,dict) or value.get('status') not in ('complete','partial','blocked','not_searched')
                or not isinstance(value.get('summary'),str) or not value['summary'].strip()):
            raise ValueError('平台结果需要 status 和非空 summary。')


def text(value):
    return ' '.join(unicodedata.normalize('NFKC',value or '').split())


def criteria(job):
    requirements=sorted((text(r.get('category')),text(r['requirement'])) for r in job['requirements'])
    eligibility=sorted((text(g.get('field')),g['state'],text(g.get('reason'))) for g in job['eligibility'])
    return requirements,eligibility


def job_row(kind,job,opening,summary,at='',url=''):
    return {'kind':kind,'job_id':job['id'],'company':job['company'],'title':job['title'],
            'summary':summary,'status':job_status.LABELS[opening['status']],
            'url':url or job.get('apply_url',''),'at':at}


def changes_for(previous,updated,keys,as_of):
    changes=[]
    for key in dict.fromkeys(keys):
        job=updated[key]
        old=previous.get(key)
        status=job_status.current(job,as_of)
        at=as_of.isoformat()
        if old is None:
            changes.append(job_row('新增',job,status,'本轮首次保存',at))
            continue
        if text(old['jd'])!=text(job['jd']):
            changes.append(job_row('JD 变化',job,status,'岗位描述已更新',at))
        if criteria(old)!=criteria(job):
            changes.append(job_row('门槛变化',job,status,'岗位要求或资格条件记录有变化',at))
        if old.get('deadline_at')!=job.get('deadline_at'):
            before=old.get('deadline_at') or '未知'
            after=job.get('deadline_at') or '未知'
            changes.append(job_row('截止日期变化',job,status,f'{before} → {after}',at,job.get('deadline_source','')))
        # Compare against the recorded former status so refreshes also expose expiry.
        if old['status']!=status['status']:
            kind={'closed':'确认下线','unverified':'状态待复核',
                  'verified_open':'恢复在招' if old['status']=='closed' else '确认在招'}[status['status']]
            changes.append(job_row(kind,job,status,status['reason'],status['checked_at'] or at,status['url']))
    return sorted(changes,key=lambda row:CHANGE_ORDER.index(row['kind']))


def review_queue(jobs,as_of):
    deadlines=[]
    stale=[]
    today=as_of.astimezone().date()
    for job in jobs.values():
        status=job_status.current(job,as_of)
        if status['stale']:
            stale.append(job_row('在招待复核',job,status,status['reason'],status['checked_at'],status['url']))
        deadline=job.get('deadline_at')
        due=job_status.parse_time(deadline)
        if not due or status['status']=='closed':
            continue
        date_only=len(deadline)==10
        if not date_only and due<as_of:
            continue
        deadline_day=due.date() if date_only else due.astimezone().date()
        if 0<=(deadline_day-today).days<=7:
            deadlines.append((deadline_day,job_row('即将截止',job,status,f'截止日期 {deadline}',deadline,
                                                   job.get('deadline_source',''))))
    return [row for _,row in sorted(deadlines,key=lambda item:item[0])]+stale


def normalized_title(value):
    cleaned=unicodedata.normalize('NFKC',value or '').lower()
    return re.sub(r'[\s\-—_·/()（）【】\[\].,，。:：]+','',cleaned)


def locations_compatible(first,second):
    left=core.location_parts(first)
    right=core.location_parts(second)
    if not left or not right:
        return True
    left_forms={form for opt in left for form in opt}
    right_forms={form for opt in right for form in opt}
    return bool(left_forms & right_forms)


def possible_duplicates(jobs,focus_keys=None):
    focus=set(focus_keys) if focus_keys is not None else None
    items=sorted(jobs.items())
    found=[]
    for idx,(k1,j1) in enumerate(items):
        c1=core.normalize_company(j1.get('company',''))
        t1=normalized_title(j1.get('title',''))
        if not c1 or not t1:
            continue
        for k2,j2 in items[idx+1:]:
            if focus is not None and k1 not in focus and k2 not in focus:
                continue
            if j1.get('status')=='closed' and j2.get('status')=='closed':
                continue
            if not core.companies_match(j1.get('company',''),j2.get('company','')):
                continue
            if not locations_compatible(j1.get('location',''),j2.get('location','')):
                continue
            t2=normalized_title(j2.get('title',''))
            if not t2:
                continue
            similar=(t1==t2 or (min(len(t1),len(t2))>=4 and (t1 in t2 or t2 in t1))
                     or SequenceMatcher(None,t1,t2).ratio()>=0.72)
            if not similar:
                continue
            p1,p2=j1.get('platform',''),j2.get('platform','')
            found.append({
                'job_id':k1,'candidate_id':k2,'company':j1['company'],
                'title':j1['title'],'candidate_title':j2['title'],
                'platforms':[p1,p2],
                'reason':f'与岗位 {k2}（{p2 or "未知平台"} · {j2["title"]}）疑似同岗，核实后可用 same_as 合并',
            })
    return found


def report_for(state,run_id=None,as_of=None):
    if as_of is None:
        as_of=dt.datetime.now(dt.timezone.utc)
    runs=state['runs']
    if run_id is None:
        index=len(runs)-1
    else:
        index=next((i for i,run in enumerate(runs) if run['id']==run_id),-1)
        if index<0:
            raise ValueError('找不到该批次。')
    run=runs[index] if index>=0 else {}
    coverage={}
    for platform,value in run.get('coverage',{}).items():
        details=dict(value) if isinstance(value,dict) else {'status':'legacy','summary':value}
        last_complete=None
        for old in reversed(runs[:index+1]):
            earlier=old.get('coverage',{}).get(platform)
            if isinstance(earlier,dict) and earlier.get('status')=='complete':
                last_complete=old.get('at')
                break
        coverage[platform]=dict(details,last_complete_at=last_complete)
    queue=review_queue(state['opportunities'],as_of) if run_id is None else run.get('review_queue',[])
    dups=possible_duplicates(state['opportunities']) if run_id is None else run.get('possible_duplicates',[])
    return {'run_id':run.get('id'),'at':run.get('at'),'change_tracking':'changes' in run,
            'changes':run.get('changes',[]),'review_queue':queue,'possible_duplicates':dups,
            'coverage':coverage}


def sheet_rows(report):
    at=report['at'] or ''
    rows=[]
    if report['run_id']:
        summary=report['run_id']
        if not report['change_tracking']:
            summary+=' · 旧批次缺少变化记录'
        elif not report['changes']:
            summary+=' · 无新增或实质变化'
        rows.append(['批次','','','',summary,'','',at])
    else:
        rows.append(['批次','','','','完成首次批次保存后会显示本轮变化','','',''])
    items=report['changes']+report['review_queue']
    rows.extend([r['kind'],r['job_id'],r['company'],r['title'],r['summary'],r['status'],r['url'],r['at']]
                for r in items)
    for dup in report.get('possible_duplicates',[]):
        rows.append(['疑似重复',dup['job_id'],dup['company'],dup['title'],dup['reason'],'','',at])
    for platform,details in report['coverage'].items():
        status=details['status']
        summary=details['summary']
        if details['last_complete_at'] and status in ('partial','blocked','not_searched'):
            summary+='\n最近一次完成检索 '+details['last_complete_at']
        rows.append(['待重试' if status in ('partial','blocked','not_searched') else '平台覆盖',
                     '',platform,'',summary,COVERAGE_LABELS[status],'',at])
    return rows
