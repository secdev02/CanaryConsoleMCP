import os
import json
import requests
from flask import Flask, request, jsonify, send_from_directory
from anthropic import Anthropic

app = Flask(__name__, static_folder=".")

CANARY_DOMAIN      = os.environ.get("CANARY_DOMAIN", "")
CANARY_AUTH_TOKEN  = os.environ.get("CANARY_AUTH_TOKEN", "")
CANARY_FLOCK_TOKEN = os.environ.get("CANARY_FLOCK_TOKEN", "")
ANTHROPIC_API_KEY  = os.environ.get("ANTHROPIC_API_KEY", "")

anthropic = Anthropic(api_key=ANTHROPIC_API_KEY)

VALID_KINDS = {
    "doc-msword", "msword-macro", "doc-msexcel", "msexcel-macro",
    "pdf-acrobat-reader", "http", "dns", "aws-id", "aws-s3",
    "azure-id", "azure-entra-login", "active-directory-login",
    "cloned-web", "cloned-css", "qr-code", "slack-api", "wireguard",
    "windows-dir", "mysql-dump", "sensitive-cmd", "signed-exe",
    "web-image", "fast-redirect", "slow-redirect", "office365mail", "gmail"
}

KIND_ALIASES = {
    "word":                  "doc-msword",
    "docx":                  "doc-msword",
    "ms-word":               "doc-msword",
    "msword":                "doc-msword",
    "word-doc":              "doc-msword",
    "word-document":         "doc-msword",
    "excel":                 "msexcel-macro",
    "xlsx":                  "msexcel-macro",
    "xlsm":                  "msexcel-macro",
    "ms-excel":              "msexcel-macro",
    "msexcel":               "msexcel-macro",
    "excel-macro":           "msexcel-macro",
    "doc-msexcel":           "msexcel-macro",
    "pdf":                   "pdf-acrobat-reader",
    "acrobat":               "pdf-acrobat-reader",
    "web":                   "http",
    "url":                   "http",
    "web-url":               "http",
    "http-token":            "http",
    "aws":                   "aws-id",
    "aws-key":               "aws-id",
    "aws-credentials":       "aws-id",
    "s3":                    "aws-s3",
    "aws-s3-token":          "aws-s3",
    "azure":                 "azure-id",
    "entra":                 "azure-entra-login",
    "ad":                    "active-directory-login",
    "active-directory":      "active-directory-login",
    "cloned-website":        "cloned-web",
    "clonedsite":            "cloned-web",
    "clone":                 "cloned-web",
    "qr":                    "qr-code",
    "slack":                 "slack-api",
    "slack-token":           "slack-api",
    "wireguard-vpn":         "wireguard",
    "vpn":                   "wireguard",
    "windows-folder":        "windows-dir",
    "windows-directory":     "windows-dir",
    "folder":                "windows-dir",
    "smb":                   "windows-dir",
    "mysql":                 "mysql-dump",
    "database":              "mysql-dump",
    "cmd":                   "sensitive-cmd",
    "command":               "sensitive-cmd",
    "process":               "sensitive-cmd",
    "exe":                   "signed-exe",
    "executable":            "signed-exe",
    "redirect":              "fast-redirect",
    "office365":             "office365mail",
    "o365":                  "office365mail",
    "email":                 "office365mail",
    "smtp":                  "office365mail",
    "network":               "dns",
    "network-canary":        "dns",
    "workstation":           "windows-dir",
    "workstation-tripwire":  "windows-dir",
}

def resolve_kind(kind):
    if not kind:
        return None, "No kind provided"
    k = kind.strip().lower()
    if k in VALID_KINDS:
        return k, None
    if k in KIND_ALIASES:
        return KIND_ALIASES[k], None
    for alias, resolved in KIND_ALIASES.items():
        if alias in k or k in alias:
            return resolved, None
    return None, "Unknown token kind: '" + kind + "'. Valid kinds: " + ", ".join(sorted(VALID_KINDS))


def auth_token():
    return CANARY_FLOCK_TOKEN if CANARY_FLOCK_TOKEN else CANARY_AUTH_TOKEN


def default_flock_id():
    """When using a flock token, fetch the first flock the token can manage."""
    if not CANARY_FLOCK_TOKEN:
        return None
    try:
        result = canary_get("/api/v1/flocks/list")
        flocks = result.get("flocks", {})
        if flocks:
            return next(iter(flocks))
    except Exception:
        pass
    return None


def canary_url(path):
    return "https://" + CANARY_DOMAIN + path


