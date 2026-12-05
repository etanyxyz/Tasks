#!/usr/bin/env bash
# Deploy the Tasks integration + live tests to the sandbox ha-test instance.
# Usage: ./deploy.sh [--restart]   (restart needed for Python changes;
#                                  frontend-only changes are picked up on refresh)
# Config files are root-owned (the HA container writes them), so extraction
# uses sudo. Password is read from SUDO_PASS env or ../.sandbox-sudo
# (outside the repo — never commit it). Without either, falls back to direct tar.
set -euo pipefail
cd "$(dirname "$0")/../.."   # repo root
KEY="/mnt/docker/Projects/SSH/Agent-Sandbox"
HOST="etany@192.168.1.11"
SSH="ssh -i $KEY -o StrictHostKeyChecking=no $HOST"
PASS_FILE="$(cd .. && pwd)/.sandbox-sudo"
SUDO_PASS="${SUDO_PASS:-$(cat "$PASS_FILE" 2>/dev/null || true)}"

tar czf - --exclude='__pycache__' custom_components/tasks | $SSH "cat > /tmp/tasks-deploy.tar.gz"
tar czf - --exclude='__pycache__' -C tests/live . | $SSH "cat > /tmp/tasks-tests-deploy.tar.gz"

if [[ -n "$SUDO_PASS" ]]; then
  $SSH "echo '$SUDO_PASS' | sudo -S sh -c 'tar xzf /tmp/tasks-deploy.tar.gz -C /srv/ha-test-config/ && mkdir -p /srv/ha-test-config/tests_tasks && tar xzf /tmp/tasks-tests-deploy.tar.gz -C /srv/ha-test-config/tests_tasks' && rm -f /tmp/tasks-deploy.tar.gz /tmp/tasks-tests-deploy.tar.gz"
else
  $SSH "tar xzf /tmp/tasks-deploy.tar.gz -C /srv/ha-test-config/ && mkdir -p /srv/ha-test-config/tests_tasks && tar xzf /tmp/tasks-tests-deploy.tar.gz -C /srv/ha-test-config/tests_tasks && rm -f /tmp/tasks-deploy.tar.gz /tmp/tasks-tests-deploy.tar.gz"
fi

if [[ "${1:-}" == "--restart" ]]; then
  $SSH "docker restart ha-test"
  echo "restarted; waiting for HA..."
  sleep 30
fi
echo "deployed"