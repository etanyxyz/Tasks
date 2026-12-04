#!/usr/bin/env bash
# Deploy the Tasks integration + live tests to the sandbox ha-test instance.
# Usage: ./deploy.sh [--restart]   (restart needed for Python changes;
#                                  frontend-only changes are picked up on refresh)
set -euo pipefail
cd "$(dirname "$0")/../.."   # repo root
KEY="/mnt/docker/Projects/SSH/Agent-Sandbox"
HOST="etany@192.168.1.11"
SSH="ssh -i $KEY -o StrictHostKeyChecking=no $HOST"

tar czf - custom_components/tasks | $SSH "tar xzf - -C /srv/ha-test-config/"
tar czf - -C tests/live . | $SSH "mkdir -p /srv/ha-test-config/tests_tasks && tar xzf - -C /srv/ha-test-config/tests_tasks"

if [[ "${1:-}" == "--restart" ]]; then
  $SSH "docker restart ha-test"
  echo "restarted; waiting for HA..."
  sleep 30
fi
echo "deployed"
