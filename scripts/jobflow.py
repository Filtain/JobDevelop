"""Local project storage, intake, matching, workbook export and optional application mail."""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import webbrowser
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import apply_mail
from file_lock import exclusive_lock
import jobdevelop as core
import job_status
import resume_intake
import release
import run_report
import workbook_links
from runtime_deps import doctor, node_command

PLATFORMS = ('BOSS直聘','实习僧','领英','小红书')
COLUMNS = ['公司名称','岗位名称','位置','排序分','匹配度','岗位状态','截止日期','投递状态','用户决定','求职链接','投递邮箱','项目匹配依据','缺口与待核实条件','来源平台','发布日期','最近查看日期','岗位 JD','岗位要求','状态依据','状态来源','状态核实日期','截止来源','邮箱来源','岗位 ID']
WIDTHS = [22,30,16,10,10,14,14,16,12,44,28,52,46,14,14,14,64,56,44,44,14,44,40,20]
LINK_COLUMNS = (9,19,21,22)
DECISIONS = {'interested':'感兴趣','skip':'跳过','reject':'不考虑','applied':'已投递'}
TARGET_REFRESH_REASON = '求职意向已更新，需按新目标重新匹配'
PROFILE_NAME = re.compile(r'[A-Za-z0-9_-]{1,64}')


@contextmanager
def lock(folder):
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    with exclusive_lock(folder/'state.lock'):
        yield


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def init(folder,source,reuse):
    if (folder/'state.json').exists():
        raise ValueError('此档案已存在。可以继续使用，也可用 --profile 指定新档案。')
    if reuse:
        if not core.DEFAULT_STATE.exists():
            raise ValueError('此安装没有历史档案，请先提供简历。')
        old=read(core.DEFAULT_STATE)
        state={'resume':old['resume'],'taste':old['taste'],'feedback':old['feedback'],
               'targets':{'companies':old['taste']['company_scope'],'roles':old['taste']['search_families']},
               'confirmed':True,'opportunities':{},'runs':[],'revision':1}
    else:
        source=source.expanduser().resolve(strict=True)
        pages=resume_intake.extract(source)
        evidence=resume_intake.propose(pages)
        attachment=folder/('resume-'+resume_intake.digest(source)[:12]+source.suffix.lower())
        shutil.copyfile(source,attachment)
        core.atomic_write(folder/'pages.json',pages)
        core.atomic_write(folder/'projects.json',evidence)
        state={'resume':{'filename':source.name,'attachment':attachment.name,'sha256':resume_intake.digest(attachment),'evidence':evidence},
               'taste':{'seed_feature_weights':{},'hard_constraints':[],'confirmed_preferences':[]},'feedback':[],
               'targets':{},'confirmed':False,'opportunities':{},'runs':[],'revision':1}
    core.atomic_write(folder/'state.json',state)


def prepare(job,state):
    j=copy.deepcopy(job)
    target = j.get('target_fit',{})
    if target.get('status') not in ('match','uncertain','mismatch') or not target.get('reason'):
        raise ValueError('请根据本人的公司和岗位意向填写 target_fit 及理由。')
    if j.get('platform') not in (*PLATFORMS,'公司官网','用户提供'):
        raise ValueError('缺少来源平台。')
    if not isinstance(j.get('jd'),str) or not j['jd'].strip():
        raise ValueError('请保存实际岗位描述或标明“据正文整理”的 JD。')
    if not j.get('eligibility'):
        raise ValueError('请核对学历、届别及出勤等硬条件，未知项标待核实。')
    for src in j['sources']:
        src['url']=core.canonical_url(src['url'])
    link=core.canonical_url(j['apply_url'])
    if link not in {s['url'] for s in j['sources']}:
        raise ValueError('求职链接须对应已记录的来源。')
    j['apply_url']=link
    if j.get('application_contact'):
        j['application_contact']['url']=core.canonical_url(j['application_contact']['url'])
    if j.get('deadline_at'):
        if not job_status.parse_time(j['deadline_at']):
            raise ValueError('截止日期需要 ISO 日期或时间。')
        source=core.canonical_url(j.get('deadline_source') or link)
        if not any(s['url']==source and s.get('content_verified') for s in j['sources']):
            raise ValueError('截止日期须对应已读岗位来源。')
        j['deadline_source']=source
    elif 'deadline_at' in j:
        j.pop('deadline_source',None)
    apply_mail.contact(j)
    core.validate_job(j,state)
    # Different positions may share a careers page or a single recruitment post.
    if not j.get('official_job_id'):
        j['official_job_id']=link+'#'+j['title'].strip()+'|'+j['location'].strip()
    return j


