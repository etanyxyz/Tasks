"""Inject a dev long-lived token for the etany user into ha-test auth storage.

Run on the sandbox HOST with HA stopped. Reversible: delete the token entry
(client_name "tasks-dev") from .storage/auth afterwards.
"""
import json
import secrets
import uuid
from datetime import datetime, timezone

AUTH = "/srv/ha-test-config/.storage/auth"
TOKEN_OUT = "/srv/ha-test-config/tests_tasks/.token"

with open(AUTH) as fh:
    store = json.load(fh)

tokens = store["data"]["refresh_tokens"]
existing = [t for t in tokens if t.get("client_name") == "tasks-dev"]
if existing:
    token = existing[0]["token"]
    print("reusing existing tasks-dev token")
else:
    user = next(u for u in store["data"]["users"] if u["name"] == "etany")
    token = secrets.token_hex(64)
    tokens.append(
        {
            "id": uuid.uuid4().hex,
            "user_id": user["id"],
            "client_id": None,
            "client_name": "tasks-dev",
            "client_icon": None,
            "token_type": "long_lived_access_token",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "access_token_expiration": 1800.0,
            "token": token,
            "jwt_key": secrets.token_hex(64),
            "last_used_at": None,
            "last_used_ip": None,
            "expire_at": None,
            "credential_id": None,
            "version": "2025.1.4",
        }
    )
    with open(AUTH, "w") as fh:
        json.dump(store, fh, indent=2)
    print("injected tasks-dev token")

with open(TOKEN_OUT, "w") as fh:
    fh.write(token)
print("token written to", TOKEN_OUT)
