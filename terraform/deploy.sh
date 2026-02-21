#!/usr/bin/env bash
# Full deployment: Terraform provision + app deploy to Lighthouse.
#
# Usage:
#   cd terraform
#   cp terraform.tfvars.example terraform.tfvars   # fill in your values
#   ./deploy.sh
#
# Prerequisites:
#   - terraform CLI installed
#   - terraform.tfvars filled in with credentials
#   - SSH key added to the Lighthouse instance (via console or cloud-init)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "============================================"
echo "  TCShop Chatbot — Lighthouse Deployment"
echo "============================================"
echo

# ─── Step 1: Terraform ────────────────────────────
echo ">>> Step 1: Running Terraform..."
cd "$SCRIPT_DIR"

terraform init -upgrade
terraform plan -out=tfplan
echo
read -p "Apply this plan? (y/n) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Aborted."
    exit 1
fi
terraform apply tfplan

PUBLIC_IP=$(terraform output -raw public_ip 2>/dev/null | tr -d '[]" ' || echo "")
if [ -z "$PUBLIC_IP" ]; then
    echo "ERROR: Could not get public IP from terraform output."
    echo "Check 'terraform output' manually."
    exit 1
fi
echo
echo "Instance IP: $PUBLIC_IP"

# ─── Step 2: Wait for SSH ─────────────────────────
echo
echo ">>> Step 2: Waiting for SSH to become available..."
for i in $(seq 1 30); do
    if ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 ubuntu@"$PUBLIC_IP" true 2>/dev/null; then
        echo "SSH is ready."
        break
    fi
    echo "  Attempt $i/30 — waiting..."
    sleep 10
done

# ─── Step 3: Upload app files ─────────────────────
echo
echo ">>> Step 3: Uploading app files..."
ssh ubuntu@"$PUBLIC_IP" "sudo mkdir -p /opt/tcshop-chatbot && sudo chown ubuntu:ubuntu /opt/tcshop-chatbot"

scp "$PROJECT_DIR/web_chat.py" ubuntu@"$PUBLIC_IP":/opt/tcshop-chatbot/
scp "$PROJECT_DIR/chatbot_workflow.py" ubuntu@"$PUBLIC_IP":/opt/tcshop-chatbot/
scp "$PROJECT_DIR/requirements.txt" ubuntu@"$PUBLIC_IP":/opt/tcshop-chatbot/
scp "$PROJECT_DIR/testing/test_workflow.py" ubuntu@"$PUBLIC_IP":/opt/tcshop-chatbot/

# ─── Step 4: Create .env on server ────────────────
echo
echo ">>> Step 4: Creating .env on the server..."

APP_KEY=$(grep -E '^app_adp_app_key' "$SCRIPT_DIR/terraform.tfvars" | sed 's/.*=\s*"\(.*\)"/\1/' || echo "")
APP_REGION=$(grep -E '^app_adp_region' "$SCRIPT_DIR/terraform.tfvars" | sed 's/.*=\s*"\(.*\)"/\1/' || echo "ap-jakarta")
SEC_ID=$(grep -E '^app_tencent_secret_id' "$SCRIPT_DIR/terraform.tfvars" | sed 's/.*=\s*"\(.*\)"/\1/' || echo "")
SEC_KEY=$(grep -E '^app_tencent_secret_key' "$SCRIPT_DIR/terraform.tfvars" | sed 's/.*=\s*"\(.*\)"/\1/' || echo "")

ssh ubuntu@"$PUBLIC_IP" "cat > /opt/tcshop-chatbot/.env << 'ENVEOF'
TENCENT_SECRET_ID=${SEC_ID}
TENCENT_SECRET_KEY=${SEC_KEY}
ADP_APP_KEY=${APP_KEY}
ADP_REGION=${APP_REGION}
ENVEOF"

# ─── Step 5: Run setup script ─────────────────────
echo
echo ">>> Step 5: Running setup script on server..."
ssh ubuntu@"$PUBLIC_IP" 'bash -s' < "$SCRIPT_DIR/setup.sh"

# ─── Step 6: MCP BigQuery (optional) ─────────────
if [ -f "$PROJECT_DIR/googlekey.json" ]; then
  echo
  echo ">>> Step 6: Deploying MCP BigQuery server..."
  BQ_PROJECT=$(grep -E '^bq_project' "$SCRIPT_DIR/terraform.tfvars" 2>/dev/null | sed 's/.*=\s*"\(.*\)"/\1/' || echo "e-commerce-488012")
  BQ_DATASETS=$(grep -E '^bq_datasets' "$SCRIPT_DIR/terraform.tfvars" 2>/dev/null | sed 's/.*=\s*"\(.*\)"/\1/' || echo "olist_data")
  BQ_LOCATION=$(grep -E '^bq_location' "$SCRIPT_DIR/terraform.tfvars" 2>/dev/null | sed 's/.*=\s*"\(.*\)"/\1/' || echo "US")
  scp -o StrictHostKeyChecking=no -o ConnectTimeout=15 "$PROJECT_DIR/googlekey.json" ubuntu@"$PUBLIC_IP":~/mcp-bq/
  ssh -o StrictHostKeyChecking=no -o ConnectTimeout=15 ubuntu@"$PUBLIC_IP" "sudo docker rm -f mcp-bigquery 2>/dev/null || true; sudo docker run -d --name mcp-bigquery --restart unless-stopped -p 8080:8080 -e PORT=8080 -e BIGQUERY_PROJECT=$BQ_PROJECT -e BIGQUERY_DATASETS=$BQ_DATASETS -e BIGQUERY_LOCATION=$BQ_LOCATION -e BIGQUERY_KEY_FILE=/app/secrets/googlekey.json -e MCP_TRANSPORT=http -v /home/ubuntu/mcp-bq/googlekey.json:/app/secrets/googlekey.json:ro timoschd/mcp-server-bigquery"
  echo "  MCP BigQuery: http://$PUBLIC_IP:8080 (SSE: .../messages)"
else
  echo
  echo ">>> Step 6: Skipped (no googlekey.json). To deploy MCP BigQuery later: ./deploy/deploy_to_tencent.sh ubuntu@\$PUBLIC_IP"
fi

echo
echo "============================================"
echo "  Deployment complete!"
echo "  Chat UI:      http://$PUBLIC_IP"
echo "  MCP BigQuery: http://$PUBLIC_IP:8080 (if deployed)"
echo "  SSH:          ssh ubuntu@$PUBLIC_IP"
echo "============================================"