def save_job(state, incoming, *, as_of=None):
    j=prepare(incoming,state)
    previous=state['opportunities']
    key=incoming.get('same_as')
    if key is not None and key not in previous:
        raise ValueError('跨平台合并必须引用已保存的岗位 ID。')
    # A platform's single-job URL survives changes to displayed company, title or city.
    url=urlsplit(j['apply_url'])
    unique=any((url.hostname==domain or (url.hostname or '').endswith('.'+domain))
               and re.fullmatch(pattern,url.path) for domain,pattern in (
                   ('shixiseng.com',r'/intern/inn_[\w-]+'),
                   ('linkedin.com',r'/jobs/view/(?:[^/]+-)?\d+'),
                   ('zhipin.com',r'/job_detail/[\w~-]+\.html')))
    if key is None and unique:
        key=next((k for k,old in previous.items() if j['apply_url'] in
                  {s['url'] for s in old['sources']}),None)
    if key is None:
        candidate=core.opportunity_id(j)
        if candidate in previous:key=candidate
    if key:
        old=previous[key]
        j['sources']=job_status.merge_sources(old,j)
        old_contact=old.get('application_contact')
        if old_contact and not j.get('application_contact') and not any(
                core.canonical_url(s['url'])==old_contact['url'] and s.get('content_verified')
                for s in incoming['sources']):
            j['application_contact']=old_contact
        if not j.get('published_at') and old.get('published_at'):
            j['published_at']=old['published_at']
        if 'deadline_at' not in j and old.get('deadline_at'):
            j.update(deadline_at=old['deadline_at'],deadline_source=old.get('deadline_source',''))
    else:
        j['sources']=job_status.sources_with_observations(j)
    j['status']=job_status.current(j,as_of)['status']
    return core.upsert(state,j,existing_key=key)


def target_status(target):
    if target['status']=='mismatch' and target['reason']==TARGET_REFRESH_REASON:
        return 'uncertain'  # Older versions stored this generated status as a mismatch.
    return target['status']


def match_and_rows(state,folder,as_of=None):
    groups={'岗位清单':[],'暂不匹配':[]}
    applications=apply_mail.application_statuses(folder)
    jobs=[]
    for key,job in state['opportunities'].items():
        score=core.rank_job(state,job,as_of=as_of)
        target=job['target_fit']
        status=target_status(target)
        if status=='mismatch':
            score['blocked'].append(target['reason'])
        elif status=='uncertain':
            score['pending'].append(target['reason'])
        if key in applications:
            score['blocked'].append('含邮件投递记录，请先核对')
        jobs.append((score['rank_score'],key,job,score))
    for _,key,j,score in sorted(jobs,key=lambda t:(-t[0],t[1])):
        reqs=j['requirements']
        evidence=[' / '.join(r['evidence_ids'])+' '+r['rationale'] for r in reqs if r['support']!='missing']
        opening=score['opening']
        gaps=score['blocked']+score['pending']+[r['requirement'] for r in reqs if r['support']=='missing']
        if opening['stale']:
            gaps.append(opening['reason'])
        emails=j.get('application_contact') or {}
        decision=score['decision']
        app_status={'sent':'邮件服务器已接受','pending':'待核对','uncertain':'发送结果待核对'}.get(
            applications.get(key),'已投递（手动）' if decision=='applied' else '未投递')
        group='暂不匹配' if score['blocked'] or not evidence else '岗位清单'
        latest=max(j['sources'],key=lambda s:job_status.parse_time(s['checked_at']) or job_status.EARLIEST)
        groups[group].append([
             j['company'],j['title'],j['location'],score['rank_score'],score['fit_score'],
             job_status.LABELS[opening['status']],j.get('deadline_at') or '',app_status,DECISIONS.get(decision,''),
             j['apply_url'],emails.get('email',''),'\n'.join(evidence),'\n'.join(dict.fromkeys(gaps)),
             j['platform'],j.get('published_at') or '',latest['checked_at'][:10],
             j['jd'],'\n'.join(r['requirement'] for r in reqs),
             '\n'.join(filter(None,(opening['reason'],opening['quote']))),opening['url'],opening['checked_at'][:10],
             j.get('deadline_source') or '',emails.get('url',''),key])
    return groups


