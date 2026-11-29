# Haven capabilities needed for customer-facing automation

The current website agent can search public properties, read permitted private
records and, for staff roles, propose a reschedule for an **existing** viewing.
It cannot create a first viewing request or send an enquiry response. The current
`/drafts` route deliberately saves a draft only, so it must not be used as an
automatic customer-reply mechanism.

## 1. Create an initial viewing request

Add one Agent API route for a visitor who has chosen a listing:

```http
POST /api/v1/agent/viewing-requests
X-Agent-API-Key: <server-held key>
X-Haven-Delegation: <present for logged-in visitor; omitted for guest>
Idempotency-Key: <one logical booking-request key>
Content-Type: application/json
```

Suggested request body:

```json
{
  "property_id": "verified-property-id",
  "scheduled_at": "2026-11-30T17:00:00+01:00",
  "full_name": "Visitor name",
  "email": "visitor@example.com",
  "phone": "+234...",
  "note": "Optional viewing request note"
}
```

Required backend behavior:

- Validate that the property exists and is available; never accept a property ID
  merely because the client guessed it.
- Validate a future, timezone-aware appointment time and the required contact
  fields. For a logged-in user, the backend may use verified profile contact data.
- Create a viewing with status `requested`, not `confirmed`, unless the product
  has an explicit availability-confirmation system.
- Apply public anti-spam limits for guests and the normal role/ownership/
  permission checks for authenticated users.
- Record the Agent key, guest or user identity, property ID, idempotency key and
  result in the audit log.
- Return only safe facts, for example:

  ```json
  {
    "success": true,
    "data": {
      "id": "viewing-id",
      "status": "requested",
      "property_id": "verified-property-id",
      "scheduled_at": "2026-11-30T16:00:00Z"
    }
  }
  ```

Give the Agent key the scope `viewings:create`. For user contexts, issue an
appropriate verified permission such as `viewings:create:own`; for guests, allow
only this narrowly validated route under an explicit public-create policy. The
Haven backend remains authoritative for all checks.

## 2. Send a reply to an existing enquiry

Add a delivery route. A saved draft is not enough because it does not reach the
customer.

```http
POST /api/v1/agent/enquiries/:enquiry_id/replies
X-Agent-API-Key: <server-held key>
X-Haven-Delegation: <required>
Idempotency-Key: <one logical reply key>
Content-Type: application/json
```

Suggested request body:

```json
{
  "message": "Reply text approved for automatic delivery",
  "channel": "in_app_or_email"
}
```

Required backend behavior:

- Recheck Agent-key scope, delegated user role, permission and record ownership.
- Persist the reply as an AI-authored message on the enquiry timeline.
- Deliver it through the selected supported Haven channel and return its delivery
  state; never pretend an email was sent when it was not.
- Audit the request, actor, enquiry, message reference and delivery result.
- Use idempotency so retries cannot send duplicate messages.

Suggested scope and permission names are `enquiries:reply` and role-suffixed
permissions such as `enquiries:reply:own_properties`,
`enquiries:reply:assigned`, and `enquiries:reply:platform`.

## 3. Trigger automatic replies safely

For an incoming saved enquiry, Haven should notify the Python service with a
server-to-server event after it has stored the enquiry. A useful contract is:

```http
POST <AI_ASSISTANT_URL>/events/enquiry-created
X-Haven-Integration-Secret: <shared secret>
```

```json
{
  "event_id": "unique-event-id",
  "enquiry_id": "verified-enquiry-id",
  "context": {
    "user_id": "responsible-owner-or-staff-id",
    "roles": ["landlord"],
    "active_role": "landlord",
    "agency_id": null,
    "permissions": ["enquiries:read:own_properties", "enquiries:reply:own_properties"]
  },
  "delegation_token": "short-lived-token"
}
```

Haven must retry this event safely using `event_id`. The Python service will read
the specific enquiry, generate a reply using only returned facts, and call the
reply route. It will not handle payments, refunds, lease approval, rent changes,
or other money-related requests automatically.

## Current conversational behavior

The Python service now keeps the last unambiguous property result as the current
selection. Once a visitor chooses Cedar Court, later references such as “it”,
“this property” and “schedule a viewing” refer to Cedar Court without asking the
visitor to choose again. It still cannot create the viewing until route 1 exists.
