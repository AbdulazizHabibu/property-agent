# Haven website assistant service

The website integration uses `service.py`, not the desktop staff app or role simulator.
The transport is `haven_service_client.py`. It uses live Haven API data only.

## Contract

POST `/chat` with `Content-Type: application/json` and
`X-Haven-Integration-Secret: <AI_ASSISTANT_SHARED_SECRET>`.
The shared secret is REQUIRED on this Python service, including guest requests.
Accepts the conversation_id/message/context/delegation_token body in Haven's
updated integration document. Returns `{ "reply": "..." }` (at most 4000 characters).
Guests must supply null context and delegation. Authenticated context must have
user_id, roles, active_role, permissions and null agency_id. Supported roles:
tenant, landlord, agent, admin. Tokens are opaque; Haven validates them when called.
Never send this endpoint's shared secret or any API/delegation token to the browser.
The Haven proxy must validate login, active role and conversation ownership before
forwarding each request, and construct context itself rather than accepting it from
browser-supplied JSON. Use a new conversation ID when changing active roles.

GET `/health` is public and checks process health only, not upstream connectivity.
Failed calls return non-2xx with generic details; rate-limit Retry-After is preserved.
No private customer payloads or credentials are intentionally logged by this service.

## Setup and hosting

Required server environment variables (also supported in local .env):

- OPENAI_API_KEY
- HAVEN_AGENT_API_KEY
- AI_ASSISTANT_SHARED_SECRET (same strong random value on Haven's backend)
- HAVEN_AGENT_BASE_URL=https://haven-rentals-api-1.onrender.com/api/v1/agent

Never commit .env. Keep the delegation signing secret on Haven only.
No secret values were changed or generated as part of this implementation.

Local PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn service:app --host 127.0.0.1 --port 8000 --workers 1
```

For a Render Python web service using this project:

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn service:app --host 0.0.0.0 --port $PORT --workers 1`
- Health check: `/health`
- Configure the three server secrets above in Render.
- Use one instance and one worker for this initial in-memory version.

Then configure Haven's backend:

```text
AI_ASSISTANT_URL=https://<actual-python-service-host>/chat
AI_ASSISTANT_SHARED_SECRET=<same-value-as-python-server>
ASSISTANT_RATE_LIMIT_MAX=30
ASSISTANT_RATE_LIMIT_WINDOW_SECONDS=60
```

This project has not been deployed. The example URL is not a working endpoint.
The website service defaults to the confirmed staging API:
https://haven-rentals-api-1.onrender.com/api/v1/agent
HAVEN_AGENT_BASE_URL overrides this server-side; it must be an HTTPS Agent API URL.
The older desktop clients retain their separate configuration.
A render.yaml blueprint is included for a single-worker staging service.
Allow sufficient proxy timeout: a message can make several model and API requests
(each has its own timeout). Streaming is not implemented in this JSON contract.

## Confirmed Haven permissions

Haven confirmed the base permissions below and properties:read for listing search.
The service selects private tools using the base name or the verified role's
suffixed permission. Unknown names do not enable tools. Haven remains authoritative
for API-key scopes, current user permissions and record ownership.

| Tool | Permission prefix |
| --- | --- |
| read_enquiries | enquiries:read |
| read_viewings | viewings:read |
| read_applications | applications:read |
| read_maintenance | maintenance:read |
| update_enquiry_status | enquiries:write |
| propose_viewing_time | viewings:propose_reschedule |
| create_follow_up_draft | marketing:drafts |

Suffixes: tenant `own`; landlord `own_properties`; agent `assigned`;
admin `platform`. For example `viewings:read:own` enables the tenant
viewings tool, and `enquiries:read:own_properties` enables landlord enquiries.
Tenant writes are disabled. Agents can propose viewing changes only; landlord
and admin writes still require the matching permission. The model cannot select
its role or grant itself tools. Haven remains responsible for the key-scope and
user-permission intersection and record ownership on every API operation.
Public available-property search is enabled for every role.

## Supported operations and confirmations

Public property search supports rent/sale, labelled price periods, optional location
and bedroom filters, and pagination. Private reads cover enquiries, viewings,
applications and maintenance. Contact details and sensitive application documents
are omitted from model results. Returned property_page_url values can be used as
links. Exact-bedroom filtering happens on each returned page; the API's total may
include other bedroom counts, so it is not an exact-match count.

Supported writes: enquiry status, viewing reschedule proposal, and saved marketing
or customer-care drafts. No sending messages, approving applications, processing
payments, or managing users/keys is implemented.

1. User asks for a change; agent reads the authorized record first.
2. Python returns the exact proposed payload and `CONFIRM <code>` instruction.
3. User sends that exact confirmation in the same conversation. The latest token
   is used and the operation's stable Idempotency-Key is sent to Haven.
4. If an API attempt fails, retrying the same confirmation retains the same key.
   A successful confirmation replay returns its saved reply without another write.
5. CANCEL clears the proposal; a new ordinary request also clears it.

Sessions are bound to user and active role, with per-conversation concurrency locks.
Permission changes clear private history and pending actions. Sessions expire after
10 minutes idle; restart also loses conversations and pending confirmations. At most
1000 conversations are resident. Completed-confirmation replies retain the latest
100 codes per session. After restart/expiry, check Haven before requesting again
an action whose earlier outcome was uncertain. This version is for a single
instance: shared persistent sessions/idempotency state are needed before scaling
workers or providing durable confirmation recovery. No chat history is written
to disk; OpenAI requests use store=False.

## Verification and remaining staging work

Run `.\.venv\Scripts\python.exe -m unittest discover -v`.
Offline tests cover request authentication, safe validation, roles/permissions,
conversation binding, pagination, delegation headers, write confirmation/retry
and rate-limit handling, plus the existing project tests. Tests mock upstream APIs;
they do not prove Haven permissions or model behavior end to end.

After hosting, test via Haven's real staging proxy:
public search, each role's own/assigned records, another user's guessed ID,
expired delegation, role switching, revoked permissions, paging, write review,
repeated confirmation, 429 and ambiguous budgets such as '40m for a house'.
Use staging test accounts and records for writes. Haven's reported 25/25 suite
is separate from these Python checks and has not been independently rerun here.

## Customer automation roadmap

The current Haven API does not expose an initial viewing-request route or a route
that sends an enquiry reply. The agent therefore cannot truthfully book a first
viewing or deliver a message to a customer yet. The exact backend contract needed
to add those capabilities is in [HAVEN_AGENT_CAPABILITY_REQUEST.md](HAVEN_AGENT_CAPABILITY_REQUEST.md).
