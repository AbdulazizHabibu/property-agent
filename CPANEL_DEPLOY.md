# cPanel deployment through Setup Python App

This deployment uses Passenger's WSGI interface and `a2wsgi` to run the existing
FastAPI service. It does not start Uvicorn directly. Keep the current Render
service active until the cPanel health check succeeds.

## Create the Python application

In cPanel, open **Setup Python App** and choose **Create Application**:

- Python version: **3.11.18**
- Application root: `haven-agent`
- Application URL: select the dedicated agent subdomain, for example
  `agent.name.ng`, with no URL path unless you deliberately want one
- Application startup file: `passenger_wsgi.py`
- Application entry point: `application`

Create the application. cPanel will show its application-root path and virtual
environment path. Keep that page open.

## Upload and install

1. Download `property-agent-cpanel.zip` from this project release package.
2. In cPanel **File Manager**, open the newly created application root. Upload
   the ZIP there, then use **Extract**. The root must contain `service.py`,
   `passenger_wsgi.py`, and `requirements.txt` directly; do not leave them in a
   second nested folder.
3. Use the app's **Run Pip Install** button if shown, or cPanel **Terminal**,
   to install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

   Run this only after activating the virtual-environment command cPanel shows
   for this application. Do not install packages into the server's global Python.

## Environment variables

Set these in the application environment-variable section. Use actual values
there only; do not upload `.env` and do not place secrets in the repository.

```text
OPENAI_API_KEY=<your OpenAI API key>
HAVEN_AGENT_API_KEY=<Haven staging Agent key>
AI_ASSISTANT_SHARED_SECRET=<same value configured on Haven backend>
HAVEN_AGENT_BASE_URL=https://haven-rentals-api-1.onrender.com/api/v1/agent
```

Restart the application from Setup Python App after changing environment
variables, files, or dependencies.

## Verify and hand off

Visit:

```text
https://agent.name.ng/health
```

It must return:

```json
{"status":"ok"}
```

Only after that works should Haven's backend use:

```text
AI_ASSISTANT_URL=https://agent.name.ng/chat
```

The first guest request should then return a JSON object with `reply`.

## Limitations

Shared cPanel hosts may impose request timeouts and may restart idle Passenger
workers. This deployment is suitable for staging. It does not guarantee the
always-on behavior of a managed service or VPS. Chat state and pending
confirmations are in memory and disappear if Passenger restarts the worker.

If the host refuses `a2wsgi` installation, does not expose a package installer,
or times out ordinary OpenAI requests, it cannot host this agent reliably.

When a Passenger startup error occurs, inspect
`haven-agent/passenger_startup_error.log` in File Manager. This private file is
for cPanel troubleshooting; do not make it publicly accessible or share secrets
from it.
