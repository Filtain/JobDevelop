"""Read job listings from a configured candidate-side BOSS MCP service."""
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import ProxyHandler, build_opener

from mcp_http import StreamableHTTP
from shixiseng import NoRedirect
from search_errors import reason


def connect(endpoint):
    url = urlsplit(endpoint)
    local = url.hostname in ('127.0.0.1', '::1', 'localhost')
    if (not url.hostname or url.username is not None or url.password is not None
            or url.query or url.fragment or not (url.scheme == 'https' or (local and url.scheme == 'http'))):
        raise ValueError('Use HTTPS or local HTTP with credentials supplied separately')
    handlers = [NoRedirect()]
    if local:
        handlers.append(ProxyHandler({}))
    client = StreamableHTTP(endpoint, build_opener(*handlers), os.getenv('BOSS_MCP_TOKEN'), 20)
    client.initialize()
    return client


def select_tool(tools, names, keys):
    for name in names:
        tool = tools.get(name, {})
        hints = tool.get('annotations') or {}
        if hints.get('readOnlyHint') is False or hints.get('destructiveHint') is True:
            continue
        schema = tool.get('inputSchema', {})
        for key in keys:
            if key in schema.get('properties', {}) and set(schema.get('required', [])) <= {key}:
                return name, key
    return None


def call(client, tool, value):
    name, key = tool
    result = client.rpc('tools/call', {'name': name, 'arguments': {key: value}})
    if result.get('isError'):
        raise RuntimeError('MCP tool reported an error')
    data = result.get('structuredContent')
    if data is None:
        block = next((b for b in result.get('content', []) if b.get('type') == 'text'), None)
        if not block:
            raise ValueError('No job payload')
        data = json.loads(block['text'])
    if isinstance(data, dict):
        if data.get('error') or data.get('success') is False or data.get('status') in ('error', 'login_required', 'unavailable'):
            raise RuntimeError('Provider did not return job data')
        if 'data' in data:
            return data['data']
        if 'result' in data:
            return data['result']
    return data


def job_fields(row, detail=False):
    fields = {
        'title': ('title', 'job_title', 'jobName'), 'company': ('company', 'company_name', 'brandName'),
        'location': ('location', 'city', 'cityName'), 'jd': ('jd', 'job_description', 'postDescription'),
        'requirements': ('requirements', 'job_requirements'),
        'salary': ('salary', 'salaryDesc', 'salary_range'),
        'published_at': ('published_at', 'publish_time', 'publishTime', 'update_time', 'updated_at', 'created_at'),
        'education': ('education', 'degree', 'degreeName'),
        'experience': ('experience', 'jobExperience', 'work_experience'),
    }
    if detail:
        fields['jd'] += ('description',)
    else:
        fields['summary'] = ('summary', 'snippet', 'description')
    job = {}
    for field, names in fields.items():
        for name in names:
            value = row.get(name)
            if isinstance(value, list):
                value = '\n'.join(v for v in value if isinstance(v, str))
            if isinstance(value, str) and value.strip():
                job[field] = value.strip()
                break
    link = row.get('url') or row.get('job_url') or row.get('jobUrl')
    if isinstance(link, str):
        url = urlsplit(link)
        if (url.scheme == 'https' and (url.hostname == 'zhipin.com' or (url.hostname or '').endswith('.zhipin.com'))
                and url.path.startswith('/job_detail/') and url.path.endswith('.html')):
            job['url'] = urlunsplit(('https', url.hostname, url.path, '', ''))
    return job


def search(keyword,limit=4):
    pending = {'status': 'use_connected_mcp', 'keyword': keyword, 'jobs': [],
               'fallback_query': 'site:zhipin.com/job_detail/ ' + keyword}
    endpoint = os.getenv('BOSS_MCP_URL')
    if not endpoint:
        return pending
    try:
        client = connect(endpoint)
        tools = {t['name']: t for t in client.tools()}
        lookup = select_tool(tools, ('search_jobs', 'search_boss_jobs'), ('keyword', 'query'))
        if not lookup:
            return dict(pending, reason='unsupported_search_tool')
        data = call(client, lookup, keyword)
        rows = data.get('jobs', data.get('items')) if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return dict(pending, reason='unsupported_search_response')
        detail = select_tool(tools, ('get_job_detail', 'get_boss_job_detail'), ('job_id', 'id'))
        jobs = []
        failures = 0
        for row in rows[:limit]:
            if not isinstance(row, dict):
                continue
            job = job_fields(row)
            job_id = row.get('job_id') or row.get('id')
            if detail and job_id and (not job.get('jd') or not job.get('url')):
                try:
                    body = call(client, detail, job_id)
                    if isinstance(body, dict):
                        body = body.get('job', body)
                    if isinstance(body, dict) and str(body.get('job_id', body.get('id', job_id))) == str(job_id):
                        details = job_fields(body, detail=True)
                        if job.get('url') and details.get('url', job['url']) != job['url']:
                            failures += 1
                        else:
                            job.update(details)
                    else:
                        failures += 1
                except (OSError, RuntimeError, ValueError):
                    failures += 1
            if job.get('title'):
                jobs.append(job)
        if rows and not jobs:
            return dict(pending, reason='unsupported_job_fields')
        readable = sum(bool(job.get('jd') and job.get('url')) for job in jobs)
        return {'status': ('details_read' if readable else 'list_only') if rows else 'no_results',
                'source': 'configured_http_mcp', 'keyword': keyword, 'list_count': len(rows),
                'detail_count': readable, 'detail_errors': failures, 'jobs': jobs,
                'fallback_query': pending['fallback_query']}
    except HTTPError as exc:
        return dict(pending, reason='http_' + str(exc.code))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        return dict(pending, reason=reason(exc))