def export(folder,state,path,preview=None):
    as_of=dt.datetime.now(dt.timezone.utc)
    groups=match_and_rows(state,folder,as_of)
    report=run_report.report_for(state,as_of=as_of)
    dashboard={'headers':run_report.HEADERS,'widths':run_report.WIDTHS,
               'rows':run_report.sheet_rows(report),'link_columns':[6]}
    sheets={'本轮变化':dashboard}
    sheets.update({name:{'headers':COLUMNS,'widths':WIDTHS,'rows':rows,'link_columns':LINK_COLUMNS}
                   for name,rows in groups.items()})
    payload={'sheets':sheets}
    path=path.expanduser().resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        target=Path(tmp)/'jobs.xlsx'
        if preview is None:
            try:
                from jobs_workbook import write_workbook
                write_workbook(target,payload)
            except ImportError:
                export_with_node(target,payload)
        else:
            export_with_node(target,payload,preview)
        os.replace(target,path)
    return {'file':str(path),'counts':{k:len(v) for k,v in groups.items()},
            'run_id':report['run_id'],'changes':len(report['changes'])}


def export_with_node(target,payload,preview=None):
    cmd=node_command('jobs_workbook.cjs',str(target))
    if preview is not None:
        cmd.append(str(preview))
    try:
        subprocess.run(cmd,input=json.dumps(payload,ensure_ascii=False),encoding='utf-8',
                       capture_output=True,check=True)
        workbook_links.add_links(target,payload['sheets'])
    except (OSError, ImportError, subprocess.CalledProcessError) as exc:
        if preview is not None:
            hint='表格预览需要 Node、@oai/artifact-tool 和 lxml。可省略 --preview 仅导出 Excel。'
        else:
            hint='导出需要 openpyxl，或 Node、@oai/artifact-tool 和 lxml。运行 doctor 检查环境。'
        details=exc.stderr.strip() if isinstance(exc,subprocess.CalledProcessError) else str(exc)
        raise ValueError(f'{hint} {details}') from exc


def list_profiles(root):
    profiles=[]
    for path in sorted(root.glob('*/state.json')):
        if not PROFILE_NAME.fullmatch(path.parent.name):
            continue
        record={'profile':path.parent.name}
        try:
            state=read(path)
            runs=state['runs']
            record.update(confirmed=state['confirmed'],targets_configured=bool(state['targets']),
                          jobs=len(state['opportunities']),last_run=runs[-1].get('at',runs[-1].get('recorded_at')) if runs else None)
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            record['error']='无法读取档案状态'
        profiles.append(record)
    return profiles


