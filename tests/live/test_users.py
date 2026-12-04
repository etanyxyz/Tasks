"""Create the partner test user (idempotent) and a browser-friendly login."""

async def main():
    entries = await ws.call("config/auth/list")
    names = [e.get("name") for e in entries]
    print("users:", names)
    partner = next((e for e in entries if e.get("name") == "Partner"), None)
    if partner and partner.get("credentials"):
        print("partner exists with credentials")
        return
    if partner is None:
        user = await ws.call("config/auth/create", name="Partner", group_ids=["system-admin"])
        if "user" in user:
            user = user["user"]
        partner_id = user["id"]
    else:
        partner_id = partner["id"]
    # add credentials
    await ws.call(
        "config/auth_provider/homeassistant/create",
        user_id=partner_id, username="partner", password="partner123",
    )
    print("created partner / partner123, id:", partner_id)
