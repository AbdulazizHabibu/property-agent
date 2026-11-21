"""Proposed role policy. Contexts must eventually come from backend authentication."""
from dataclasses import dataclass
from datetime import datetime, timezone

READS = frozenset({'search_properties', 'read_enquiries', 'read_viewings', 'read_applications', 'read_maintenance'})
WRITES = frozenset({'update_enquiry_status', 'propose_viewing_time', 'create_follow_up_draft'})
ROLE_TOOLS = {'guest': frozenset({'search_properties'}), 'tenant': READS,
              'landlord': READS | WRITES, 'admin': READS | WRITES}
ROLE_INSTRUCTIONS = {
    'guest': 'Help guests discover public available properties. Private records and staff actions are unavailable.',
    'tenant': 'Help this tenant with their own enquiries, viewings, applications and maintenance. You cannot perform staff actions.',
    'landlord': 'Help this landlord with records concerning their own properties in their agency. Do not claim ownership of other properties.',
    'admin': 'Help this administrator within their agency and explicitly granted permissions. Admin is not global access.',
}


@dataclass(frozen=True)
class UserContext:
    user_id: str
    role: str
    agency_id: str
    permissions: frozenset
    expires_at: datetime
    simulation: bool = True

    @property
    def identity(self):
        return (self.user_id, self.role, self.agency_id, self.simulation)


def allowed_tools(context):
    if context.role not in ROLE_TOOLS:
        raise PermissionError('Unrecognized role.')
    if context.expires_at.tzinfo is None or context.expires_at <= datetime.now(timezone.utc):
        raise PermissionError('Session expired. Sign in again.')
    if not context.user_id or not context.agency_id:
        raise PermissionError('Missing verified session identity.')
    return ROLE_TOOLS[context.role] & context.permissions


def can_access_record(context, record):
    allowed_tools(context)
    if record.get('agency_id') != context.agency_id:
        return False
    if context.role == 'admin':
        return True
    if context.role == 'tenant':
        return record.get('tenant_id') == context.user_id
    if context.role == 'landlord':
        return record.get('landlord_id') == context.user_id
    return False
