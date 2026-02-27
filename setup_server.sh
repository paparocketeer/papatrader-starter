#!/usr/bin/env bash
# One-time setup script for Ubuntu server.
# Run as root: sudo bash setup_server.sh
set -e

REPO_URL="https://github.com/YOUR_USERNAME/YOUR_REPO.git"   # <-- change this
PROJECT_DIR="/opt/trading-bot"
BOT_USER="botuser"

# ── 1. System packages ───────────────────────────────────────────────────────
apt update && apt install -y python3 python3-pip python3-venv git nginx

# ── 2. Create dedicated user ─────────────────────────────────────────────────
id "$BOT_USER" &>/dev/null || useradd -m -s /bin/bash "$BOT_USER"

# ── 3. Clone repo ────────────────────────────────────────────────────────────
mkdir -p "$PROJECT_DIR"
chown "$BOT_USER:$BOT_USER" "$PROJECT_DIR"
sudo -u "$BOT_USER" git clone "$REPO_URL" "$PROJECT_DIR"

# ── 4. Python venv + deps ────────────────────────────────────────────────────
sudo -u "$BOT_USER" python3 -m venv "$PROJECT_DIR/venv"
sudo -u "$BOT_USER" "$PROJECT_DIR/venv/bin/pip" install --upgrade pip -q
sudo -u "$BOT_USER" "$PROJECT_DIR/venv/bin/pip" install -r "$PROJECT_DIR/requirements.txt" -q

# ── 5. .env file ─────────────────────────────────────────────────────────────
if [ ! -f "$PROJECT_DIR/.env" ]; then
  cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
  echo ""
  echo ">>> Edit $PROJECT_DIR/.env and set your Telegram token and other secrets <<<"
  echo ""
fi
chown "$BOT_USER:$BOT_USER" "$PROJECT_DIR/.env"
chmod 600 "$PROJECT_DIR/.env"

# ── 6. systemd service for dashboard ─────────────────────────────────────────
cat > /etc/systemd/system/trading-dashboard.service <<EOF
[Unit]
Description=Trading Bot Dashboard
After=network.target

[Service]
Type=simple
User=$BOT_USER
WorkingDirectory=$PROJECT_DIR
ExecStart=$PROJECT_DIR/venv/bin/python dashboard/app.py
Restart=always
RestartSec=5
EnvironmentFile=$PROJECT_DIR/.env
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable trading-dashboard
systemctl start trading-dashboard

# ── 7. Allow botuser to restart service without password ──────────────────────
# (needed for GitHub Actions deploy step)
SUDOERS_LINE="$BOT_USER ALL=(ALL) NOPASSWD: /bin/systemctl restart trading-dashboard, /bin/systemctl stop trading-dashboard, /bin/systemctl start trading-dashboard"
echo "$SUDOERS_LINE" > /etc/sudoers.d/trading-bot
chmod 440 /etc/sudoers.d/trading-bot

# ── 8. Nginx reverse proxy (optional but recommended) ────────────────────────
# Exposes dashboard on port 80 instead of 5000.
# Remove this block if you prefer direct access on :5000.
DASHBOARD_PORT=${DASHBOARD_PORT:-5000}
cat > /etc/nginx/sites-available/trading-bot <<EOF
server {
    listen 80;
    server_name _;          # replace _ with your domain if you have one

    location / {
        proxy_pass http://127.0.0.1:$DASHBOARD_PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }
}
EOF
ln -sf /etc/nginx/sites-available/trading-bot /etc/nginx/sites-enabled/trading-bot
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo ""
echo "=== Setup complete ==="
echo "Dashboard: http://$(curl -s ifconfig.me)"
echo "Logs:  sudo journalctl -u trading-dashboard -f"
echo "Remember to:"
echo "  1. Edit $PROJECT_DIR/.env with real credentials"
echo "  2. Add GitHub secrets: SERVER_HOST, SERVER_USER, SSH_PRIVATE_KEY"
