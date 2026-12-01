#!/usr/bin/env python3
"""State, evidence matching and explicit-feedback learning for the scheduled agent.

Python standard library only. The scheduled assistant performs retrieval and
semantic analysis; this script validates and persists its structured output.
"""
import argparse
import job_status
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

from file_lock import exclusive_lock
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = Path(os.environ.get('JOBDEVELOP_WORKSPACE') or ROOT).expanduser().resolve()
DEFAULT_STATE = WORKSPACE / 'data/job_search_state.json'
STRIPPED_QUERY_KEYS = {
    'source', 'ref', 'referral', 'share', 'share_token', 'xsec_token',
    'access_token', 'auth', 'authorization', 'cookie', 'jwt', 'session',
    'sessionid', 'session_id', 'token', 'ticket', 'password', 'pwd',
    'key', 'api_key', 'apikey', 'secret', 'sign', 'signature',
}
CATEGORY_WEIGHTS = {
    'must_have': 3, 'required': 3, '必需条件': 3, '硬性要求': 3, '必备条件': 3,
    'responsibility': 2, '职责': 2, '岗位职责': 2, 'core': 2,
    'nice_to_have': 1, 'bonus': 1, 'preferred': 1, '加分项': 1,
}
COMPANY_SUFFIX = re.compile(
    r'(?:股份有限公司|有限责任公司|科技有限公司|网络科技有限公司|信息技术有限公司|有限公司|集团|'
    r'\b(?:inc\.?|corp\.?|corporation|ltd\.?|llc|co\.?,?\s*ltd\.?)\b)\s*$',
    re.I,
)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(dump(value) + '\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def canonical_url(url):
    p = urlsplit(url)
    if p.scheme not in ('http', 'https') or not p.hostname:
        raise ValueError('source URL must be HTTP(S)')
    host = p.hostname.lower()
    if ':' in host:
        host = f'[{host}]'
    try:
        port = p.port
    except ValueError as exc:
        raise ValueError('invalid source URL port') from exc
    default_port = 80 if p.scheme == 'http' else 443
    netloc = f'{host}:{port}' if port and port != default_port else host
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith('utm_')
             and not k.lower().endswith(('_token', '_secret'))
             and k.lower() not in STRIPPED_QUERY_KEYS]
    return urlunsplit((p.scheme, netloc, p.path.rstrip('/'), urlencode(sorted(query)), ''))


def normalize_company(name):
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', name or '')).lower()
    while True:
        stripped = COMPANY_SUFFIX.sub('', text)
        if stripped == text or len(stripped) < 2:
            break
        text = stripped
    return text


def companies_match(first, second):
    left = normalize_company(first)
    right = normalize_company(second)
    if not left or not right:
        return False
    return left == right or (min(len(left), len(right)) >= 2 and (left in right or right in left))


def location_parts(value):
    text = unicodedata.normalize('NFKC', value or '').strip().lower()
    if not text or text == 'unknown':
        return []
    options = []
    for opt in (part.strip() for part in re.split(r'[/、,，|；;]+', text) if part.strip()):
        forms = {opt}
        if len(opt) > 1 and opt.endswith('市'):
            forms.add(opt[:-1])
        for token in (s.strip() for s in re.split(r'[-—·\s]+', opt) if s.strip()):
            forms.add(token)
            if len(token) > 1 and token.endswith('市'):
                forms.add(token[:-1])
        options.append(forms)
    return options


def evaluate_constraint(field, value, operator, values):
    if value is None or not str(value).strip() or str(value).strip().lower() == 'unknown':
        return 'pending'
    if field == 'location':
        options = location_parts(str(value))
        targets = {form for item in values for opt in location_parts(str(item)) for form in opt}
        if not options or not targets:
            return 'pending'
        if operator == 'allow':
            return 'pass' if any(any(form in targets for form in opt) for opt in options) else 'blocked'
        return 'blocked' if all(any(form in targets for form in opt) for opt in options) else 'pass'
    if field == 'company':
        matched = any(companies_match(str(value), str(item)) for item in values)
    else:
        val_norm = ' '.join(unicodedata.normalize('NFKC', str(value)).split()).lower()
        rule_norms = {' '.join(unicodedata.normalize('NFKC', str(item)).split()).lower() for item in values}
        matched = val_norm in rule_norms
    if (operator == 'allow' and not matched) or (operator == 'exclude' and matched):
        return 'blocked'
    return 'pass'


