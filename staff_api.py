"""Allowlisted staff API operations. No arbitrary routes or automatic write retries."""
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from config import get_haven_api_key
from property_data import BASE_URL, NoRedirects


class StaffAPIError(Exception):
    pass


def request_api(path, method='GET', body=None):
    key = get_haven_api_key()
    if not key:
        raise StaffAPIError('Missing HAVEN_AGENT_API_KEY in .env.')
    headers = {'X-Agent-API-Key': key, 'Accept': 'application/json'}
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode('utf-8')
    try:
        with build_opener(NoRedirects()).open(Request(BASE_URL + path, data=data, headers=headers, method=method), timeout=40) as response:
            payload = json.load(response)
    except HTTPError as error:
        raise StaffAPIError(f'Haven returned HTTP {error.code}. Check permissions or request details. No automatic retry was made.') from None
    except (URLError, OSError, ValueError):
        text = 'Could not read the Haven response.'
        if method != 'GET':
            text += ' The change may have reached the server. Check the website before retrying to avoid duplicates.'
        raise StaffAPIError(text) from None
    if not isinstance(payload, dict) or payload.get('success') is not True:
        raise StaffAPIError('Haven did not confirm success. Check the website before retrying a change.')
    return payload.get('data')


PUBLIC_FIELDS = {'_id', 'id', 'name', 'title', 'subject', 'message', 'description', 'status',
                 'createdAt', 'updatedAt', 'scheduled_at', 'proposed_scheduled_at', 'note',
                 'property_id', 'unit_id', 'viewing_id', 'enquiry_id', 'customer_name',
                 'type', 'priority', 'category', 'listing_intent'}


def read_records(resource, status=None):
    if resource not in ('viewings', 'applications', 'maintenance'):
        raise ValueError('Unsupported staff resource.')
    if status is not None and (not isinstance(status, str) or not status.strip() or len(status) > 100):
        raise ValueError('Status must be short text or null.')
    query = '?' + urlencode({'status': status.strip()}) if status else ''
    rows = request_api('/' + resource + query)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise StaffAPIError('Unexpected record format; the API mapping needs review.')
    records = []
    for row in rows[:20]:
        item = {k: v for k, v in row.items() if k in PUBLIC_FIELDS and isinstance(v, (str, int, float, bool, type(None)))}
        if not item:
            raise StaffAPIError('Record fields are unrecognized; the API mapping needs review.')
        records.append(item)
    return {'resource': resource, 'records': records, 'returned_count': len(rows),
            'truncated': len(rows) > 20, 'note': 'First 20 returned records only. Nested account objects and sensitive documents are omitted.'}


def text(value, name, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f'{name} must contain 1 to {limit} characters.')
    return value.strip()


def record_id(value):
    value = text(value, 'Record ID', 128)
    if not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ValueError('Invalid record ID.')
    return value


def prepare_action(name, args):
    """Return the exact method, route and body to review before any write."""
    if name == 'update_enquiry_status':
        if set(args) != {'enquiry_id', 'status'} or args['status'] != 'contacted':
            raise ValueError('Only the documented contacted status is supported for now.')
        return 'PATCH', '/enquiries/' + record_id(args['enquiry_id']), {'status': 'contacted'}
    if name == 'propose_viewing_time':
        if set(args) != {'viewing_id', 'proposed_scheduled_at', 'note'}:
            raise ValueError('Provide viewing ID, proposed time and note.')
        stamp = text(args['proposed_scheduled_at'], 'Proposed time', 60)
        moment = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        if moment.tzinfo is None or moment <= datetime.now(timezone.utc):
            raise ValueError('Provide a future date/time with an explicit timezone offset.')
        body = {'proposed_scheduled_at': moment.astimezone(timezone.utc).isoformat(), 'note': text(args['note'], 'Note', 2000)}
        return 'POST', '/viewings/' + record_id(args['viewing_id']) + '/propose-reschedule', body
    if name == 'create_follow_up_draft':
        if set(args) != {'enquiry_id', 'subject', 'message'}:
            raise ValueError('Provide enquiry ID, subject and message.')
        return 'POST', '/drafts', {'type': 'marketing_follow_up', 'enquiry_id': record_id(args['enquiry_id']),
                                  'subject': text(args['subject'], 'Subject', 250), 'message': text(args['message'], 'Message', 10000)}
    raise ValueError('Unsupported write action.')


def perform_action(prepared):
    method, path, body = prepared
    data = request_api(path, method, body)
    reference = None
    if isinstance(data, dict):
        value = data.get('_id', data.get('id'))
        if isinstance(value, str):
            reference = value
    return {'success': True, 'reference': reference, 'action': path,
            'note': 'Confirmed by Haven. Drafts are not sent; viewing changes are proposals requiring tenant acceptance.'}