def canary_get(path, params=None):
    p = {"auth_token": auth_token()}
    if params:
        p.update(params)
    r = requests.get(canary_url(path), params=p, timeout=30)
    r.raise_for_status()
    return r.json()


def canary_post(path, data=None):
    d = {"auth_token": auth_token()}
    if data:
        d.update(data)
    r = requests.post(canary_url(path), data=d, timeout=30)
    r.raise_for_status()
    return r.json()


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/status")
def status():
    configured = bool(CANARY_DOMAIN and (CANARY_AUTH_TOKEN or CANARY_FLOCK_TOKEN) and ANTHROPIC_API_KEY)
    if not configured:
        missing = []
        if not CANARY_DOMAIN:      missing.append("CANARY_DOMAIN")
        if not CANARY_AUTH_TOKEN and not CANARY_FLOCK_TOKEN: missing.append("CANARY_AUTH_TOKEN or CANARY_FLOCK_TOKEN")
        if not ANTHROPIC_API_KEY:  missing.append("ANTHROPIC_API_KEY")
        return jsonify({"ok": False, "error": "Missing: " + ", ".join(missing)})
    try:
        result = canary_get("/api/v1/ping")
        key_type = "flock" if CANARY_FLOCK_TOKEN else "global"
        return jsonify({"ok": result.get("result") == "success", "domain": CANARY_DOMAIN, "key_type": key_type})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/flocks")
def list_flocks():
    try:
        result = canary_get("/api/v1/flocks/list")
        flocks = result.get("flocks", [])
        return jsonify({"ok": True, "flocks": [{"id": f["id"], "name": f["name"]} for f in flocks]})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/interpret", methods=["POST"])
def interpret():
    body = request.get_json()
    description = body.get("description", "").strip()
    mode = body.get("mode", "token")

    if not description:
        return jsonify({"ok": False, "error": "No description provided"})

    if mode == "token":
        system_prompt = """You are a Thinkst Canary security engineer assistant.
Parse the user's description and return ONLY valid JSON with no other text, no markdown fences.

If the user asks for multiple tokens, return the multi-token structure. Otherwise return single.

SINGLE TOKEN:
{"kind":"<kind>","memo":"<memo>","summary":"<one sentence>","warnings":[]}

MULTIPLE TOKENS:
{"tokens":[{"kind":"<kind>","memo":"<memo>"},...],"summary":"<one sentence>","warnings":[]}

YOU MUST USE ONLY THESE EXACT KIND STRINGS (copy exactly, no variations):
- doc-msword         Word .docx document
- msexcel-macro      Excel .xlsx / .xlsm spreadsheet or financial model
- pdf-acrobat-reader PDF document
- http               Web URL / web bug
- dns                DNS query / network monitoring
- aws-id             AWS API key or credentials
- aws-s3             AWS S3 bucket token
- azure-id           Azure credentials
- azure-entra-login  Azure AD / Entra login
- active-directory-login  Active Directory login
- cloned-web         Cloned website detection
- cloned-css         CSS cloning detection
- qr-code            QR code
- slack-api          Slack API token
- wireguard          WireGuard VPN config
- windows-dir        Windows folder / SMB share / workstation tripwire
- mysql-dump         MySQL database dump
- sensitive-cmd      Sensitive command / process monitor
- signed-exe         Signed executable
- fast-redirect      Fast URL redirect
- slow-redirect      Slow URL redirect
- office365mail      Office 365 / email token
- gmail              Gmail token

MAPPING RULES:
- Any .docx or Word file -> doc-msword
- Any .xlsx, .xlsm, financial model, spreadsheet -> msexcel-macro
- Any .pdf file -> pdf-acrobat-reader
- AWS keys, credentials, data room access -> aws-id
- Network canary, DNS monitoring -> dns
- Windows folder, SMB share, shared drive, workstation, tripwire -> windows-dir
- QR badge, QR code -> qr-code

The memo should be the realistic filename or description a defender would use.
Return ONLY the JSON, no explanation, no markdown."""

    else:
        system_prompt = """You are a Thinkst Canary security engineer assistant.
Return ONLY valid JSON, no markdown fences.

{"personality":"<personality>","description":"<desc>","summary":"<one sentence>","warnings":[]}

Valid personalities: windows, linux, osx-fileshare, network"""

    try:
        message = anthropic.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            messages=[{"role": "user", "content": description}],
            system=system_prompt
        )
        raw = message.content[0].text.strip()
        raw = raw.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(raw)

        if "tokens" in parsed:
            for t in parsed["tokens"]:
                resolved, err = resolve_kind(t.get("kind", ""))
                if resolved:
                    t["kind"] = resolved
                else:
                    t["_kind_error"] = err
        elif "kind" in parsed:
            resolved, err = resolve_kind(parsed.get("kind", ""))
            if resolved:
                parsed["kind"] = resolved
            else:
                return jsonify({"ok": False, "error": err})

        return jsonify({"ok": True, "result": parsed, "mode": mode})

    except json.JSONDecodeError as e:
        return jsonify({"ok": False, "error": "Failed to parse AI response: " + str(e), "raw": raw})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/deploy/token", methods=["POST"])