def requirement_weight(req):
    if req.get('weight') is not None:
        return req['weight']
    cat = req.get('category')
    if isinstance(cat, str):
        return CATEGORY_WEIGHTS.get(cat.strip().lower(), 1)
    return 1


def deadline_expired(job, as_of):
    deadline = job.get('deadline_at')
    due = job_status.parse_time(deadline)
    if not due:
        return False
    if len(deadline) == 10:
        return due.date() < as_of.astimezone().date()
    return due < as_of


def opportunity_id(job):
    employer = job['company'].strip().lower()
    key = str(job.get('official_job_id') or canonical_url(job.get('official_url') or job['sources'][0]['url']))
    return hashlib.sha256((employer + '|' + key).encode()).hexdigest()[:16]


def collect_job_validation_errors(job, state, prefix=''):
    errors = []
    def add(field, message):
        path = f'{prefix}.{field}' if prefix and field else (prefix or field)
        errors.append({'path': path, 'message': message})

    if not isinstance(job, dict):
        add('', '岗位条目必须为对象')
        return errors
    for field in ('company', 'team', 'title', 'job_type', 'role_family', 'location',
                  'status', 'sources', 'requirements', 'eligibility', 'features'):
        if field not in job:
            add(field, 'missing field: ' + field)
    status = job.get('status')
    if 'status' in job and status not in ('verified_open', 'unverified', 'closed'):
        add('status', 'invalid status')
    sources = job.get('sources')
    valid_sources = []
    if 'sources' in job:
        if not isinstance(sources, list) or not sources:
            add('sources', 'a source is required')
        else:
            for idx, src in enumerate(sources):
                sp = f'sources[{idx}]'
                if not isinstance(src, dict):
                    add(sp, 'source must be an object')
                    continue
                ok = True
                try:
                    canonical_url(src.get('url', ''))
                except (ValueError, TypeError, AttributeError) as exc:
                    add(f'{sp}.url', str(exc))
                    ok = False
                if not src.get('checked_at') or not src.get('source_type'):
                    add(sp, 'sources require checked_at and source_type')
                    ok = False
                try:
                    job_status.validate_observation(src)
                except ValueError as exc:
                    add(f'{sp}.opening', str(exc))
                    ok = False
                if ok:
                    valid_sources.append(src)
    if status == 'verified_open' and isinstance(sources, list) and sources:
        if not any(job_status.is_official_open(src) for src in valid_sources):
            add('status', 'verified_open requires official content AND opening verification')
    ids = {e['id'] for e in state['resume']['evidence']}
    reqs = job.get('requirements')
    if 'requirements' in job:
        if not isinstance(reqs, list) or not reqs:
            add('requirements', 'requirements cannot be empty')
        else:
            for idx, r in enumerate(reqs):
                rp = f'requirements[{idx}]'
                if not isinstance(r, dict):
                    add(rp, 'requirement entry must be an object')
                    continue
                if r.get('support') not in ('direct', 'partial', 'missing'):
                    add(f'{rp}.support', 'invalid evidence support')
                if not r.get('requirement') or not r.get('rationale'):
                    add(rp, 'requirement and rationale required')
                weight = 1 if r.get('weight') is None else r.get('weight')
                if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not 0 < weight <= 10:
                    add(f'{rp}.weight', 'invalid requirement weight')
                ev_ids = r.get('evidence_ids', [])
                if not isinstance(ev_ids, list) or not set(ev_ids) <= ids:
                    add(f'{rp}.evidence_ids', 'unknown resume evidence ID')
                elif r.get('support') in ('direct', 'partial') and not ev_ids:
                    add(f'{rp}.evidence_ids', 'supported requirement needs resume evidence')
    elig = job.get('eligibility')
    if 'eligibility' in job:
        if not isinstance(elig, list):
            add('eligibility', 'eligibility must be a list')
        else:
            for idx, g in enumerate(elig):
                if not isinstance(g, dict) or g.get('state') not in ('yes', 'no', 'pending') or not g.get('reason'):
                    add(f'eligibility[{idx}]', 'eligibility requires yes/no/pending and a reason')
    return errors


