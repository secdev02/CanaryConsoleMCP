import os
import sys
import json
import pathlib
import requests
import re
from datetime import datetime
from typing import Optional, Dict, Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("canary-console-mcp", json_response=True)

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def _log(message: str) -> None:
    """Log to stderr (stdout is reserved for JSON-RPC)"""
    print("[" + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "] " + message, file=sys.stderr)

def _must_env(name: str) -> str:
    """Get required environment variable or raise error"""
    v = os.environ.get(name, "").strip()
    if not v:
        raise RuntimeError("Missing required env var: " + name)
    return v

def _base_url() -> str:
    """Get base URL from environment"""
    domain = _must_env("CANARY_DOMAIN")
    url = "https://" + domain
    _log("Using Canary Console: " + url)
    return url

def _auth_token() -> str:
    """Get auth token from environment"""
    token = _must_env("CANARY_AUTH_TOKEN")
    _log("Auth token loaded (length: " + str(len(token)) + ")")
    return token

def _api_call(method: str, path: str, data: Optional[Dict] = None, params: Optional[Dict] = None) -> Dict:
    """Generic API call handler"""
    url = _base_url() + path
    _log(method + " " + url)

    kwargs = {"timeout": 60 if "download" in path else 30}
    if method == "POST":
        kwargs["data"] = data or {}
        resp = requests.post(url, **kwargs)
    elif method == "DELETE":
        kwargs["data"] = data or {}
        resp = requests.delete(url, **kwargs)
    else:
        kwargs["params"] = params or {}
        resp = requests.get(url, **kwargs)

    _log("Response status: " + str(resp.status_code))

    try:
        result = resp.json()
        _log("Response result: " + result.get("result", "unknown"))
        return result
    except Exception as e:
        _log("ERROR: Non-JSON response: " + str(e))
        raise RuntimeError("Non-JSON response from " + url + ": HTTP " + str(resp.status_code) + " " + resp.text[:500])

def _get_bytes(path: str, params: Dict) -> bytes:
    """Download binary content"""
    url = _base_url() + path
    _log("GET " + url + " (binary)")
    resp = requests.get(url, params=params, allow_redirects=True, timeout=60)

    if not resp.ok:
        raise RuntimeError("Download failed: HTTP " + str(resp.status_code) + " " + resp.text[:500])

    _log("Downloaded " + str(len(resp.content)) + " bytes")
    return resp.content

def _safe_filename(name: str) -> str:
    """Sanitize filename"""
    return "".join(ch if ch.isalnum() or ch in " ._-()+[]" else "_" for ch in name)[:180]

def _format_value(value: Any) -> str:
    """Format value for API"""
    if isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)

def _find_device(device_id: Optional[str] = None, device_name: Optional[str] = None) -> str:
    """Find device ID by name or return provided ID"""
    if device_id:
        return device_id
    if not device_name:
        raise RuntimeError("Must specify either device_id or device_name")

    devices = list_devices()["devices"]
    for device in devices:
        if device["name"] and device_name.lower() in device["name"].lower():
            return device["id"]

    raise RuntimeError("Device '" + device_name + "' not found")

def _get_update_tag(device_id: str) -> str:
    """Get update_tag for device"""
    result = _api_call("GET", "/api/v1/device/info", params={
        "auth_token": _auth_token(),
        "node_id": device_id
    })
    if result.get("result") != "success":
        raise RuntimeError("Failed to get device info: " + str(result.get("message")))
    return result["device"]["update_tag"]

def _flatten_dict(d: Dict, parent_key: str = "") -> Dict:
    """Flatten nested dict to dot notation"""
    items = []
    for k, v in d.items():
        new_key = (parent_key + "." + k) if parent_key else k
        if isinstance(v, dict):
            items.extend(_flatten_dict(v, new_key).items())
        elif isinstance(v, list):
            items.append((new_key, json.dumps(v)))
        else:
            items.append((new_key, _format_value(v)))
    return dict(items)

# ============================================================================
# DEVICE MANAGEMENT
# ============================================================================

@mcp.tool()
def list_devices() -> Dict:
    """List all Canary devices (Birds)"""
    _log("=" * 60)
    _log("LISTING ALL DEVICES")

    result = _api_call("GET", "/api/v1/devices/all", params={"auth_token": _auth_token()})
    if result.get("result") != "success":
        raise RuntimeError("List devices failed: " + str(result.get("message", result)))

    devices = result.get("devices", [])
    _log("Found " + str(len(devices)) + " devices")

    device_list = [{
        "id": d.get("id"),
        "name": d.get("name"),
        "description": d.get("description"),
        "personality": d.get("personality"),
        "ip_address": d.get("ip_address"),
        "live": d.get("live"),
        "mac_address": d.get("mac"),
        "uptime": d.get("uptime")
    } for d in devices]

    return {"count": len(device_list), "devices": device_list}

