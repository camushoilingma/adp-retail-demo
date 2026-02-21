#!/usr/bin/env bash
#
# Deploy MCP BigQuery server to Tencent Cloud Lighthouse (Ubuntu)
# Usage: ./deploy/deploy_to_tencent.sh [REMOTE_HOST]
#   REMOTE_HOST: SSH target (e.g. ubuntu@<lighthouse-ip>). Can also set REMOTE_HOST env var.
#   googlekey.json must be in the repo root.
#
# TEST (from local machine, replace <LIGHTHOUSE_IP>):
#   curl -N -H 'Accept: text/event-stream' 'http://<LIGHTHOUSE_IP>:8080/messages'
#
# FIREWALL: Terraform opens TCP 8080. If deploying manually, allow inbound TCP 8080.
#

set -e

SSH_OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=15"

REMOTE_HOST="${1:-${REMOTE_HOST:?Set REMOTE_HOST or pass as first argument (e.g. ubuntu@<your-lighthouse-ip>)}}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
KEY_FILE="${PROJECT_DIR}/googlekey.json"
REMOTE_DIR="~/mcp-bq"
REMOTE_KEY_PATH="${REMOTE_DIR}/googlekey.json"

if [[ ! -f "$KEY_FILE" ]]; then
  echo "Error: googlekey.json not found at $KEY_FILE"
  exit 1
fi

echo "Creating remote directory ${REMOTE_DIR}..."
ssh $SSH_OPTS "$REMOTE_HOST" "mkdir -p ${REMOTE_DIR}"

echo "Uploading googlekey.json to ${REMOTE_HOST}:${REMOTE_KEY_PATH}..."
scp $SSH_OPTS "$KEY_FILE" "${REMOTE_HOST}:${REMOTE_KEY_PATH}"

echo "Stopping existing MCP BigQuery container (if any)..."
ssh $SSH_OPTS "$REMOTE_HOST" "sudo docker rm -f mcp-bigquery 2>/dev/null || true"

echo "Starting MCP BigQuery container..."
ssh $SSH_OPTS "$REMOTE_HOST" "sudo docker run -d \
  --name mcp-bigquery \
  --restart unless-stopped \
  -p 8080:8080 \
  -e PORT=8080 \
  -e BIGQUERY_PROJECT=e-commerce-488012 \
  -e BIGQUERY_DATASETS=olist_data \
  -e BIGQUERY_LOCATION=US \
  -e BIGQUERY_KEY_FILE=/app/secrets/googlekey.json \
  -e MCP_TRANSPORT=http \
  -v /home/ubuntu/mcp-bq/googlekey.json:/app/secrets/googlekey.json:ro \
  timoschd/mcp-server-bigquery"

echo "Done. Container 'mcp-bigquery' is running."
echo ""
echo "--- Test from your machine (replace <LIGHTHOUSE_IP> with your instance public IP) ---"
echo "  curl -N -H 'Accept: text/event-stream' 'http://<LIGHTHOUSE_IP>:8080/messages'"
echo "  Health: curl http://<LIGHTHOUSE_IP>:8080/"