def deploy_token():
    body = request.get_json()
    raw_kind = body.get("kind", "")
    memo     = body.get("memo", "")
    flock_id = body.get("flock_id") or None

    kind, err = resolve_kind(raw_kind)
    if not kind:
        return jsonify({"ok": False, "error": err})
    if not memo:
        return jsonify({"ok": False, "error": "memo is required"})

    flock_id = flock_id or default_flock_id()

    try:
        data = {"kind": kind, "memo": memo}
        if flock_id:
            data["flock_id"] = flock_id
        result = canary_post("/api/v1/canarytoken/create", data=data)
        if result.get("result") != "success":
            return jsonify({"ok": False, "error": result.get("message", "Unknown API error"), "api_result": result})
        token = result.get("canarytoken", {})
        return jsonify({"ok": True, "token_id": token.get("canarytoken"), "kind": token.get("kind"), "url": token.get("url"), "hostname": token.get("hostname"), "memo": token.get("memo")})
    except requests.HTTPError as e:
        body_text = e.response.text if e.response else str(e)
        return jsonify({"ok": False, "error": "HTTP " + str(e.response.status_code) + ": " + body_text})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/deploy/tokens/batch", methods=["POST"])
def deploy_tokens_batch():
    body     = request.get_json()
    tokens   = body.get("tokens", [])
    flock_id = body.get("flock_id") or None

    results = []
    errors  = []

    flock_id = flock_id or default_flock_id()

    for t in tokens:
        raw_kind = t.get("kind", "")
        memo     = t.get("memo", "")
        kind, kind_err = resolve_kind(raw_kind)

        if not kind:
            errors.append({"kind": raw_kind, "memo": memo, "error": kind_err})
            continue

        try:
            data = {"kind": kind, "memo": memo}
            if flock_id:
                data["flock_id"] = flock_id
            result = canary_post("/api/v1/canarytoken/create", data=data)
            if result.get("result") == "success":
                token = result.get("canarytoken", {})
                results.append({"ok": True, "token_id": token.get("canarytoken"), "kind": token.get("kind"), "memo": token.get("memo"), "url": token.get("url")})
            else:
                errors.append({"kind": kind, "memo": memo, "error": result.get("message", "Unknown API error")})
        except requests.HTTPError as e:
            body_text = e.response.text if e.response else str(e)
            errors.append({"kind": kind, "memo": memo, "error": "HTTP " + str(e.response.status_code) + ": " + body_text[:200]})
        except Exception as e:
            errors.append({"kind": kind, "memo": memo, "error": str(e)})

    return jsonify({"ok": True, "deployed": results, "errors": errors})


@app.route("/api/deploy/bird", methods=["POST"])
def deploy_bird():
    body        = request.get_json()
    device_id   = body.get("device_id")
    personality = body.get("personality")
    description = body.get("description")

    if not device_id or not personality:
        return jsonify({"ok": False, "error": "device_id and personality are required"})

    try:
        result = canary_post("/api/v1/device/configure_personality", data={"node_id": device_id, "personality": personality})
        if result.get("result") != "success":
            return jsonify({"ok": False, "error": result.get("message", "Unknown error")})
        if description:
            info = canary_get("/api/v1/device/info", params={"node_id": device_id})
            update_tag = info.get("device", {}).get("update_tag")
            if update_tag:
                canary_post("/api/v1/device/update", data={"node_id": device_id, "update_tag": update_tag, "device.desc": description})
        return jsonify({"ok": True, "device_id": device_id, "personality": personality})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/devices")
def list_devices():
    try:
        result = canary_get("/api/v1/devices/all")
        devices = result.get("devices", [])
        return jsonify({"ok": True, "devices": [{"id": d.get("id"), "name": d.get("name"), "live": d.get("live")} for d in devices]})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


if __name__ == "__main__":
    print("Canary Deploy UI running at http://0.0.0.0:5000")
    app.run(host="0.0.0.0", port=5000, debug=False)