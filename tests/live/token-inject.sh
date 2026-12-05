#!/usr/bin/env bash
# Mint a fresh HA token for the test user and inject it into the agent-browser
# session, then reopen the Tasks panel. Usage: ./token-inject.sh <session>
set -e
SESS="${1:?usage: token-inject.sh <agent-browser session>}"
SSH_KEY="/mnt/docker/Projects/SSH/Agent-Sandbox"
BASE_URL="http://192.168.1.11:8123"

RT=$(ssh -i "$SSH_KEY" etany@192.168.1.11 "docker exec ha-test cat /config/tests_tasks/.token" | tr -d '\r\n')
RESP=$(curl -s -X POST "$BASE_URL/auth/token" -d "grant_type=refresh_token&refresh_token=$RT")
AT=$(echo "$RESP" | python3 -c "import json,sys;print(json.load(sys.stdin)['access_token'])")
RT2=$(echo "$RESP" | python3 -c "import json,sys;d=json.load(sys.stdin);print(d.get('refresh_token','') or '')")
EXPIRATION=$(( $(date +%s%3N) + 1800000 ))
agent-browser eval "
(() => {
  localStorage.hassTokens = JSON.stringify({
    hassUrl: '$BASE_URL',
    access_token: '$AT',
    refresh_token: '$RT2',
    client_id: '$BASE_URL/',
    expires_in: 1800,
    expiration: $EXPIRATION
  });
  return 'injected';
})()" --session "$SESS" >/dev/null
agent-browser open "$BASE_URL/tasks" --session "$SESS" >/dev/null
echo "token injected + panel opened"