def collect_job_errors(job,state,prefix=''):
    errors=[]
    def add(field,message):
        path=f'{prefix}.{field}' if prefix and field else (prefix or field)
        errors.append({'path':path,'message':message})

    if not isinstance(job,dict):
        add('','岗位条目必须为 JSON 对象。')
        return errors
    j=copy.deepcopy(job)
    target=j.get('target_fit')
    if not isinstance(target,dict) or target.get('status') not in ('match','uncertain','mismatch') or not target.get('reason'):
        add('target_fit','请根据本人的公司和岗位意向填写 target_fit 及理由。')
    if j.get('platform') not in (*PLATFORMS,'公司官网','用户提供'):
        add('platform','缺少来源平台。')
    if not isinstance(j.get('jd'),str) or not j['jd'].strip():
        add('jd','请保存实际岗位描述或标明“据正文整理”的 JD。')
    if not isinstance(j.get('eligibility'),list) or not j.get('eligibility'):
        add('eligibility','请核对学历、届别及出勤等硬条件，未知项标待核实。')
    if j.get('same_as') is not None and j.get('same_as') not in state['opportunities']:
        add('same_as','跨平台合并必须引用已保存的岗位 ID。')
    source_urls=set()
    sources=j.get('sources')
    if isinstance(sources,list):
        for idx,src in enumerate(sources):
            if isinstance(src,dict) and isinstance(src.get('url'),str):
                try:
                    src['url']=core.canonical_url(src['url'])
                    source_urls.add(src['url'])
                except ValueError:
                    pass
    link=None
    if not isinstance(j.get('apply_url'),str) or not j['apply_url'].strip():
        add('apply_url','缺少求职链接。')
    else:
        try:
            link=core.canonical_url(j['apply_url'])
            if source_urls and link not in source_urls:
                add('apply_url','求职链接须对应已记录的来源。')
            j['apply_url']=link
        except ValueError as exc:
            add('apply_url',str(exc))
    contact=j.get('application_contact')
    if contact:
        if not isinstance(contact,dict):
            add('application_contact','投递邮箱信息格式无效。')
        else:
            if isinstance(contact.get('url'),str):
                try:
                    contact['url']=core.canonical_url(contact['url'])
                except ValueError as exc:
                    add('application_contact.url',str(exc))
            if isinstance(sources,list):
                try:
                    apply_mail.contact(j)
                except ValueError as exc:
                    add('application_contact',str(exc))
    if j.get('deadline_at'):
        if not job_status.parse_time(j['deadline_at']):
            add('deadline_at','截止日期需要 ISO 日期或时间。')
        else:
            raw_source=j.get('deadline_source') or link or ''
            try:
                d_source=core.canonical_url(raw_source)
                if isinstance(sources,list) and not any(
                        isinstance(s,dict) and s.get('url')==d_source and s.get('content_verified') for s in sources):
                    add('deadline_source','截止日期须对应已读岗位来源。')
            except ValueError as exc:
                add('deadline_source',str(exc))
    errors.extend(core.collect_job_validation_errors(j,state,prefix))
    # Deduplicate identical path+message pairs while preserving order.
    seen=set()
    unique=[]
    for item in errors:
        sig=(item['path'],item['message'])
        if sig not in seen:
            seen.add(sig)
            unique.append(item)
    return unique


def format_batch_errors(errors):
    lines=[f'批次校验未通过（共 {len(errors)} 处错误）：']
    for item in errors:
        prefix=f"{item['path']}: " if item['path'] else ''
        lines.append(f"- {prefix}{item['message']}")
    return '\n'.join(lines)


