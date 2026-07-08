import os
import json
import requests
from flask import Flask, request, jsonify, send_from_directory
from anthropic import Anthropic

app = Flask(__name__, static_folder=".")

CANARY_DOMAIN    = os.environ.get("CANARY_DOMAIN", "")
CANARY_AUTH_TOKEN = os.environ.get("CANARY_AUTH_TOKEN", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

anthropic = Anthropic(api_key=ANTHROPIC_API_KEY)


def canary_url(path):
    return "https://" + CANARY_DOMAIN + path


def canary_get(path, params=None):
    p = {"auth_token": CANARY_AUTH_TOKEN}
    if params:
        p.update(params)
    r = requests.get(canary_url(path), params=p, timeout=30)
    r.raise_for_status()
    return r.json()


def canary_post(path, data=None):
    d = {"auth_token": CANARY_AUTH_TOKEN}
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
    configured = bool(CANARY_DOMAIN and CANARY_AUTH_TOKEN and ANTHROPIC_API_KEY)
    if not configured:
        return jsonify({"ok": False, "error": "Missing environment variables"})
    try:
        result = canary_get("/api/v1/ping")
        return jsonify({"ok": result.get("result") == "success", "domain": CANARY_DOMAIN})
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
Parse the user's natural language description and return ONLY valid JSON with no other text.

Return this structure for a Canarytoken:
{
  "kind": "<token_kind>",
  "memo": "<memo string>",
  "summary": "<one sentence explaining what this will do>",
  "warnings": ["<any notes or warnings>"]
}

Valid token kinds: doc-msword, msword-macro, doc-msexcel, msexcel-macro, pdf-acrobat-reader,
http, dns, aws-id, aws-s3, azure-id, azure-entra-login, active-directory-login,
cloned-web, cloned-css, qr-code, slack-api, wireguard, windows-dir, mysql-dump,
sensitive-cmd, signed-exe, web-image, fast-redirect, slow-redirect, office365mail, gmail

Choose the most appropriate kind. The memo should be descriptive and professional.
Return ONLY the JSON object, no markdown, no explanation."""
    else:
        system_prompt = """You are a Thinkst Canary security engineer assistant.
Parse the user's natural language description and return ONLY valid JSON with no other text.

Return this structure for a Bird (Canary device) configuration:
{
  "personality": "<personality>",
  "description": "<device description>",
  "summary": "<one sentence explaining what this will do>",
  "warnings": ["<any notes or warnings>"]
}

Valid personalities: windows, linux, osx-fileshare, network

Choose the most appropriate personality. The description should be short and professional.
Return ONLY the JSON object, no markdown, no explanation."""

    try:
        message = anthropic.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=512,
            messages=[
                {"role": "user", "content": description}
            ],
            system=system_prompt
        )
        raw = message.content[0].text.strip()
        parsed = json.loads(raw)
        return jsonify({"ok": True, "result": parsed, "mode": mode})
    except json.JSONDecodeError as e:
        return jsonify({"ok": False, "error": "Failed to parse AI response: " + str(e)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/deploy/token", methods=["POST"])
def deploy_token():
    body = request.get_json()
    kind = body.get("kind")
    memo = body.get("memo")
    flock_id = body.get("flock_id") or None

    if not kind or not memo:
        return jsonify({"ok": False, "error": "kind and memo are required"})

    try:
        data = {"kind": kind, "memo": memo}
        if flock_id:
            data["flock_id"] = flock_id

        result = canary_post("/api/v1/canarytoken/create", data=data)
        if result.get("result") != "success":
            return jsonify({"ok": False, "error": result.get("message", "Unknown error")})

        token = result.get("canarytoken", {})
        return jsonify({
            "ok": True,
            "token_id": token.get("canarytoken"),
            "kind": token.get("kind"),
            "url": token.get("url"),
            "hostname": token.get("hostname"),
            "memo": token.get("memo")
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/deploy/bird", methods=["POST"])
def deploy_bird():
    body = request.get_json()
    device_id = body.get("device_id")
    personality = body.get("personality")
    description = body.get("description")

    if not device_id or not personality:
        return jsonify({"ok": False, "error": "device_id and personality are required"})

    try:
        result = canary_post("/api/v1/device/configure_personality", data={
            "node_id": device_id,
            "personality": personality
        })
        if result.get("result") != "success":
            return jsonify({"ok": False, "error": result.get("message", "Unknown error")})

        if description:
            info = canary_get("/api/v1/device/info", params={"node_id": device_id})
            update_tag = info.get("device", {}).get("update_tag")
            if update_tag:
                canary_post("/api/v1/device/update", data={
                    "node_id": device_id,
                    "update_tag": update_tag,
                    "device.desc": description
                })

        return jsonify({"ok": True, "device_id": device_id, "personality": personality})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/devices")
def list_devices():
    try:
        result = canary_get("/api/v1/devices/all")
        devices = result.get("devices", [])
        return jsonify({
            "ok": True,
            "devices": [
                {"id": d.get("id"), "name": d.get("name"), "live": d.get("live")}
                for d in devices
            ]
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


if __name__ == "__main__":
    print("Canary Deploy UI running at http://localhost:5000")
    app.run(debug=False, port=5000)