@mcp.tool()
def get_device_info(device_id: Optional[str] = None, device_name: Optional[str] = None) -> Dict:
    """Get detailed device information"""
    device_id = _find_device(device_id, device_name)
    _log("Getting info for device: " + device_id)

    result = _api_call("GET", "/api/v1/device/info", params={
        "auth_token": _auth_token(),
        "node_id": device_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Get device info failed: " + str(result.get("message", result)))

    return {"device_id": device_id, "device": result.get("device", {}), "raw_response": result}

@mcp.tool()
def configure_device_personality(device_id: str, personality: str) -> Dict:
    """
    Configure device personality.
    Options: windows, linux, osx-fileshare, network
    """
    _log("Configure personality: " + device_id + " -> " + personality)

    result = _api_call("POST", "/api/v1/device/configure_personality", data={
        "auth_token": _auth_token(),
        "node_id": device_id,
        "personality": personality
    })

    if result.get("result") != "success":
        raise RuntimeError("Configure personality failed: " + str(result.get("message", result)))

    _log("Personality configured successfully!")
    return {"device_id": device_id, "personality": personality, "status": "success", "raw_response": result}

@mcp.tool()
def update_device_description(device_id: str, description: str) -> Dict:
    """Update device description"""
    _log("Update description: " + device_id)

    update_tag = _get_update_tag(device_id)
    result = _api_call("POST", "/api/v1/device/update", data={
        "auth_token": _auth_token(),
        "node_id": device_id,
        "update_tag": update_tag,
        "device.desc": description
    })

    if result.get("result") != "success":
        raise RuntimeError("Description update failed: " + str(result.get("message", result)))

    _log("Description updated successfully!")
    return {"device_id": device_id, "description": description, "status": "success", "raw_response": result}

@mcp.tool()
def reboot_device(device_id: str) -> Dict:
    """Reboot a Canary device"""
    _log("Rebooting device: " + device_id)

    result = _api_call("POST", "/api/v1/device/reboot", data={
        "auth_token": _auth_token(),
        "node_id": device_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Reboot failed: " + str(result.get("message", result)))

    _log("Device reboot initiated!")
    return {"device_id": device_id, "status": "rebooting", "raw_response": result}

@mcp.tool()
def configure_device_from_prompt(prompt: str) -> Dict:
    """
    Configure a Canary device from natural language.
    Example: "Configure my Canary01 as a Windows file server"
    """
    _log("Configure from prompt: " + prompt)

    patterns = [
        r"\bmy\s+(\S+)",
        r"\b(?:device|canary|bird)\s+(?:named|called)\s+(\S+)",
        r"\b(Canary\w+)"
    ]
    device_name = None
    for pattern in patterns:
        match = re.search(pattern, prompt, re.IGNORECASE)
        if match:
            device_name = match.group(1)
            break

    if not device_name:
        raise RuntimeError("Could not identify device name in prompt")

    device_id = _find_device(device_name=device_name)
    _log("Found device ID: " + device_id)

    prompt_lower = prompt.lower()
    personality_map = {
        "windows": ["windows", "win", "smb", "file server", "fileshare", "cifs"],
        "osx-fileshare": ["mac", "osx", "apple", "macos"],
        "linux": ["linux", "unix", "ssh"],
        "network": ["network", "cisco", "router", "switch"]
    }

    personality = "windows"
    for p, keywords in personality_map.items():
        if any(word in prompt_lower for word in keywords):
            personality = p
            break

    _log("Inferred personality: " + personality)
    result = configure_device_personality(device_id, personality)

    desc_match = re.search(r'description\s+["\']([^"\']+)["\']', prompt, re.IGNORECASE)
    if desc_match:
        description = desc_match.group(1)
        update_device_description(device_id, description)
        result["description_updated"] = True
        result["description"] = description

    return result

@mcp.tool()
def get_device_settings(device_id: Optional[str] = None, device_name: Optional[str] = None) -> Dict:
    """Get all device configuration settings"""
    device_id = _find_device(device_id, device_name)
    _log("Getting settings for: " + device_id)

    result = _api_call("GET", "/api/v1/device/info", params={
        "auth_token": _auth_token(),
        "node_id": device_id,
        "settings": "true"
    })

    if result.get("result") != "success":
        raise RuntimeError("Get settings failed: " + str(result.get("message", result)))

    device = result.get("device", {})
    return {
        "device_id": device_id,
        "device_name": device.get("name"),
        "settings": device.get("settings", {}),
        "update_tag": device.get("update_tag")
    }

@mcp.tool()
def update_device_settings(device_id: str, settings: Dict) -> Dict:
    """Update full device settings object"""
    _log("Updating settings for: " + device_id)

    update_tag = _get_update_tag(device_id)
    payload = {
        "auth_token": _auth_token(),
        "node_id": device_id,
        "update_tag": update_tag
    }
    payload.update(_flatten_dict(settings))

    result = _api_call("POST", "/api/v1/device/update", data=payload)
    if result.get("result") != "success":
        raise RuntimeError("Settings update failed: " + str(result.get("message", result)))

    _log("Settings updated successfully!")
    return {"device_id": device_id, "status": "success", "settings_updated": len(settings), "raw_response": result}

@mcp.tool()
def update_device_setting(device_id: str, setting_key: str, value: Any) -> Dict:
    """
    Update single device setting using dot notation.
    Examples: 'device.name', 'ssh.instances.0.enabled', 'smb.enabled'
    """
    _log("Update setting: " + device_id + " -> " + setting_key + " = " + str(value))

    update_tag = _get_update_tag(device_id)
    result = _api_call("POST", "/api/v1/device/update", data={
        "auth_token": _auth_token(),
        "node_id": device_id,
        "update_tag": update_tag,
        setting_key: _format_value(value)
    })

    if result.get("result") != "success":
        raise RuntimeError("Setting update failed: " + str(result.get("message", result)))

    _log("Setting updated successfully!")
    return {"device_id": device_id, "setting_key": setting_key, "value": value, "status": "success", "raw_response": result}

# ============================================================================
# FLOCK MANAGEMENT
# ============================================================================

@mcp.tool()
def list_flocks() -> Dict:
    """List all Flocks (device groupings)"""
    _log("LISTING ALL FLOCKS")

    result = _api_call("GET", "/api/v1/flocks/list", params={"auth_token": _auth_token()})
    if result.get("result") != "success":
        raise RuntimeError("List flocks failed: " + str(result.get("message", result)))

    flocks = result.get("flocks", [])
    flock_list = [{
        "id": f.get("id"),
        "name": f.get("name"),
        "note": f.get("note"),
        "device_count": len(f.get("devices", []))
    } for f in flocks]

    return {"count": len(flock_list), "flocks": flock_list}

# ============================================================================
# CANARYTOKEN MANAGEMENT
# ============================================================================

@mcp.tool()
def list_canarytokens(flock_id: Optional[str] = None, limit: int = 50) -> Dict:
    """
    List all Canarytokens using cursor pagination.
    Uses GET /api/v1/canarytokens/paginate (current API).
    """
    _log("LISTING ALL CANARYTOKENS")

    all_tokens = []
    type_counts: Dict[str, int] = {}
    cursor = None

    while True:
        params: Dict[str, Any] = {
            "auth_token": _auth_token(),
            "limit": str(limit)
        }
        if flock_id:
            params["flock_id"] = flock_id
        if cursor:
            params["cursor"] = cursor

        result = _api_call("GET", "/api/v1/canarytokens/paginate", params=params)
        if result.get("result") != "success":
            raise RuntimeError("List tokens failed: " + str(result.get("message", result)))

        tokens = result.get("canarytokens", [])
        for t in tokens:
            all_tokens.append({
                "token_id": t.get("canarytoken"),
                "kind": t.get("kind"),
                "memo": t.get("memo"),
                "enabled": t.get("enabled"),
                "triggered_count": t.get("triggered_count", 0),
                "created": t.get("created"),
                "created_printable": t.get("created_printable"),
                "url": t.get("url"),
                "hostname": t.get("hostname"),
                "flock_id": t.get("flock_id")
            })
            kind = t.get("kind", "unknown")
            type_counts[kind] = type_counts.get(kind, 0) + 1

        cursor_data = result.get("cursor", {})
        cursor = cursor_data.get("next") if cursor_data else None
        if not cursor:
            break

    return {"total_count": len(all_tokens), "tokens": all_tokens, "summary_by_type": type_counts}

@mcp.tool()
def get_canarytoken(token_id: str) -> Dict:
    """
    Fetch details for a specific Canarytoken.
    Uses GET /api/v1/canarytoken/fetch.
    """
    _log("Fetching token: " + token_id)

    result = _api_call("GET", "/api/v1/canarytoken/fetch", params={
        "auth_token": _auth_token(),
        "canarytoken": token_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Fetch token failed: " + str(result.get("message", result)))

    return {"token": result.get("token", {}), "raw_response": result}

@mcp.tool()
def get_canarytokens_summary() -> Dict:
    """Get summary of Canarytokens by type"""
    tokens_result = list_canarytokens()

    # Fetch human-readable names from the API
    kinds_result = _api_call("GET", "/api/v1/canarytokens/list", params={"auth_token": _auth_token()})
    kind_names = kinds_result.get("canarytokens", {}) if kinds_result.get("result") == "success" else {}

    by_type = [
        {"type": kind, "name": kind_names.get(kind, kind), "count": count}
        for kind, count in tokens_result["summary_by_type"].items()
    ]
    by_type.sort(key=lambda x: x["count"], reverse=True)

    return {"total_tokens": tokens_result["total_count"], "by_type": by_type}

@mcp.tool()
def list_token_types() -> Dict:
    """
    List supported Canarytoken types from the live API.
    Uses GET /api/v1/canarytokens/list.
    """
    _log("Fetching live token types")
    result = _api_call("GET", "/api/v1/canarytokens/list", params={"auth_token": _auth_token()})
    if result.get("result") != "success":
        raise RuntimeError("List token types failed: " + str(result.get("message", result)))

    return {
        "supported_types": result.get("canarytokens", {}),
        "usage": "Use create_canarytoken(kind, memo) or natural language with create_token_from_prompt()"
    }

@mcp.tool()
def create_canarytoken(
    kind: str,
    memo: str,
    flock_id: Optional[str] = None,
    custom_domain: Optional[str] = None,
    browser_redirect_url: Optional[str] = None,
    cloned_web: Optional[str] = None,
    process_name: Optional[str] = None,
    skip_create_if_exists: bool = False
) -> Dict:
    """
    Create a Canarytoken.

    Common kinds (fetch full list via list_token_types):
      doc-msword, msword-macro, doc-msexcel, msexcel-macro,
      pdf-acrobat-reader, http, dns, aws-id, aws-s3, azure-id,
      azure-entra-login, active-directory-login, cloned-web, cloned-css,
      qr-code, slack-api, wireguard, windows-dir, mysql-dump,
      sensitive-cmd, signed-exe, web-image, fast-redirect, slow-redirect,
      office365mail, gmail, pwa, credit-card
    """
    _log("Creating " + kind + " token: " + memo)

    data: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "kind": kind,
        "memo": memo
    }
    if flock_id:
        data["flock_id"] = flock_id
    if custom_domain:
        data["custom_domain"] = custom_domain
    if browser_redirect_url:
        data["browser_redirect_url"] = browser_redirect_url
    if cloned_web:
        data["cloned_web"] = cloned_web
    if process_name:
        data["process_name"] = process_name
    if skip_create_if_exists:
        data["skip_create_if_exists"] = "true"

    result = _api_call("POST", "/api/v1/canarytoken/create", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Create failed: " + str(result.get("message", result)))

    token_obj = result.get("canarytoken", {})
    token_id = token_obj.get("canarytoken")
    if not token_id:
        raise RuntimeError("No token_id in response: " + str(result))

    _log("Token created: " + token_id)
    return {
        "token_id": token_id,
        "kind": token_obj.get("kind"),
        "url": token_obj.get("url"),
        "hostname": token_obj.get("hostname"),
        "raw": result
    }

@mcp.tool()
def update_token_memo(token_id: str, memo: str) -> Dict:
    """
    Update the memo on an existing Canarytoken.
    Uses POST /api/v1/canarytoken/update.
    """
    _log("Updating memo for token: " + token_id)

    result = _api_call("POST", "/api/v1/canarytoken/update", data={
        "auth_token": _auth_token(),
        "canarytoken": token_id,
        "memo": memo
    })

    if result.get("result") != "success":
        raise RuntimeError("Update memo failed: " + str(result.get("message", result)))

    return {"token_id": token_id, "memo": memo, "status": "success", "raw_response": result}

@mcp.tool()
def update_token_redirect_url(token_id: str, redirect_url: str) -> Dict:
    """
    Update the redirect URL of a Canarytoken that supports redirects
    (e.g. fast-redirect, slow-redirect, qr-code).
    Uses POST /api/v1/canarytoken/update/redirect_url.
    """
    _log("Updating redirect URL for token: " + token_id)

    result = _api_call("POST", "/api/v1/canarytoken/update/redirect_url", data={
        "auth_token": _auth_token(),
        "canarytoken": token_id,
        "redirect_url": redirect_url
    })

    if result.get("result") != "success":
        raise RuntimeError("Update redirect URL failed: " + str(result.get("message", result)))

    return {"token_id": token_id, "redirect_url": redirect_url, "status": "success", "raw_response": result}

@mcp.tool()
def remove_token_redirect_url(token_id: str) -> Dict:
    """
    Remove the redirect URL from a Canarytoken that supports optional redirects (e.g. qr-code).
    Uses POST /api/v1/canarytoken/remove/redirect_url.
    """
    _log("Removing redirect URL for token: " + token_id)

    result = _api_call("POST", "/api/v1/canarytoken/remove/redirect_url", data={
        "auth_token": _auth_token(),
        "canarytoken": token_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Remove redirect URL failed: " + str(result.get("message", result)))

    return {"token_id": token_id, "status": "success", "raw_response": result}

# Convenience functions for common token types
@mcp.tool()
def create_word_token(memo: str, flock_id: Optional[str] = None, custom_domain: Optional[str] = None) -> Dict:
    """Create MS Word Document token (doc-msword)"""
    return create_canarytoken("doc-msword", memo, flock_id, custom_domain)

@mcp.tool()
def create_word_macro_token(memo: str, flock_id: Optional[str] = None, custom_domain: Optional[str] = None) -> Dict:
    """Create MS Word Macro Document token (msword-macro)"""
    return create_canarytoken("msword-macro", memo, flock_id, custom_domain)

@mcp.tool()
def create_excel_token(memo: str, flock_id: Optional[str] = None, custom_domain: Optional[str] = None) -> Dict:
    """Create MS Excel Macro Document token (msexcel-macro)"""
    return create_canarytoken("msexcel-macro", memo, flock_id, custom_domain)

@mcp.tool()
def create_pdf_token(memo: str, flock_id: Optional[str] = None, custom_domain: Optional[str] = None) -> Dict:
    """Create Acrobat PDF token (pdf-acrobat-reader)"""
    return create_canarytoken("pdf-acrobat-reader", memo, flock_id, custom_domain)

@mcp.tool()
def create_dns_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create DNS token"""
    return create_canarytoken("dns", memo, flock_id)

@mcp.tool()
def create_http_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create Web Bug / HTTP token (http). Previously called 'web'."""
    return create_canarytoken("http", memo, flock_id)

@mcp.tool()
def create_aws_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create AWS API Key token (aws-id)"""
    return create_canarytoken("aws-id", memo, flock_id)

@mcp.tool()
def create_qr_token(memo: str, flock_id: Optional[str] = None, redirect_url: Optional[str] = None) -> Dict:
    """Create QR Code token, optionally with a redirect URL"""
    return create_canarytoken("qr-code", memo, flock_id, browser_redirect_url=redirect_url)

@mcp.tool()
def create_cloned_web_token(memo: str, cloned_web: str, flock_id: Optional[str] = None) -> Dict:
    """
    Create Cloned Website token (cloned-web).
    cloned_web is the domain to monitor (e.g. 'example.com').
    Previously this kind was called 'clonedsite'.
    """
    return create_canarytoken("cloned-web", memo, flock_id, cloned_web=cloned_web)

@mcp.tool()
def create_slack_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create Slack API Key token (slack-api)"""
    return create_canarytoken("slack-api", memo, flock_id)

@mcp.tool()
def create_wireguard_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create WireGuard VPN token (wireguard)"""
    return create_canarytoken("wireguard", memo, flock_id)

@mcp.tool()
def create_windows_dir_token(memo: str, flock_id: Optional[str] = None) -> Dict:
    """Create Windows Folder token (windows-dir)"""
    return create_canarytoken("windows-dir", memo, flock_id)

@mcp.tool()
def create_sensitive_cmd_token(memo: str, process_name: str, flock_id: Optional[str] = None) -> Dict:
    """
    Create Sensitive Command token (sensitive-cmd).
    process_name is the name of the process to monitor.
    """
    return create_canarytoken("sensitive-cmd", memo, flock_id, process_name=process_name)

@mcp.tool()
def create_token_from_prompt(
    prompt: str,
    flock_id: Optional[str] = None,
    custom_domain: Optional[str] = None,
    output_dir: str = "/mnt/user-data/outputs"
) -> Dict:
    """
    Create Canarytoken from natural language.
    Auto-downloads file-based tokens.
    """
    _log("Create token from prompt: " + prompt)

    prompt_lower = prompt.lower()
    kind_map = {
        "doc-msword": ["word", "doc", "document", ".docx"],
        "msexcel-macro": ["excel", "spreadsheet", ".xlsx", "xls"],
        "pdf-acrobat-reader": ["pdf", ".pdf"],
        "http": ["url", "web", "link", "http", "web bug"],
        "dns": ["dns", "domain"],
        "office365mail": ["email", "mail", "smtp", "office365", "o365"],
        "gmail": ["gmail", "google mail"],
        "aws-id": ["aws", "amazon", "s3"],
        "qr-code": ["qr", "qr code"],
        "cloned-web": ["cloned", "clone", "fake site"],
        "slack-api": ["slack"],
        "wireguard": ["wireguard", "vpn"],
        "windows-dir": ["windows folder", "windows dir"],
        "azure-id": ["azure", "microsoft entra"],
        "active-directory-login": ["active directory", "ad login"],
        "mysql-dump": ["mysql", "database dump"],
        "sensitive-cmd": ["sensitive command", "process monitor"]
    }

    kind = "doc-msword"
    for k, keywords in kind_map.items():
        if any(word in prompt_lower for word in keywords):
            kind = k
            break

    quoted = re.findall(r'["\'](.+?)["\']', prompt)
    if quoted:
        memo = quoted[0]
    else:
        memo = re.sub(r"\b(create|make|generate|build|token|canarytoken)\b", "", prompt, flags=re.IGNORECASE).strip()
        memo = memo[:97] + "..." if len(memo) > 100 else memo or "Canarytoken via MCP"

    _log("Inferred: kind=" + kind + ", memo=" + memo)

    response = create_canarytoken(kind, memo, flock_id, custom_domain)

    file_kinds = {
        "doc-msword": ".docx",
        "msword-macro": ".docx",
        "doc-msexcel": ".xlsx",
        "msexcel-macro": ".xlsx",
        "pdf-acrobat-reader": ".pdf"
    }
    if kind in file_kinds:
        try:
            filename = _safe_filename(memo) + file_kinds[kind]
            download_result = download_token_file(response["token_id"], output_dir, filename)
            response["file_path"] = download_result["path"]
            response["file_size"] = download_result["size_bytes"]
        except Exception as e:
            _log("WARNING: Download failed: " + str(e))
            response["download_error"] = str(e)

    return response

@mcp.tool()
def download_token_file(token_id: str, output_dir: str, filename_hint: Optional[str] = None) -> Dict:
    """Download token file (Word, Excel, PDF, etc.)"""
    _log("Downloading token file: " + token_id)

    b = _get_bytes("/api/v1/canarytoken/download", {
        "auth_token": _auth_token(),
        "canarytoken": token_id
    })

    out_dir = pathlib.Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    base = filename_hint or ("canarytoken_" + token_id + ".docx")
    base = _safe_filename(base)
    if not base.lower().endswith((".docx", ".xlsx", ".pdf")):
        base += ".docx"

    out_path = out_dir / base
    out_path.write_bytes(b)

    _log("File saved: " + str(out_path))
    return {"token_id": token_id, "path": str(out_path), "size_bytes": len(b)}

@mcp.tool()
def set_token_enabled(token_id: str, enabled: bool) -> Dict:
    """Enable or disable a Canarytoken"""
    endpoint = "/api/v1/canarytoken/enable" if enabled else "/api/v1/canarytoken/disable"
    result = _api_call("POST", endpoint, data={
        "auth_token": _auth_token(),
        "canarytoken": token_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Enable/disable failed: " + str(result.get("message", result)))

    return {"token_id": token_id, "enabled": enabled, "raw": result}

@mcp.tool()
def delete_canarytoken(token_id: str, clear_incidents: bool = False) -> Dict:
    """
    Delete a Canarytoken.
    Set clear_incidents=True to also delete associated incidents before removal.
    Uses POST /api/v1/canarytoken/delete.
    """
    _log("Deleting token: " + token_id)

    data: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "canarytoken": token_id
    }
    if clear_incidents:
        data["clear_incidents"] = "true"

    result = _api_call("POST", "/api/v1/canarytoken/delete", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Delete failed: " + str(result.get("message", result)))

    return {"token_id": token_id, "status": "deleted", "raw": result}

# ============================================================================
# FACTORY MANAGEMENT
# ============================================================================

@mcp.tool()
def list_factory_token_types() -> Dict:
    """List factory-available token types"""
    result = _api_call("GET", "/api/v1/canarytokens/factory/list", params={"auth_token": _auth_token()})
    if result.get("result") != "success":
        raise RuntimeError("List factory types failed: " + str(result.get("message", result)))

    factory_types = result.get("factory_canarytokens", {})
    return {"count": len(factory_types), "factory_types": factory_types, "raw_response": result}

@mcp.tool()
def create_token_factory(
    factory_auth: str,
    flock_id: Optional[str] = None,
    memo: Optional[str] = None,
    kind: Optional[str] = None
) -> Dict:
    """Create token factory for bulk generation"""
    _log("Creating factory: " + factory_auth)

    data: Dict[str, Any] = {"auth_token": _auth_token(), "factory_auth": factory_auth}
    if flock_id:
        data["flock_id"] = flock_id
    if memo:
        data["memo"] = memo
    if kind:
        data["kind"] = kind

    result = _api_call("POST", "/api/v1/canarytoken/create_factory", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Create factory failed: " + str(result.get("message", result)))

    return {"factory_auth": factory_auth, "factory": result.get("factory", {}), "raw_response": result}

@mcp.tool()
def list_token_factories() -> Dict:
    """List all token factories"""
    result = _api_call("GET", "/api/v1/canarytoken/list_factories", params={"auth_token": _auth_token()})
    if result.get("result") != "success":
        raise RuntimeError("List factories failed: " + str(result.get("message", result)))

    factories = result.get("factories", [])
    factory_list = [{
        "factory_auth": f.get("factory_auth"),
        "memo": f.get("memo"),
        "kind": f.get("kind"),
        "flock_id": f.get("flock_id"),
        "created": f.get("created"),
        "created_printable": f.get("created_printable")
    } for f in factories]

    return {"count": len(factory_list), "factories": factory_list, "raw_response": result}

@mcp.tool()
def delete_token_factory(factory_auth: str) -> Dict:
    """Delete a token factory"""
    result = _api_call("POST", "/api/v1/canarytoken/delete_factory", data={
        "auth_token": _auth_token(),
        "factory_auth": factory_auth
    })

    if result.get("result") != "success":
        raise RuntimeError("Delete factory failed: " + str(result.get("message", result)))

    return {"factory_auth": factory_auth, "status": "deleted", "raw_response": result}

@mcp.tool()
def create_tokens_from_factory(
    factory_auth: str,
    count: int = 1,
    memo: Optional[str] = None,
    kind: Optional[str] = None
) -> Dict:
    """Create multiple tokens from factory"""
    _log("Creating " + str(count) + " tokens from factory")

    data: Dict[str, Any] = {"factory_auth": factory_auth}
    if count:
        data["count"] = str(count)
    if memo:
        data["memo"] = memo
    if kind:
        data["kind"] = kind

    result = _api_call("POST", "/api/v1/canarytoken/factory/create", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Create tokens failed: " + str(result.get("message", result)))

    tokens = result.get("tokens", [])
    return {"factory_auth": factory_auth, "count": len(tokens), "tokens": tokens, "raw_response": result}

@mcp.tool()
def download_factory_tokens(
    factory_auth: str,
    output_dir: str = "/mnt/user-data/outputs",
    filename: Optional[str] = None
) -> Dict:
    """Download factory tokens as ZIP"""
    _log("Downloading factory tokens: " + factory_auth)

    b = _get_bytes("/api/v1/canarytoken/factory/download", {
        "auth_token": _auth_token(),
        "factory_auth": factory_auth
    })

    out_dir = pathlib.Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    filename = filename or ("factory_tokens_" + factory_auth[:8] + ".zip")
    filename = _safe_filename(filename)
    if not filename.lower().endswith(".zip"):
        filename += ".zip"

    out_path = out_dir / filename
    out_path.write_bytes(b)

    _log("ZIP saved: " + str(out_path) + " (" + str(len(b)) + " bytes)")
    return {"factory_auth": factory_auth, "path": str(out_path), "size_bytes": len(b), "filename": filename}

# ============================================================================
# INCIDENT MANAGEMENT
# ============================================================================

@mcp.tool()
def list_incidents(
    incidents_since: Optional[int] = None,
    limit: int = 100,
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    newer_than: Optional[str] = None,
    older_than: Optional[str] = None,
    shrink: bool = True
) -> Dict:
    """
    List all incidents with optional pagination.
    incidents_since: integer updated_id to fetch only newer incidents (preferred for polling).
    newer_than / older_than: timestamp strings in 'yyyy-mm-dd-hh:mm:ss' format.
    Uses GET /api/v1/incidents/all.
    """
    _log("LISTING INCIDENTS")

    params: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "limit": str(limit),
        "shrink": "true" if shrink else "false"
    }
    if incidents_since is not None:
        params["incidents_since"] = str(incidents_since)
    if node_id:
        params["node_id"] = node_id
    if flock_id:
        params["flock_id"] = flock_id
    if newer_than:
        params["newer_than"] = newer_than
    if older_than:
        params["older_than"] = older_than

    result = _api_call("GET", "/api/v1/incidents/all", params=params)
    if result.get("result") != "success":
        raise RuntimeError("List incidents failed: " + str(result.get("message", result)))

    incidents = result.get("incidents", [])
    incident_list = [{
        "id": i.get("id"),
        "hash_id": i.get("hash_id"),
        "summary": i.get("summary"),
        "updated_id": i.get("updated_id"),
        "updated": i.get("updated"),
        "updated_std": i.get("updated_std"),
        "description": i.get("description", {}).get("description"),
        "node_id": i.get("description", {}).get("node_id"),
        "device_name": i.get("description", {}).get("name"),
        "src_host": i.get("description", {}).get("src_host"),
        "dst_port": i.get("description", {}).get("dst_port"),
        "logtype": i.get("description", {}).get("logtype"),
        "acknowledged": i.get("description", {}).get("acknowledged")
    } for i in incidents]

    return {
        "count": len(incident_list),
        "max_updated_id": result.get("max_updated_id"),
        "cursor": result.get("cursor"),
        "incidents": incident_list,
        "raw_response": result
    }

@mcp.tool()
def list_unacknowledged_incidents(
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    incidents_since: Optional[int] = None,
    limit: int = 100
) -> Dict:
    """
    List unacknowledged incidents.
    Uses GET /api/v1/incidents/unacknowledged.
    """
    _log("LISTING UNACKNOWLEDGED INCIDENTS")

    params: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "limit": str(limit)
    }
    if node_id:
        params["node_id"] = node_id
    if flock_id:
        params["flock_id"] = flock_id
    if incidents_since is not None:
        params["incidents_since"] = str(incidents_since)

    result = _api_call("GET", "/api/v1/incidents/unacknowledged", params=params)
    if result.get("result") != "success":
        raise RuntimeError("List unacknowledged incidents failed: " + str(result.get("message", result)))

    incidents = result.get("incidents", [])
    return {
        "count": len(incidents),
        "max_updated_id": result.get("max_updated_id"),
        "cursor": result.get("cursor"),
        "incidents": incidents,
        "raw_response": result
    }

@mcp.tool()
def list_acknowledged_incidents(
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    incidents_since: Optional[int] = None,
    limit: int = 100
) -> Dict:
    """
    List acknowledged incidents.
    Uses GET /api/v1/incidents/acknowledged.
    """
    _log("LISTING ACKNOWLEDGED INCIDENTS")

    params: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "limit": str(limit)
    }
    if node_id:
        params["node_id"] = node_id
    if flock_id:
        params["flock_id"] = flock_id
    if incidents_since is not None:
        params["incidents_since"] = str(incidents_since)

    result = _api_call("GET", "/api/v1/incidents/acknowledged", params=params)
    if result.get("result") != "success":
        raise RuntimeError("List acknowledged incidents failed: " + str(result.get("message", result)))

    incidents = result.get("incidents", [])
    return {
        "count": len(incidents),
        "max_updated_id": result.get("max_updated_id"),
        "cursor": result.get("cursor"),
        "incidents": incidents,
        "raw_response": result
    }

@mcp.tool()
def search_incidents(
    filter_str: Optional[str] = None,
    filter_logtypes: Optional[str] = None,
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    filter_incident_state: str = "unacknowledged",
    newer_than: Optional[str] = None,
    older_than: Optional[str] = None,
    limit: int = 50
) -> Dict:
    """
    Search incidents by string or logtype.
    filter_incident_state: 'all', 'unacknowledged', or 'acknowledged'.
    filter_logtypes: comma-separated list of logtypes.
    Uses GET /api/v1/incidents/search.
    """
    _log("SEARCHING INCIDENTS")

    params: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "filter_incident_state": filter_incident_state,
        "limit": str(limit)
    }
    if filter_str:
        params["filter_str"] = filter_str
    if filter_logtypes:
        params["filter_logtypes"] = filter_logtypes
    if node_id:
        params["node_id"] = node_id
    if flock_id:
        params["flock_id"] = flock_id
    if newer_than:
        params["newer_than"] = newer_than
    if older_than:
        params["older_than"] = older_than

    result = _api_call("GET", "/api/v1/incidents/search", params=params)
    if result.get("result") != "success":
        raise RuntimeError("Search incidents failed: " + str(result.get("message", result)))

    return {
        "count": len(result.get("incidents", [])),
        "total_results": result.get("total_results"),
        "total_pages": result.get("total_pages"),
        "cursor": result.get("cursor"),
        "incidents": result.get("incidents", []),
        "raw_response": result
    }

@mcp.tool()
def get_incident_details(incident_id: str) -> Dict:
    """
    Get detailed incident information.
    Uses GET /api/v1/incident/fetch (was /api/v1/incident/get in older versions).
    """
    result = _api_call("GET", "/api/v1/incident/fetch", params={
        "auth_token": _auth_token(),
        "incident": incident_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Get incident failed: " + str(result.get("message", result)))

    return {"incident_id": incident_id, "incident": result.get("incident", {}), "raw_response": result}

@mcp.tool()
def acknowledge_incident(incident_id: str) -> Dict:
    """Acknowledge a single incident. Uses POST /api/v1/incident/acknowledge."""
    result = _api_call("POST", "/api/v1/incident/acknowledge", data={
        "auth_token": _auth_token(),
        "incident": incident_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Acknowledge failed: " + str(result.get("message", result)))

    return {"incident_id": incident_id, "status": "acknowledged", "raw_response": result}

@mcp.tool()
def unacknowledge_incident(incident_id: str) -> Dict:
    """Unacknowledge a single incident. Uses POST /api/v1/incident/unacknowledge."""
    result = _api_call("POST", "/api/v1/incident/unacknowledge", data={
        "auth_token": _auth_token(),
        "incident": incident_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Unacknowledge failed: " + str(result.get("message", result)))

    return {"incident_id": incident_id, "status": "unacknowledged", "raw_response": result}

@mcp.tool()
def delete_incident(incident_id: str) -> Dict:
    """
    Delete a single incident.
    Uses DELETE /api/v1/incident/delete.
    """
    _log("Deleting incident: " + incident_id)

    result = _api_call("DELETE", "/api/v1/incident/delete", data={
        "auth_token": _auth_token(),
        "incident": incident_id
    })

    if result.get("result") != "success":
        raise RuntimeError("Delete incident failed: " + str(result.get("message", result)))

    return {"incident_id": incident_id, "status": "deleted", "raw_response": result}

@mcp.tool()
def bulk_acknowledge_incidents(
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    src_host: Optional[str] = None,
    older_than: Optional[str] = None,
    filter_str: Optional[str] = None,
    filter_logtypes: Optional[str] = None
) -> Dict:
    """
    Acknowledge multiple incidents matching the given filters.
    At least one filter parameter is required.
    Uses POST /api/v1/incidents/acknowledge.
    """
    _log("BULK ACKNOWLEDGING INCIDENTS")

    data: Dict[str, Any] = {"auth_token": _auth_token()}
    if node_id:
        data["node_id"] = node_id
    if flock_id:
        data["flock_id"] = flock_id
    if src_host:
        data["src_host"] = src_host
    if older_than:
        data["older_than"] = older_than
    if filter_str:
        data["filter_str"] = filter_str
    if filter_logtypes:
        data["filter_logtypes"] = filter_logtypes

    if len(data) <= 1:
        raise RuntimeError("At least one filter parameter is required for bulk acknowledge")

    result = _api_call("POST", "/api/v1/incidents/acknowledge", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Bulk acknowledge failed: " + str(result.get("message", result)))

    keys = result.get("keys", [])
    return {"acknowledged_count": len(keys), "keys": keys, "raw_response": result}

@mcp.tool()
def bulk_delete_incidents(
    node_id: Optional[str] = None,
    flock_id: Optional[str] = None,
    src_host: Optional[str] = None,
    older_than: Optional[str] = None,
    filter_str: Optional[str] = None,
    filter_logtypes: Optional[str] = None,
    include_unacknowledged: bool = False
) -> Dict:
    """
    Delete multiple acknowledged incidents matching filters.
    Set include_unacknowledged=True to also delete unacknowledged incidents.
    At least one filter parameter is required.
    Uses DELETE /api/v1/incidents/delete.
    """
    _log("BULK DELETING INCIDENTS")

    data: Dict[str, Any] = {"auth_token": _auth_token()}
    if node_id:
        data["node_id"] = node_id
    if flock_id:
        data["flock_id"] = flock_id
    if src_host:
        data["src_host"] = src_host
    if older_than:
        data["older_than"] = older_than
    if filter_str:
        data["filter_str"] = filter_str
    if filter_logtypes:
        data["filter_logtypes"] = filter_logtypes
    if include_unacknowledged:
        data["include_unacknowledged"] = "true"

    if len(data) <= 1:
        raise RuntimeError("At least one filter parameter is required for bulk delete")

    result = _api_call("DELETE", "/api/v1/incidents/delete", data=data)
    if result.get("result") != "success":
        raise RuntimeError("Bulk delete failed: " + str(result.get("message", result)))

    keys = result.get("keys", [])
    return {"deleted_count": len(keys), "keys": keys, "raw_response": result}

@mcp.tool()
def get_incident_source_history(src_ip: str, flock_id: Optional[str] = None) -> Dict:
    """
    Get incident history for a specific source IP address.
    Uses GET /api/v1/incidents/history/source.
    """
    _log("Getting incident history for source IP: " + src_ip)

    params: Dict[str, Any] = {
        "auth_token": _auth_token(),
        "src_ip": src_ip
    }
    if flock_id:
        params["flock_id"] = flock_id

    result = _api_call("GET", "/api/v1/incidents/history/source", params=params)
    if result.get("result") != "success":
        raise RuntimeError("Get source history failed: " + str(result.get("message", result)))

    return {
        "src_ip": src_ip,
        "count": len(result.get("incidents", [])),
        "incidents": result.get("incidents", []),
        "raw_response": result
    }

# ============================================================================
# MAIN
# ============================================================================

def main() -> None:
    """Run MCP server in stdio mode"""
    _log("=" * 60)
    _log("Canary Console MCP Server")
    _log("=" * 60)

    try:
        domain = os.environ.get("CANARY_DOMAIN", "")
        token = os.environ.get("CANARY_AUTH_TOKEN", "")
        _log("CANARY_DOMAIN: " + (domain or "NOT SET"))
        _log("CANARY_AUTH_TOKEN: " + ("SET" if token else "NOT SET") + " (" + str(len(token)) + " chars)")
    except Exception as e:
        _log("Environment check error: " + str(e))

    _log("=" * 60)
    _log("Server ready - awaiting connections")
    _log("=" * 60)

    mcp.run()

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        _log("FATAL ERROR: " + str(e))
        raise
