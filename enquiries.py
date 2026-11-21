"""Read-only enquiry access for the local staff application."""
import json
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from config import get_haven_api_key
from property_data import BASE_URL, NoRedirects


class EnquiryAPIError(Exception):
    pass


def read_enquiries(status=None, search=None):
    filters = {}
    for name, value in {'status': status, 'search': search}.items():
        if value is not None:
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise ValueError(f'{name} must be text between 1 and 200 characters, or null.')
            filters[name] = value.strip()
    key = get_haven_api_key()
    if not key:
        raise EnquiryAPIError('Add HAVEN_AGENT_API_KEY to .env to read enquiries.')
    request = Request(BASE_URL + '/enquiries?' + urlencode(filters),
                      headers={'X-Agent-API-Key': key, 'Accept': 'application/json'}, method='GET')
    try:
        with build_opener(NoRedirects()).open(request, timeout=40) as response:
            payload = json.load(response)
    except HTTPError as error:
        if error.code in (401, 403):
            raise EnquiryAPIError('Haven denied access. Check the agent key and enquiries:read scope.') from None
        raise EnquiryAPIError(f'Haven enquiry search failed (HTTP {error.code}).') from None
    except (URLError, OSError, TimeoutError):
        raise EnquiryAPIError('Could not reach Haven. Please retry.') from None
    except (ValueError, UnicodeError):
        raise EnquiryAPIError('Haven returned an unreadable enquiry response.') from None
    if not isinstance(payload, dict) or payload.get('success') is not True or not isinstance(payload.get('data'), list):
        raise EnquiryAPIError('Unexpected enquiry response format.')
    rows = payload['data']
    if any(not isinstance(row, dict) for row in rows):
        raise EnquiryAPIError('Unexpected enquiry record format.')
    # Only send known enquiry fields to the model; never forward arbitrary account objects.
    allowed = {'_id', 'id', 'name', 'customer_name', 'subject', 'message', 'status',
               'createdAt', 'updatedAt', 'property_id', 'enquiry_type', 'type'}
    enquiries = []
    for row in rows[:20]:
        item = {k: v for k, v in row.items() if k in allowed and isinstance(v, (str, int, float, bool, type(None)))}
        if not item:
            raise EnquiryAPIError('Enquiry fields are not recognized yet. The response mapping needs updating.')
        enquiries.append(item)
    return {'source': 'Haven enquiries API', 'enquiries': enquiries,
            'returned_count': len(rows), 'shown_count': len(enquiries),
            'truncated': len(rows) > 20,
            'note': 'Contact details and nested account objects are omitted. Counts describe this API response only.'}