def validate_job(job, state):
    errors = collect_job_validation_errors(job, state)
    if errors:
        raise ValueError(errors[0]['message'])


def upsert(state, job, *, existing_key=None):
    validate_job(job, state)
    job = copy.deepcopy(job)
    if existing_key is not None and existing_key not in state['opportunities']:
        raise ValueError('unknown existing opportunity')
    key = existing_key or opportunity_id(job)
    old = state['opportunities'].get(key, {})
    job.update(id=key, first_seen=old.get('first_seen', now()), last_seen=now())
    job['history'] = old.get('history', [])
    if old:
        job['history'].append({k: old.get(k) for k in ('last_seen', 'status', 'title')})
    state['opportunities'][key] = job
    return key


def feedback(state, event):
    if any(not isinstance(event.get(field),str) or not event[field].strip() for field in ('source_ref','quote')):
        raise ValueError('feedback requires an actual user quote and source reference')
    event = {k:copy.deepcopy(v) for k,v in event.items() if k!='recorded_at'}
    legacy_id = hashlib.sha256(dump(event).encode()).hexdigest()[:16]
    event.setdefault('id',hashlib.sha256(json.dumps(event,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:16])
    if not isinstance(event['id'],str) or not event['id'].strip():
        raise ValueError('feedback id must be a non-empty string')
    for existing in state['feedback']:
        if existing['id'] not in (event['id'],legacy_id):
            continue
        if {k:v for k,v in existing.items() if k not in ('id','recorded_at')} != {
                k:v for k,v in event.items() if k!='id'}:
            raise ValueError('feedback id already belongs to a different event')
        return existing['id']
    kind = event.get('type')
    if kind == 'dimension':
        if not isinstance(event.get('feature'),str) or not event['feature'].strip() or type(event.get('direction')) is not int or event['direction'] not in (-1,1):
            raise ValueError('dimension needs feature and direction -1/1')
    elif kind == 'constraint':
        if event.get('field') not in ('company', 'location', 'job_type', 'role_family'):
            raise ValueError('unsupported constraint field')
        values=event.get('values')
        if (event.get('operator') not in ('allow','exclude') or not isinstance(values,list)
                or not values or any(not isinstance(v,str) or not v.strip() for v in values)):
            raise ValueError('constraint needs an operator and a non-empty list of text values')
        if 'supersedes_same_field' in event and not isinstance(event['supersedes_same_field'],bool):
            raise ValueError('supersedes_same_field must be a boolean')
    elif kind == 'decision':
        if event.get('decision') not in ('interested', 'skip', 'reject', 'applied'):
            raise ValueError('invalid decision')
        if event.get('job_id') not in state['opportunities']:
            raise ValueError('unknown opportunity')
    elif kind == 'retract':
        if not any(e['id'] == event.get('target_id') and e['type'] != 'retract'
                   for e in state['feedback']):
            raise ValueError('retraction target missing or is itself a retraction')
    else:
        raise ValueError('invalid feedback type')
    event['recorded_at'] = now()
    state['feedback'].append(event)
    return event['id']


def active_feedback(state):
    retracted = {e['target_id'] for e in state['feedback'] if e['type'] == 'retract'}
    return [e for e in state['feedback'] if e['id'] not in retracted and e['type'] != 'retract']


def rank_job(state, job, *, as_of=None):
    events = active_feedback(state)
    weights = dict(state['taste']['seed_feature_weights'])
    decision = None
    blocked = [g['reason'] for g in job['eligibility'] if g['state'] == 'no']
    pending = [g['reason'] for g in job['eligibility'] if g['state'] == 'pending']
    rules = list(state['taste'].get('hard_constraints', []))
    for event in events:
        if event['type'] == 'dimension':
            key = event['feature']
            weights[key] = max(-3, min(3, weights.get(key, 0) + 0.5 * event['direction']))
        elif event['type'] == 'constraint':
            if event.get('supersedes_same_field'):
                rules = [r for r in rules if r['field'] != event['field']]
            rules.append(event)
        elif event['type'] == 'decision' and event['job_id'] == job['id']:
            decision = event['decision']
    if as_of is None:
        as_of = dt.datetime.now(dt.timezone.utc)
    for rule in rules:
        outcome = evaluate_constraint(rule['field'], job.get(rule['field']), rule['operator'], rule['values'])
        if outcome == 'pending':
            pending.append('待核实硬条件：' + rule['field'])
        elif outcome == 'blocked':
            blocked.append('不满足明确要求：' + rule['field'])
    opening=job_status.current(job,as_of)
    if opening['status']=='closed':
        blocked.append('岗位已关闭')
    elif deadline_expired(job, as_of):
        blocked.append(f"已过截止日期（{job['deadline_at']}）")
    decision_blocks={'skip':'用户已跳过','reject':'用户已拒绝','applied':'用户已投递'}
    if decision in decision_blocks:
        blocked.append(decision_blocks[decision])
    strength = {'direct': 1, 'partial': .5, 'missing': 0}
    denominator = sum(requirement_weight(r) for r in job['requirements'])
    fit = 100 * sum(strength[r['support']] * requirement_weight(r) for r in job['requirements']) / denominator
    taste = max(0, min(100, 50 + 8 * sum(weights.get(f, 0) for f in set(job['features']))))
    status = 'excluded' if blocked else ('needs_verification' if pending or opening['status']!='verified_open' else 'eligible')
    return {'id': job['id'], 'company': job['company'], 'title': job['title'],
            'fit_score': round(fit, 1), 'taste_score': round(taste, 1),
            'rank_score': round(.7 * fit + .3 * taste, 1), 'gate': status,
            'blocked': blocked, 'pending': pending,
            'source_status': opening['status'], 'decision': decision,
            'opening': opening, 'score_meaning': '排序启发式，不是录用概率'}


def record_run(state, run):
    """A stable run ID makes retries safe; never count duplicate delivery as feedback."""
    if not run.get('id') or not run.get('report_file'):
        raise ValueError('run id and report_file required')
    if any(r['id'] == run['id'] for r in state['runs']):
        return run['id']
    for key in run.get('shortlist', []):
        if key not in state['opportunities']:
            raise ValueError('run references unknown opportunity')
    run = copy.deepcopy(run)
    run['recorded_at'] = now()
    state['runs'].append(run)
    return run['id']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', type=Path, default=DEFAULT_STATE)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('show')
    sub.add_parser('rank')
    for cmd in ('ingest', 'feedback', 'record-run'):
        sub.add_parser(cmd).add_argument('file', type=Path)
    a = p.parse_args()
    a.state.parent.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(Path(str(a.state)+'.lock')):
        state = json.loads(a.state.read_text(encoding='utf-8-sig'))
        if a.command == 'show':
            print(dump(state))
        elif a.command == 'rank':
            ranked = [rank_job(state, j) for j in state['opportunities'].values()]
            print(dump(sorted(ranked, key=lambda j: (j['gate'] == 'excluded', -j['rank_score']))))
        else:
            data = json.loads(a.file.read_text(encoding='utf-8-sig'))
            items = data if isinstance(data, list) else [data]
            fn = {'ingest': upsert, 'feedback': feedback, 'record-run': record_run}[a.command]
            ids = [fn(state, item) for item in items]
            state['revision'] += 1
            state['updated_at'] = now()
            atomic_write(a.state, state)
            print(dump({'saved': ids, 'revision': state['revision']}))


if __name__ == '__main__':
    main()