def validate_batch(state,batch,*,simulate=False):
    errors=[]
    if not isinstance(batch,dict):
        return {'valid':False,'run_id':None,'job_count':0,
                'errors':[{'path':'','message':'批次文件必须为 JSON 对象。'}]}
    run_id=batch.get('run_id')
    if not isinstance(run_id,str) or not run_id.strip():
        errors.append({'path':'run_id','message':'缺少运行编号。'})
    else:
        fingerprint=hashlib.sha256(json.dumps(batch,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        prev=next((run for run in state['runs'] if run['id']==run_id),None)
        if prev:
            legacy=hashlib.sha256(core.dump(batch).encode()).hexdigest()
            if prev.get('fingerprint') not in (fingerprint,legacy):
                return {'valid':False,'run_id':run_id,'job_count':len(batch.get('jobs',[])) if isinstance(batch.get('jobs'),list) else 0,
                        'errors':[{'path':'run_id','message':'此运行编号已经保存了不同内容。'}]}
            return {'valid':True,'idempotent_retry':True,'run_id':run_id,
                    'job_count':len(prev['jobs']),'errors':[],'possible_duplicates':[]}
    if 'coverage' not in batch:
        errors.append({'path':'coverage','message':'请分别记录四个平台的搜索或阻塞结果。'})
    else:
        try:
            run_report.validate_coverage(batch['coverage'],PLATFORMS)
        except ValueError as exc:
            errors.append({'path':'coverage','message':str(exc)})
    jobs=batch.get('jobs')
    if not isinstance(jobs,list):
        errors.append({'path':'jobs','message':'jobs 必须为数组。'})
    else:
        for idx,job in enumerate(jobs):
            errors.extend(collect_job_errors(job,state,f'jobs[{idx}]'))
    result={'valid':not errors,'run_id':run_id if isinstance(run_id,str) else None,
            'job_count':len(jobs) if isinstance(jobs,list) else 0,'errors':errors}
    if simulate and not errors:
        sandbox=copy.deepcopy(state)
        as_of=dt.datetime.now(dt.timezone.utc)
        previous=dict(sandbox['opportunities'])
        saved=[save_job(sandbox,j,as_of=as_of) for j in jobs]
        result['changes']=run_report.changes_for(previous,sandbox['opportunities'],saved,as_of)
        result['possible_duplicates']=run_report.possible_duplicates(sandbox['opportunities'],saved)
    return result


def save_batch(state,batch):
    if not isinstance(batch,dict):
        raise ValueError('批次文件必须为 JSON 对象。')
    run_id=batch.get('run_id')
    if not isinstance(run_id,str) or not run_id.strip():
        raise ValueError('缺少运行编号。')
    # Canonicalize key ordering so equivalent JSON survives formatter changes.
    fingerprint=hashlib.sha256(json.dumps(batch,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    prev=next((run for run in state['runs'] if run['id']==run_id),None)
    if prev:
        legacy=hashlib.sha256(core.dump(batch).encode()).hexdigest()
        if prev.get('fingerprint') not in (fingerprint,legacy):
            raise ValueError('此运行编号已经保存了不同内容。')
        return prev['jobs'],False
    check=validate_batch(state,batch,simulate=False)
    if not check['valid']:
        raise ValueError(format_batch_errors(check['errors']))
    coverage=batch['coverage']
    as_of=dt.datetime.now(dt.timezone.utc)
    previous=dict(state['opportunities'])
    saved=[save_job(state,j,as_of=as_of) for j in batch['jobs']]
    changes=run_report.changes_for(previous,state['opportunities'],saved,as_of)
    queue=run_report.review_queue(state['opportunities'],as_of)
    dups=run_report.possible_duplicates(state['opportunities'],saved)
    state['runs'].append({'id':run_id,'coverage':coverage,'jobs':saved,'at':as_of.isoformat(),
                          'fingerprint':fingerprint,'changes':changes,'review_queue':queue,
                          'possible_duplicates':dups})
    return saved,True


def record_feedback(state,events):
    if isinstance(events,dict):
        events=[events]
    if not isinstance(events,list) or not events or not all(isinstance(event,dict) for event in events):
        raise ValueError('反馈文件需要一个事件或非空事件列表。')
    previous=len(state['feedback'])
    ids=[core.feedback(state,event) for event in events]
    return {'saved':ids},len(state['feedback'])!=previous


PII_PATTERNS=(
    ('email',re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}'),'[邮箱已脱敏]'),
    ('phone',re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)'),'[手机号已脱敏]'),
    ('id_card',re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)'),'[证件号已脱敏]'),
)


def redact_text(value):
    count=0
    for _,pattern,replacement in PII_PATTERNS:
        value,replaced=pattern.subn(replacement,value)
        count+=replaced
    return value,count


def redact_value(value):
    if isinstance(value,str):
        return redact_text(value)
    if isinstance(value,list):
        items,total=[],0
        for item in value:
            cleaned,n=redact_value(item)
            items.append(cleaned);total+=n
        return items,total
    if isinstance(value,dict):
        out,total={},0
        for k,v in value.items():
            cleaned,n=redact_value(v)
            out[k]=cleaned;total+=n
        return out,total
    return value,0


def scan_pii(value,prefix=''):
    findings=[]
    if isinstance(value,str):
        for kind,pattern,_ in PII_PATTERNS:
            matches=pattern.findall(value)
            if matches:
                findings.append({'field':prefix,'type':kind,'count':len(matches)})
    elif isinstance(value,list):
        for idx,item in enumerate(value):
            findings.extend(scan_pii(item,f'{prefix}[{idx}]'))
    elif isinstance(value,dict):
        for k,v in value.items():
            path=f'{prefix}.{k}' if prefix else k
            findings.extend(scan_pii(v,path))
    return findings


def handoff_context(profile,state,folder,*,redact=False):
    if not state['confirmed'] or not state['targets']:
        raise ValueError('请先确认项目和求职意向，再导出用于接续的上下文。')
    mail_statuses=apply_mail.application_statuses(folder)
    jobs=[]
    for key,job in state['opportunities'].items():
        score=core.rank_job(state,job)
        link=urlsplit(core.canonical_url(job['apply_url']))
        jobs.append({'id':key,'company':job['company'],'title':job['title'],'location':job['location'],
                     'url':urlunsplit((link.scheme,link.netloc,link.path,'','')),
                     'status':score['source_status'],'decision':score['decision'],
                     'mail_status':mail_statuses.get(key)})
    evidence_fields=('id','section','page','facts','tags','limits')
    evidence=[{key:item[key] for key in evidence_fields if key in item} for item in state['resume']['evidence']]
    targets=copy.deepcopy(state['targets'])
    if redact:
        evidence,_=redact_value(evidence)
        targets,_=redact_value(targets)
    return {'profile':profile,'revision':state['revision'],'projects':evidence,
            'targets':targets,'known_jobs':jobs}


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',default='default')
    sub=parser.add_subparsers(dest='op',required=True)
    i=sub.add_parser('init');g=i.add_mutually_exclusive_group(required=True)
    g.add_argument('--resume',type=Path);g.add_argument('--existing',action='store_true')
    c=sub.add_parser('confirm');c.add_argument('projects',type=Path)
    t=sub.add_parser('targets');t.add_argument('--companies',required=True);t.add_argument('--roles',required=True)
    s=sub.add_parser('save');s.add_argument('batch',type=Path)
    s.add_argument('--dry-run',action='store_true',help='仅校验批次并一次性返回全部错误与变化预览，不写入档案')
    e=sub.add_parser('export');e.add_argument('--out',type=Path);e.add_argument('--preview',type=Path)
    m=sub.add_parser('mail');m.add_argument('job_id');m.add_argument('--attachment',type=Path);m.add_argument('--subject',required=True);m.add_argument('--body-file',type=Path,required=True)
    sub.add_parser('login-linkedin').add_argument('url')
    sub.add_parser('show')
    ec=sub.add_parser('export-context',help='生成可选发给其他助手的项目与岗位上下文')
    ec.add_argument('--out',type=Path,required=True)
    ec.add_argument('--redact',action='store_true',help='对项目事实和意向文本中的邮箱、手机号、证件号自动打码')
    sub.add_parser('run-report',help='查看最近或指定批次的变化及覆盖').add_argument('--run-id')
    sub.add_parser('version',help='显示工作区或已安装技能的版本和摘要')
    sub.add_parser('doctor',help='检查本机依赖和可用查询路径')
    sub.add_parser('profiles',help='列出工作区已有档案')
    sub.add_parser('feedback',help='保存或撤回用户明确表达的反馈').add_argument('event_file',type=Path)
    d=sub.add_parser('decide',help='记录用户对某个岗位的决定')
    d.add_argument('job_id')
    d.add_argument('decision',choices=DECISIONS)
    d.add_argument('--quote',required=True)
    d.add_argument('--source-ref',required=True)
    args=parser.parse_args()
    if args.op=='login-linkedin':
        url=urlsplit(args.url)
        if url.scheme!='https' or url.hostname not in ('www.linkedin.com','cn.linkedin.com','linkedin.com') or not url.path.startswith('/jobs/view/'):
            parser.error('请提供领英官方单岗 HTTPS 链接。')
        if not webbrowser.open(args.url):
            raise ValueError('未能打开系统浏览器。')
        return
    if args.op=='version':
        manifest=release.verified_manifest(release.ROOT)
        print(core.dump({'version':manifest['version'],'sha256':manifest['sha256'],
                         'location':str(release.ROOT)}));return
    profiles_root=core.WORKSPACE/'.runtime'/'profiles'
    if args.op=='profiles':
        print(core.dump(list_profiles(profiles_root)));return
    if args.op=='doctor':
        print(core.dump(doctor()));return
    if not PROFILE_NAME.fullmatch(args.profile):
        parser.error('档案名只支持字母、数字、下划线、短横线。')
    folder=profiles_root/args.profile
    with lock(folder):
        dest=folder/'state.json'
        if args.op=='init':
            init(folder,args.resume,args.existing);print(folder);return
        if not dest.exists():
            parser.error('请先运行 init 导入简历。')
        state=read(dest)
        if args.op=='show':
            print(core.dump({'resume':state['resume'],'confirmed':state['confirmed'],'targets':state['targets'],
                             'jobs':[(i,j['company'],j['title']) for i,j in state['opportunities'].items()],
                             'feedback':state['feedback']}));return
        result=None
        changed=True
        if args.op=='confirm':
            evidence=read(args.projects)
            resume_intake.validate_evidence(evidence,read(folder/'pages.json'))
            if state['opportunities'] and evidence!=state['resume']['evidence']:
                raise ValueError('已有岗位关联该版简历，请以新档案重新匹配。')
            state['resume']['evidence']=evidence
            state['confirmed']=True
        elif args.op=='targets':
            if not state['confirmed'] or not args.companies.strip() or not args.roles.strip():
                raise ValueError('请先确认简历项目，再填写公司及岗位类型；没有公司偏好可填“不限”。')
            updated={'companies':args.companies,'roles':args.roles}
            changed=updated!=state['targets']
            if changed:
                for j in state['opportunities'].values():
                    j['target_fit']={'status':'uncertain','reason':TARGET_REFRESH_REASON}
            state['targets']=updated
        elif args.op=='save':
            if not state['confirmed'] or not state['targets']:
                raise ValueError('请先完成简历及意向确认。')
            batch_data=read(args.batch)
            if args.dry_run:
                report=validate_batch(state,batch_data,simulate=True)
                print(core.dump(report))
                if not report['valid']:
                    raise SystemExit(1)
                return
            result,changed=save_batch(state,batch_data)
            if changed and state['runs'] and state['runs'][-1].get('possible_duplicates'):
                dups=state['runs'][-1]['possible_duplicates']
                print(f'提示：检测到 {len(dups)} 组疑似跨平台重复岗位，可运行 run-report 查看并用 same_as 合并。',file=sys.stderr)
        elif args.op in ('feedback','decide'):
            events=read(args.event_file) if args.op=='feedback' else {
                'type':'decision','job_id':args.job_id,'decision':args.decision,
                'quote':args.quote,'source_ref':args.source_ref}
            result,changed=record_feedback(state,events)
        elif args.op=='export-context':
            artifact=args.out.expanduser().resolve()
            if artifact.exists():
                raise ValueError('上下文输出路径已存在，请为本版选择新文件。')
            context=handoff_context(args.profile,state,folder,redact=args.redact)
            warnings=scan_pii({'projects':context['projects'],'targets':context['targets']})
            core.atomic_write(artifact,context)
            summary={'file':str(artifact),'profile':args.profile,'revision':state['revision'],'redacted':args.redact}
            if warnings:
                summary['pii_warnings']=warnings
                print(f'提示：接续文本中检测到 {len(warnings)} 处疑似联系方式/敏感信息，可加 --redact 自动脱敏或手工检查后再分享。',file=sys.stderr)
            print(core.dump(summary));return
        elif args.op=='run-report':
            print(core.dump(run_report.report_for(state,args.run_id)));return
        elif args.op=='export':
            default=core.WORKSPACE/'outputs'/f'{args.profile}-岗位清单.xlsx'
            print(core.dump(export(folder,state,args.out or default,args.preview)));return
        elif args.op=='mail':
            j=state['opportunities'][args.job_id]
            fit=core.rank_job(state,j)
            if target_status(j['target_fit'])=='mismatch' or fit['blocked'] or not any(r['support']!='missing' for r in j['requirements']):
                raise ValueError('岗位已关闭、硬条件不符、已跳过、已拒绝、已投递或缺少项目支持。')
            attachment=args.attachment
            if not attachment:
                if 'attachment' not in state['resume']:
                    raise ValueError('现有项目档案没有附件。请用 --attachment 选择原简历。')
                attachment=folder/state['resume']['attachment']
                if resume_intake.digest(attachment)!=state['resume']['sha256']:
                    raise ValueError('简历版本发生变化，请重新选择。')
            if attachment.suffix.lower() not in ('.pdf','.doc','.docx','.txt','.md'):
                raise ValueError('请选择简历文件。')
            apply_mail.send_interactive(folder,j,args.job_id,attachment,args.subject,args.body_file.read_text(encoding='utf-8-sig'),
                                        None if args.attachment else state['resume']['filename'])
            return
        if changed:
            state['revision']+=1
            core.atomic_write(dest,state)
        if result is not None:
            print(core.dump(result))


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,OSError,ImportError,subprocess.CalledProcessError) as exc:
        raise SystemExit('求职工作流：'+str(exc))
