"""Resolve opening status from dated observations of individual job sources."""
import datetime as dt

OPEN_VALID_DAYS = 14
EARLIEST = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
LABELS = {'verified_open':'官网已核实','closed':'已关闭','unverified':'待核实'}


def parse_time(value):
    if isinstance(value,str):
        try:
            stamp=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
            return stamp.astimezone(dt.timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=dt.timezone.utc)
        except (ValueError,OverflowError):
            pass
    return None


def observation(source):
    opening=source.get('opening')
    if opening:
        return opening
    if source.get('source_type')=='official' and source.get('content_verified') and source.get('open_verified'):
        return {'state':'open','checked_at':source['checked_at']}
    return None


def validate_observation(source):
    opening=source.get('opening')
    if opening is None:
        return
    if (not isinstance(opening,dict) or opening.get('state') not in ('open','closed')
            or parse_time(opening.get('checked_at')) is None
            or ('quote' in opening and (not isinstance(opening['quote'],str) or not opening['quote'].strip()))):
        raise ValueError('来源开放状态需要 open 或 closed、有效的核实时间及可选的原文。')
    if opening['state']=='open' and not source.get('content_verified'):
        raise ValueError('标记来源在招前须读到该岗位正文。')


def is_official_open(source):
    proof=observation(source)
    return bool(source.get('source_type')=='official' and source.get('content_verified')
                and proof and proof['state']=='open' and parse_time(proof.get('checked_at')))


def sources_with_observations(job):
    sources=[dict(source) for source in job['sources']]
    for source in sources:
        proof=observation(source)
        if proof and parse_time(proof.get('checked_at')):
            source['opening']=proof
    # Earlier batches attached a closure only to the job. Keep it on the recorded
    # application source when that source has no conflicting explicit observation.
    if job.get('status')=='closed' and not any((s.get('opening') or {}).get('state')=='closed'
                                               for s in sources):
        for source in sources:
            if source['url']==job.get('apply_url') and not source.get('opening') and parse_time(source['checked_at']):
                source['opening']={'state':'closed','checked_at':source['checked_at']}
                break
    return sources


def observation_order(proof):
    return parse_time(proof['checked_at']) or EARLIEST,proof['state']=='closed'


def merge_sources(previous,incoming):
    merged={source['url']:source for source in sources_with_observations(previous)}
    for source in sources_with_observations(incoming):
        old=merged.get(source['url'])
        if old is None:
            merged[source['url']]=source
            continue
        latest=max((source,old),key=lambda s:parse_time(s['checked_at']) or EARLIEST)
        combined=dict(latest)
        combined['content_verified']=bool(source.get('content_verified') or old.get('content_verified'))
        proven=[s for s in (source,old) if s.get('opening')]
        if proven:
            winner=max(proven,key=lambda s:(s['source_type']=='official',observation_order(s['opening'])))
            combined.update(opening=winner['opening'],source_type=winner['source_type'])
        merged[source['url']]=combined
    return list(merged.values())


def current(job,as_of=None):
    if as_of is None:
        as_of=dt.datetime.now(dt.timezone.utc)
    sources=sources_with_observations(job)
    known=[(s,s['opening']) for s in sources if s.get('opening') and parse_time(s['opening'].get('checked_at'))]
    official=[(s,p) for s,p in known if s.get('source_type')=='official'
              and (p['state']=='closed' or is_official_open(s))]
    if official:
        source,proof=max(official,key=lambda row:observation_order(row[1]))
        if proof['state']=='closed':
            return result('closed','官网显示已关闭',source,proof)
        expires=parse_time(proof['checked_at'])+dt.timedelta(days=OPEN_VALID_DAYS)
        if as_of>=expires:
            return result('unverified',f'官网开放核实已满 {OPEN_VALID_DAYS} 天，需复核',source,proof,stale=True)
        return result('verified_open','官网已核实正文与在招状态',source,proof)
    if known:
        source,proof=max(known,key=lambda row:observation_order(row[1]))
        if proof['state']=='closed':
            return result('closed','招聘来源显示已关闭',source,proof)
        return result('unverified','招聘来源显示在招，待官网核实',source,proof)
    if job.get('status')=='closed':
        return result('closed','历史记录标为已关闭，原核实时间缺失')
    return result('unverified','待核实在招状态')


def result(status,reason,source=None,proof=None,stale=False):
    proof=proof or {}
    return {'status':status,'reason':reason,'url':source['url'] if source else '',
            'checked_at':proof.get('checked_at',''),'quote':proof.get('quote',''),'stale':stale}
