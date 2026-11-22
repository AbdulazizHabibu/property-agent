"""Delegated Haven transport for the website service (no desktop globals)."""
import json
import os
from dotenv import dotenv_values
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from property_data import NoRedirects, normalize_property
from config import ENV_PATH, get_haven_api_key

STAGING_BASE_URL = 'https://haven-rentals-api-1.onrender.com/api/v1/agent'


def get_base_url():
    values = dotenv_values(ENV_PATH, encoding='utf-8-sig', interpolate=False)
    url = (os.environ.get('HAVEN_AGENT_BASE_URL') or values.get('HAVEN_AGENT_BASE_URL') or STAGING_BASE_URL).strip().rstrip('/')
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path != '/api/v1/agent'):
        raise UpstreamError(503)
    return url


class UpstreamError(Exception):
    def __init__(self, status=502, retry_after=None, reason='upstream_failure', upstream_status=None):
        self.status = status
        self.retry_after = retry_after
        self.reason = reason
        self.upstream_status = upstream_status


class HavenClient:
    def __init__(self, delegation=None):
        self.delegation = delegation

    def request(self, path, method='GET', body=None, action_id=None, public=False):
        key = get_haven_api_key()
        if not key or (not public and not self.delegation):
            raise UpstreamError(503 if not key else 403)
        headers = {'X-Agent-API-Key':key, 'Accept':'application/json'}
        if self.delegation:
            headers['X-Haven-Delegation'] = self.delegation
        if method != 'GET':
            if not action_id:raise UpstreamError(500)
            headers['Idempotency-Key'] = action_id
            headers['Content-Type'] = 'application/json'
        try:
            with build_opener(NoRedirects()).open(Request(get_base_url()+path, headers=headers, method=method,
                    data=json.dumps(body).encode() if body is not None else None), timeout=25) as response:
                payload=json.load(response)
        except HTTPError as error:
            retry=error.headers.get('Retry-After') if error.headers else None
            raise UpstreamError(error.code if error.code in (400,401,403,404,409,429) else 502,
                                retry if retry and retry.isdigit() else None,
                                reason='http_error', upstream_status=error.code) from None
        except (URLError,OSError):
            raise UpstreamError(502, reason='connection_or_timeout') from None
        except ValueError:
            raise UpstreamError(502, reason='invalid_json') from None
        if not isinstance(payload,dict) or payload.get('success') is not True:
            raise UpstreamError(502, reason='invalid_success_envelope')
        return payload

    def read(self, resource, args):
        if resource not in ('properties','enquiries','viewings','applications','maintenance'):
            raise ValueError('Unknown resource.')
        filters={k:v for k,v in args.items() if v is not None}
        exact=filters.pop('bedrooms',None)
        if resource=='properties':
            if exact is not None:filters['min_bedrooms']=exact
            filters['status']='available'
        page=filters.setdefault('page',1);limit=filters.setdefault('limit',25)
        if type(page) is not int or not 1<=page<=100 or type(limit) is not int or not 1<=limit<=50:
            raise ValueError('Page must be 1–100; limit 1–50.')
        payload=self.request('/'+resource+'?'+urlencode(filters),public=resource=='properties')
        rows=payload.get('data');meta=payload.get('meta')
        if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):raise UpstreamError(502, reason='invalid_records_shape')
        if resource=='properties':
            try:
                clean=[]
                for raw in rows:
                    row=normalize_property(raw)
                    if not row['available'] or (exact is not None and row['bedrooms']!=exact):continue
                    row['property_page_url']=raw.get('property_page_url')
                    clean.append(row)
            except (ValueError,TypeError,KeyError,AttributeError):raise UpstreamError(502, reason='invalid_property_shape') from None
        else:
            fields={'_id','id','full_name','message','status','date_created','scheduled_at',
                    'duration_minutes','move_in_date','occupants','title','description','priority','createdAt'}
            clean=[]
            for raw in rows:
                row={k:v for k,v in raw.items() if k in fields and isinstance(v,(str,int,float,bool,type(None)))}
                for relation in ('property_id','house_id'):
                    item=raw.get(relation)
                    if isinstance(item,dict):row[relation]={k:item[k] for k in ('_id','name','location') if k in item}
                    elif isinstance(item,str):row[relation]=item
                clean.append(row)
        safe_meta={k:meta[k] for k in ('page','limit','total','pages') if type(meta.get(k)) is int} if isinstance(meta,dict) else {'page':page,'limit':limit}
        return {'source':'Haven live API','records':clean,'meta':safe_meta,
                'note':'One page only. Exact-bedroom filtering may reduce this page; total is the API count before that filter.'}
