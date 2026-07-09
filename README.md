# Canary Console MCP Server

An MCP (Model Context Protocol) server for the [Thinkst Canary Console API](https://docs.canary.tools/guide/getting-started.html). It exposes your Canary Console as a set of tools that any MCP-compatible client (e.g. Claude Desktop) can call in natural language.

> **Official API Reference:** [docs.canary.tools](https://docs.canary.tools)
> **Knowledge Base:** [help.canary.tools](https://help.canary.tools)

---

## Prerequisites

- A Thinkst Canary Console with the API enabled (see [Enabling the API](#enabling-the-api))
- One of:
  - **Docker** (recommended) -- Docker Engine 20.10+ or Docker Desktop
  - **Python** -- Python 3.8+ with `pip install mcp requests`

---

## Enabling the API

Before using this server you need to enable the API on your Console and generate an API key.

1. Log in to your Console.
2. Click the **Gear Icon** and select **Global Settings**.
3. Click **API** in the left menu, then click **Enable API**.
4. Click **+** to create a new API key and choose a key type (see [API Key Types](#api-key-types)).
5. Copy the **Domain Hash** and the **Auth Token**.

Full instructions are available in the [Thinkst knowledge base article](https://help.canary.tools/hc/en-gb/articles/360012727537-How-does-the-API-work).

### API Key Types

| Type | Permissions |
|------|-------------|
| Read-Only | View data across the Console only |
| Analyst | View data, acknowledge/unacknowledge/delete incidents |
| Admin | Full access -- configure Birds, create tokens, manage users, etc. |

For most operations in this MCP server you will need an **Admin** key. A **Read-Only** key is sufficient for list and query tools. Thinkst recommends using separate keys for different operations (e.g. a dedicated Analyst key for your SIEM integration). See the [API settings docs](https://docs.canary.tools/console-settings/api) for more.

> **Security note:** The Console API enforces TLS 1.2 or higher. Connections using TLS 1.1 or lower will be rejected.

---

## Configuration

Set the following environment variables before starting the server:

```bash
export CANARY_DOMAIN="abc123.canary.tools"   # full domain including .canary.tools
export CANARY_AUTH_TOKEN="your-auth-token"
export CANARY_FLOCK_TOKEN=""                 # optional, see below
export ANTHROPIC_API_KEY="sk-ant-..."        # required for the web UI only
```

`CANARY_DOMAIN` is the full domain of your Console -- include `.canary.tools`. For example, if your Console is at `https://abc123.canary.tools`, set `CANARY_DOMAIN=abc123.canary.tools`.

**Flock tokens:** If `CANARY_FLOCK_TOKEN` is set it takes priority over `CANARY_AUTH_TOKEN` for all API calls. Flock tokens require a `flock_id` on every write operation (token creation, device config). The web UI resolves this automatically -- it fetches the flock list and injects the correct ID. For the MCP server, pass `flock_id` explicitly to any tool that accepts it.

You can verify your credentials with a quick ping before launching the server:

```bash
curl "https://abc123.canary.tools/api/v1/ping?auth_token=YOUR_TOKEN"
# Expected: {"result": "success"}
```

See the [Getting Started guide](https://docs.canary.tools/guide/getting-started.html#hello-console) for more on the ping test.

---

## Running the Server

### Option 1 -- Docker Compose (recommended)

Create a `.env` file in the project root:

```bash
# Required: the hash before .canary.tools in your Console URL
# e.g. https://abc123.canary.tools -> CANARY_DOMAIN=abc123.canary.tools
CANARY_DOMAIN=abc123.canary.tools

# Required: Global Admin API key from Console > Global Settings > API
CANARY_AUTH_TOKEN=your-auth-token

# Optional: flock-scoped API key. If set, takes priority over CANARY_AUTH_TOKEN.
# Flock tokens require a flock_id on every API call -- the web UI handles this automatically.
CANARY_FLOCK_TOKEN=

# Required only for the web UI (canary-ui/server.py)
ANTHROPIC_API_KEY=your-anthropic-api-key
```

Then build and start the server:

```bash
docker compose up --build -d
```

View logs:

```bash
docker compose logs -f
```

Stop the server:

```bash
docker compose down
```

> The compose file uses `restart: unless-stopped`, so the server will come back up automatically after a reboot. It will not restart if you stop it manually with `docker compose down`.

### Option 2 -- Docker (standalone)

```bash
docker build -t canary-mcp .

docker run --rm \
  -e CANARY_DOMAIN="abc123" \
  -e CANARY_AUTH_TOKEN="your-auth-token" \
  canary-mcp
```

Or pass the `.env` file directly:

```bash
docker run --rm --env-file .env canary-mcp
```

### Option 3 -- Python (no Docker)

```bash
pip install mcp requests

export CANARY_DOMAIN="abc123"
export CANARY_AUTH_TOKEN="your-auth-token"

python canary_console_mcp.py
```

### Security note

Never commit your `.env` file or pass credentials as build arguments -- they would be baked into the image layer history. Always inject secrets at runtime via `--env-file` or `-e`. Add `.env` to your `.gitignore`:

```bash
echo ".env" >> .gitignore
```

The server communicates over `stdio` in JSON-RPC format and is ready for connections from any MCP client once running.

---

## Web UI (canary-ui)

A browser-based interface for deploying Birds and Canarytokens using plain English descriptions. Powered by the Anthropic API -- describe what you want and it interprets your intent, previews the deployment, then executes it.

### Setup

```
canary-ui/
├── Dockerfile
├── docker-compose.yml
├── index.html
├── requirements.txt
└── server.py
```

Create a `.env` inside `canary-ui/`:

```bash
CANARY_DOMAIN=abc123.canary.tools
CANARY_AUTH_TOKEN=your-global-admin-token
CANARY_FLOCK_TOKEN=                         # optional
ANTHROPIC_API_KEY=sk-ant-...
```

Build and run:

```bash
cd canary-ui
docker compose up --build -d
```

Open `http://localhost:5000`.

### Flock token behaviour

When `CANARY_FLOCK_TOKEN` is set the web UI uses it for all Canary API calls. Flock tokens require a `flock_id` on every token creation request. The UI handles this in two ways:

1. **Flock dropdown** -- flocks load when you click the dropdown (lazy load). Select the correct flock before deploying.
2. **Auto-inject** -- if no flock is selected, `server.py` calls `/api/v1/flocks/list` and injects the first flock the token can manage automatically.

### Supported token kinds

The AI maps natural language to the correct API kind. Common mappings:

| Description | Kind used |
|-------------|-----------|
| Word / .docx document | `doc-msword` |
| Excel / .xlsx / .xlsm / financial model | `msexcel-macro` |
| PDF document | `pdf-acrobat-reader` |
| AWS credentials / data room access | `aws-id` |
| DNS / network monitoring | `dns` |
| Windows folder / SMB share / workstation tripwire | `windows-dir` |
| QR code / badge access | `qr-code` |
| Slack API key | `slack-api` |
| WireGuard VPN | `wireguard` |

If the AI returns an unrecognised kind string, `server.py` resolves it via a 40-entry alias map before sending to the API.

### Batch deployment

Describe multiple tokens in one prompt and the UI deploys them all in one click:

> "Create several tokens for a law firm working on a merger"

The AI generates a realistic set of tokens (Word docs, PDFs, AWS credentials, DNS, Windows folder) and the Deploy button shows the count. Results display per-token with the token ID and any errors inline.

---

## Troubleshooting

### 404 on `/api/v1/canarytoken/create`

The auth token in your `.env` is wrong or not being picked up. Verify with curl:

```bash
curl "https://YOUR_DOMAIN/api/v1/ping?auth_token=YOUR_TOKEN"
# Expected: {"result":"success"}
```

Then check the container has the right value:

```bash
docker compose exec canary-ui env | grep CANARY
```

If the token is correct but 404 persists, check `CANARY_DOMAIN` includes `.canary.tools` -- e.g. `abc123.canary.tools`, not just `abc123`.

### "Please specify a flock_id that you can manage"

You are using a flock-scoped `CANARY_FLOCK_TOKEN`. Flock tokens require a `flock_id` on every write. Solutions:

1. Select a flock from the dropdown in the web UI before deploying.
2. Let the web UI auto-inject -- it calls `/api/v1/flocks/list` and uses the first result.
3. Switch to your global `CANARY_AUTH_TOKEN` and leave `CANARY_FLOCK_TOKEN` blank.

Get your flock IDs:

```bash
curl "https://YOUR_DOMAIN/api/v1/flocks/list?auth_token=YOUR_TOKEN"
```

### Container starts but port is not reachable

Flask must bind to `0.0.0.0`, not `127.0.0.1`. Check the last line of `server.py`:

```python
app.run(host="0.0.0.0", port=5000, debug=False)
```

And confirm `docker-compose.yml` maps the port:

```yaml
ports:
  - "5000:5000"
```

### Environment variables not picked up after editing `.env`

Docker Compose does not hot-reload environment variables. After any `.env` change:

```bash
docker compose down && docker compose up -d
```

A rebuild (`--build`) is only needed if you change `server.py`, `index.html`, or `requirements.txt`.

---

## Tools Reference

### Bird (Device) Management

Birds are the Canary honeypots deployed on your network. The underlying API docs for Bird operations are at [docs.canary.tools/bird-management](https://docs.canary.tools/bird-management/queries).

| Tool | Description |
|------|-------------|
| `list_devices()` | List all paired Birds with status, IP, personality, and uptime |
| `get_device_info(device_id?, device_name?)` | Get full device details. Accepts either the node ID or a name substring |
| `get_device_settings(device_id?, device_name?)` | Get the current configuration settings object for a Bird |
| `update_device_description(device_id, description)` | Update a Bird's description field |
| `update_device_setting(device_id, setting_key, value)` | Update a single setting using dot notation, e.g. `smb.enabled` |
| `update_device_settings(device_id, settings)` | Update multiple settings at once by passing a nested dict |
| `configure_device_personality(device_id, personality)` | Set Bird personality: `windows`, `linux`, `osx-fileshare`, or `network` |
| `configure_device_from_prompt(prompt)` | Natural language configuration, e.g. `"Configure my Canary01 as a Windows file server"` |
| `reboot_device(device_id)` | Initiate a reboot of the specified Bird |

**Personalities** control which services and banners the Bird presents. See the [Personalities docs](https://docs.canary.tools/bird-management/personalities) for the full list of service options available per personality.

---

### Flock Management

Flocks are logical groups of Birds and tokens. See [docs.canary.tools/flocks](https://docs.canary.tools/flocks/queries).

| Tool | Description |
|------|-------------|
| `list_flocks()` | List all Flocks with name, note, and device count |

Flock IDs take the form `flock:default` or `flock:<uuid>`. Pass a `flock_id` to any token or incident tool to scope results to a specific Flock.

---

### Canarytoken Management

Canarytokens are tripwire files, links, and credentials that alert you when accessed. Full API docs are at [docs.canary.tools/canarytokens/actions](https://docs.canary.tools/canarytokens/actions).

#### Querying Tokens

| Tool | Description |
|------|-------------|
| `list_canarytokens(flock_id?, limit?)` | List all tokens using cursor pagination. Auto-walks all pages |
| `get_canarytoken(token_id)` | Fetch details for a single token by ID |
| `get_canarytokens_summary()` | Summary of token counts grouped by type |
| `list_token_types()` | Live list of all supported token kinds from the API |

Token listing uses `GET /api/v1/canarytokens/paginate` with cursor-based pagination. The `cursor` field returned in each response points to the next page -- the `list_canarytokens` tool handles this automatically.

#### Creating Tokens

All token creation goes through `POST /api/v1/canarytoken/create`. The `kind` parameter determines the token type. Retrieve a current list of all supported kinds by calling `list_token_types()` or via the [API docs](https://docs.canary.tools/canarytokens/actions#list-kinds-of-canarytokens).

**Generic create tool:**

```
create_canarytoken(kind, memo, flock_id?, custom_domain?, browser_redirect_url?, cloned_web?, process_name?, skip_create_if_exists?)
```

**Convenience tools for common kinds:**

| Tool | Token Kind | Notes |
|------|-----------|-------|
| `create_word_token(memo)` | `doc-msword` | Downloads `.docx` automatically |
| `create_word_macro_token(memo)` | `msword-macro` | Downloads `.docx` automatically |
| `create_excel_token(memo)` | `msexcel-macro` | Downloads `.xlsx` automatically |
| `create_pdf_token(memo)` | `pdf-acrobat-reader` | Downloads `.pdf` automatically |
| `create_http_token(memo)` | `http` | Web Bug URL (was `web` in older API versions) |
| `create_dns_token(memo)` | `dns` | DNS query tripwire |
| `create_aws_token(memo)` | `aws-id` | AWS API key credentials |
| `create_qr_token(memo, redirect_url?)` | `qr-code` | Optional redirect after scan |
| `create_cloned_web_token(memo, cloned_web)` | `cloned-web` | Monitors a domain for cloning (was `clonedsite` in older API versions) |
| `create_slack_token(memo)` | `slack-api` | Slack API key |
| `create_wireguard_token(memo)` | `wireguard` | WireGuard VPN config |
| `create_windows_dir_token(memo)` | `windows-dir` | Windows Folder token |
| `create_sensitive_cmd_token(memo, process_name)` | `sensitive-cmd` | Monitors a named process |

**Natural language creation:**

```
create_token_from_prompt("Create a Word document token called 'Q3 Budget'")
```

The prompt tool infers the token kind from keywords and auto-downloads file-based tokens to the output directory.

> **Tip:** Use `skip_create_if_exists=True` on `create_canarytoken` to avoid duplicates. When enabled, if a token already exists with matching `flock`, `memo`, and `kind` the existing token is returned instead. See [Thinkst's deduplication docs](https://help.canary.tools/hc/en-gb/articles/36773376608029) for which kinds support this.

#### Managing Tokens

| Tool | Description |
|------|-------------|
| `set_token_enabled(token_id, enabled)` | Enable or disable a token |
| `update_token_memo(token_id, memo)` | Update the memo on an existing token |
| `update_token_redirect_url(token_id, redirect_url)` | Set a redirect URL (for `fast-redirect`, `slow-redirect`, `qr-code`) |
| `remove_token_redirect_url(token_id)` | Remove the redirect URL from a token that supports optional redirects |
| `download_token_file(token_id, output_dir, filename_hint?)` | Download the file for a file-based token |
| `delete_canarytoken(token_id, clear_incidents?)` | Delete a token. Set `clear_incidents=True` to remove associated incidents first |

> **Note on deletion:** You must delete all incidents on a token before deleting the token itself, or pass `clear_incidents=True`. See the [delete docs](https://docs.canary.tools/canarytokens/actions#delete-canarytoken).

---

### Token Factory

Factories allow bulk token generation from a pre-authorised template. See [docs.canary.tools/canarytokens/factory](https://docs.canary.tools/canarytokens/factory).

| Tool | Description |
|------|-------------|
| `list_token_factories()` | List all existing factories |
| `list_factory_token_types()` | List token types available for factory creation |
| `create_token_factory(factory_auth, flock_id?, memo?, kind?)` | Create a new factory |
| `create_tokens_from_factory(factory_auth, count, memo?, kind?)` | Mint multiple tokens from a factory |
| `download_factory_tokens(factory_auth, output_dir, filename?)` | Download all factory tokens as a ZIP archive |
| `delete_token_factory(factory_auth)` | Delete a factory |

---

### Incident Management

Incidents are alerts triggered when a Bird or Canarytoken is accessed. Full API docs are at [docs.canary.tools/incidents](https://docs.canary.tools/incidents/actions).

#### Querying Incidents

| Tool | Description |
|------|-------------|
| `list_incidents(incidents_since?, limit?, node_id?, flock_id?, newer_than?, older_than?)` | List all incidents with optional filters |
| `list_unacknowledged_incidents(node_id?, flock_id?, incidents_since?, limit?)` | List only unacknowledged incidents |
| `list_acknowledged_incidents(node_id?, flock_id?, incidents_since?, limit?)` | List only acknowledged incidents |
| `search_incidents(filter_str?, filter_logtypes?, node_id?, flock_id?, filter_incident_state?, newer_than?, older_than?, limit?)` | Full-text or logtype search across incidents |
| `get_incident_details(incident_id)` | Get all details for a single incident |
| `get_incident_source_history(src_ip, flock_id?)` | Get incident history for a specific source IP address |

**Polling for new incidents:**

For SIEM integrations or polling loops, pass `incidents_since` as an integer `updated_id` (not a timestamp). The response includes `max_updated_id` -- store this value and pass it as `incidents_since` on the next poll to receive only new incidents since your last check.

**Date filtering:**

`newer_than` and `older_than` accept timestamps in `yyyy-mm-dd-hh:mm:ss` format.

**Searching by logtype:**

Pass a comma-separated list of logtypes to `filter_logtypes`, e.g. `"smb,ftp,ssh"`. Set `filter_incident_state` to `"all"`, `"unacknowledged"` (default), or `"acknowledged"`.

#### Managing Incidents

| Tool | Description |
|------|-------------|
| `acknowledge_incident(incident_id)` | Acknowledge a single incident |
| `unacknowledge_incident(incident_id)` | Unacknowledge a single incident |
| `delete_incident(incident_id)` | Delete a single incident |
| `bulk_acknowledge_incidents(node_id?, flock_id?, src_host?, older_than?, filter_str?, filter_logtypes?)` | Acknowledge all matching incidents. At least one filter is required |
| `bulk_delete_incidents(node_id?, flock_id?, src_host?, older_than?, filter_str?, filter_logtypes?, include_unacknowledged?)` | Delete matching incidents. Targets acknowledged incidents unless `include_unacknowledged=True` |

> **Common pattern -- backup then clear:** Use `list_acknowledged_incidents` to export, then `bulk_delete_incidents` to clear. See [Thinkst's Backup and Clear example](https://docs.canary.tools/common-tasks/incidents).

---

## Examples

### Verify Connectivity

```python
# Via the MCP client -- or directly:
list_devices()
```

This calls `GET /api/v1/devices/all`. If it returns an empty list rather than an error your credentials are valid.

### Deploy a Word Document Token

```python
result = create_word_token(memo="Finance share - Q3 Budget DRAFT")
# result["file_path"] contains the path to the downloaded .docx
```

The downloaded file is a genuine `.docx` that fires an alert via `GET /api/v1/canarytoken/download` the moment it is opened.

### Natural Language Token Creation

```python
create_token_from_prompt("Make a PDF token called 'Employee Handbook 2025'")
create_token_from_prompt("Create a DNS token for monitoring the dev subnet")
create_token_from_prompt("Generate an AWS key token 'Prod AWS creds backup'")
```

### Poll for New Incidents (SIEM Integration Pattern)

```python
# First poll -- get everything
result = list_incidents(limit=500)
last_updated_id = result["max_updated_id"]

# Subsequent polls -- only new incidents
result = list_incidents(incidents_since=last_updated_id, limit=500)
last_updated_id = result["max_updated_id"]
```

### Acknowledge All Incidents from a Source IP

```python
bulk_acknowledge_incidents(src_host="192.168.1.50")
```

### Clear Old Acknowledged Incidents

```python
bulk_delete_incidents(older_than="2025-01-01-00:00:00")
```

### Configure a Bird from Natural Language

```python
configure_device_from_prompt("Configure my Canary01 as a Linux SSH server")
configure_device_from_prompt('Set up the bird named FileServer01 as a Windows file server with description "Finance file share"')
```

---

## Terminology

| Term | Meaning |
|------|---------|
| Bird | A physical or virtual Canary honeypot device |
| Flock | A logical group of Birds and tokens |
| Canarytoken | A file, URL, or credential that alerts when accessed |
| Incident | An alert triggered by a Bird or Canarytoken interaction |
| Domain Hash | The unique identifier for your Console (`abc123` in `abc123.canary.tools`) |
| Auth Token | Your API key |
| update_tag | A version tag required when writing device settings (fetched automatically) |
| Factory | A template for bulk-minting Canarytokens |

Full terminology reference: [docs.canary.tools/guide/terminology](https://docs.canary.tools/guide/terminology)

---

## Further Reading

- [Canary API Getting Started](https://docs.canary.tools/guide/getting-started.html)
- [Full Endpoint List](https://docs.canary.tools/guide/list-of-endpoints)
- [Canarytoken Actions](https://docs.canary.tools/canarytokens/actions)
- [Incident Actions](https://docs.canary.tools/incidents/actions)
- [Bird Management](https://docs.canary.tools/bird-management/operations)
- [Flock Settings](https://docs.canary.tools/flocks-settings/overview)
- [Python API Wrapper (canarytools)](https://canarytools.readthedocs.io/)
- [Thinkst Canary Utils (community scripts)](https://github.com/thinkst/canary-utils)

### Example Usage 


<img width="870" height="843" alt="Screenshot 2026-07-08 at 6 35 03 PM" src="https://github.com/user-attachments/assets/9e7f5be3-ab63-4872-9083-74035860229f" />

<img width="816" height="655" alt="Screenshot 2026-07-08 at 6 35 48 PM" src="https://github.com/user-attachments/assets/b0f54f13-77a2-488d-8679-1e88be3f9157" />

