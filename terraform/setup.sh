#!/usr/bin/env bash
# Post-provisioning setup script.
# Run this on the Lighthouse instance after Terraform creates it:
#   ssh ubuntu@<IP> 'bash -s' < setup.sh
#
# Or copy the project first, then run locally on the server.

set -euo pipefail

APP_DIR="/opt/tcshop-chatbot"

echo "==> Updating system packages"
sudo apt-get update -y && sudo apt-get upgrade -y

echo "==> Installing Python 3, pip, venv, nginx, Docker"
sudo apt-get install -y python3 python3-pip python3-venv nginx ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io
sudo usermod -aG docker ubuntu 2>/dev/null || true

echo "==> Creating app directory and MCP BigQuery directory"
sudo mkdir -p "$APP_DIR"
sudo mkdir -p /home/ubuntu/mcp-bq
sudo chown "$(whoami)":"$(whoami)" "$APP_DIR"
sudo chown -R ubuntu:ubuntu /home/ubuntu/mcp-bq 2>/dev/null || true

echo "==> Setting up Python virtualenv"
python3 -m venv "$APP_DIR/venv"
source "$APP_DIR/venv/bin/activate"

if [ -f "$APP_DIR/requirements.txt" ]; then
  echo "==> Installing Python dependencies"
  pip install --upgrade pip
  pip install -r "$APP_DIR/requirements.txt"
fi

echo "==> Creating systemd service"
sudo tee /etc/systemd/system/tcshop-chatbot.service > /dev/null <<'SVC'
[Unit]
Description=TCShop ADP Chatbot (Flask)
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/opt/tcshop-chatbot
EnvironmentFile=/opt/tcshop-chatbot/.env
Environment=PATH=/opt/tcshop-chatbot/venv/bin:/usr/bin
ExecStart=/opt/tcshop-chatbot/venv/bin/python web_chat.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
SVC

echo "==> Configuring nginx reverse proxy"
sudo tee /etc/nginx/sites-available/tcshop-chatbot > /dev/null <<'NGX'
server {
    listen 80;
    server_name _;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 86400;
    }
}
NGX

sudo ln -sf /etc/nginx/sites-available/tcshop-chatbot /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl restart nginx

echo "==> Enabling and starting the chatbot service"
sudo systemctl daemon-reload
sudo systemctl enable tcshop-chatbot
sudo systemctl start tcshop-chatbot

echo "==> Done! App should be live on port 80."
