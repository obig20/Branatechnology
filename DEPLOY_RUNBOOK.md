# Daily Close — Production Launch & Deployment Runbook (Ubuntu 24.04 LTS)

Target Infrastructure: Ubuntu 24.04 LTS VPS (Ethio Telecom Telecloud or sovereign Ethiopian Linux host)  
Architecture: Docker Compose single-node production stack ([`docker-compose.prod.yml`](docker-compose.prod.yml)) + Nginx TLS/reverse proxy ([`deploy/nginx.prod.conf`](deploy/nginx.prod.conf)) + lightweight bilingual landing site (`landing-page/`) + compiled offline-first PWA (`daily-close-pwa/dist/`).

---

## 1. Server Provisioning & Prerequisites (Ubuntu 24.04)

Run on a clean Ubuntu 24.04 server as a sudo-enabled user:

```bash
# Update packages and install Docker Engine, Compose v2, Node 22 LTS, Certbot, and OpenSSL
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl gnupg ufw certbot cron rclone

# Install Docker Engine + docker compose plugin (official apt repo)
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"

# Install Node.js 22 LTS (for compiling the offline PWA bundle)
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt-get install -y nodejs
```

### Firewall Setup (UFW)

Expose only SSH (`22`), HTTP (`80` for ACME/HTTPS redirect), and HTTPS (`443`). PostgreSQL (`127.0.0.1:5434`) stays bound strictly to loopback.

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp comment 'SSH'
sudo ufw allow 80/tcp comment 'HTTP / ACME Challenge'
sudo ufw allow 443/tcp comment 'HTTPS'
sudo ufw enable
sudo ufw status verbose
```

---

## 2. Clone Repository & Build Production PWA

```bash
sudo mkdir -p /opt/daily-close
sudo chown "$USER":"$USER" /opt/daily-close
git clone <YOUR_REPO_URL> /opt/daily-close
cd /opt/daily-close
git checkout main

# Build compiled offline-first PWA bundle (reads daily-close-pwa/.env.production -> VITE_MOCK_MODE=false)
cd /opt/daily-close/daily-close-pwa
npm ci
npm run build
ls -lh dist/
cd /opt/daily-close
```

---

## 3. Generate Production Secrets (`.env.production`)

**Never commit `.env.production` to Git.** Copy from [`.env.production.example`](.env.production.example) and populate strong random secrets:

```bash
cd /opt/daily-close
cp .env.production.example .env.production
chmod 600 .env.production

# Generate strong passwords & 64-char hex keys
DB_PW=$(openssl rand -hex 24)
PG_PW=$(openssl rand -hex 24)
BK_PW=$(openssl rand -hex 24)
SK=$(openssl rand -hex 32)
AK=$(openssl rand -hex 32)
DOMAIN="dailyclose.yourdomain.et"

sed -i \
  -e "s|DB_PASSWORD=.*|DB_PASSWORD=${DB_PW}|" \
  -e "s|DB_SUPERUSER_PASSWORD=.*|DB_SUPERUSER_PASSWORD=${PG_PW}|" \
  -e "s|BACKUP_DB_PASSWORD=.*|BACKUP_DB_PASSWORD=${BK_PW}|" \
  -e "s|postgresql+psycopg://app:REPLACE_WITH_STRONG_APP_DB_PASSWORD|postgresql+psycopg://app:${DB_PW}|" \
  -e "s|postgresql+psycopg://postgres:REPLACE_WITH_STRONG_POSTGRES_PASSWORD|postgresql+psycopg://postgres:${PG_PW}|" \
  -e "s|SECRET_KEY=.*|SECRET_KEY=${SK}|" \
  -e "s|AUTH_LOG_KEY=.*|AUTH_LOG_KEY=${AK}|" \
  -e "s|CORS_ALLOWED_ORIGINS=.*|CORS_ALLOWED_ORIGINS=[\"https://${DOMAIN}\"]|" \
  -e "s|DOMAIN_NAME=.*|DOMAIN_NAME=${DOMAIN}|" \
  .env.production
```

Configure optional offsite S3 / `rclone` backups in `.env.production` (if omitted, checksummed local dumps still succeed with a warning):

```ini
BACKUP_REMOTE_S3_URI=remote_encrypted:dailyclose-backups/daily
```

*(Production startup validation in [`app/settings.py`](app/settings.py) automatically aborts boot if `SECRET_KEY`, `DATABASE_URL` password, `SESSION_COOKIE_SECURE`, or wildcard `CORS_ALLOWED_ORIGINS` remain insecure.)*

---

## 4. Provision Let's Encrypt SSL Certificates

Point your DNS `A` record for `dailyclose.yourdomain.et` to the Telecloud/VPS public IP first, then issue the certificate before starting `proxy` (which mounts `/etc/letsencrypt/live/dailyclose/`):

```bash
DOMAIN="dailyclose.yourdomain.et"

# Temporarily obtain cert via standalone HTTP-01 on port 80
sudo certbot certonly --standalone -d "${DOMAIN}" \
  --non-interactive --agree-tos -m "ops@${DOMAIN}"

# Create canonical symlink matching deploy/nginx.prod.conf (/etc/letsencrypt/live/dailyclose/)
sudo ln -sfn "/etc/letsencrypt/live/${DOMAIN}" /etc/letsencrypt/live/dailyclose
sudo ls -l /etc/letsencrypt/live/dailyclose/
```

Configure automatic Certbot renewal and Nginx reload (stopping/starting proxy cleanly or switching to `--webroot` after initial boot):

```bash
# Switch renewal authenticator to webroot via shared certbot_webroot Docker volume or reload proxy:
echo '0 3 1,15 * * root certbot renew --quiet --deploy-hook "cd /opt/daily-close && docker compose --env-file .env.production -f docker-compose.prod.yml exec -T proxy nginx -s reload"' | \
  sudo tee /etc/cron.d/dailyclose-certbot > /dev/null
```

### Landing Page Domain, Subdomain & CTA Link Configuration

By default, [`deploy/nginx.prod.conf`](deploy/nginx.prod.conf) mounts `./landing-page` and serves it at `/`, while the offline PWA (`./daily-close-pwa/dist`) is served at `/app/` (and also at `/` when accessed via an `app.*` subdomain such as `app.dailyclose.et`).

- **Single-domain mode (default):** `https://${DOMAIN}/` loads the landing page and `https://${DOMAIN}/app/` loads the PWA. No extra DNS or TLS SAN is required.
- **Dedicated `app.` subdomain mode (optional):** Point an `A` record for `app.${DOMAIN}` to the VPS, include `-d "app.${DOMAIN}"` in the `certbot certonly` command above, add `"https://app.${DOMAIN}"` to `CORS_ALLOWED_ORIGINS` in `.env.production`, and set `<meta name="dc-app-url" content="https://app.${DOMAIN}/" />` in [`landing-page/index.html`](landing-page/index.html).
- **CTA & Support Contacts (`Brana Technology`):** [`landing-page/index.html`](landing-page/index.html) is preconfigured with Brana Technology's primary WhatsApp & Ethio Telecom line (`dc-whatsapp-number=251925400140`, `dc-support-phone=+251 92 540 0140`), secondary Safaricom Ethiopia line (`dc-support-phone-secondary=+251 71 504 5480`), and support email (`dc-support-email=nohabig3@gmail.com`). To customize CTA destinations per environment, update the `<meta name="dc-*">` tags near the top of [`landing-page/index.html`](landing-page/index.html) and matching fallback `href` attributes (`data-cta="open-app"`, `data-cta="create-account"`, `data-cta="whatsapp-demo"`), then reload Nginx (no Node rebuild required).

---

## 5. Launch Production Stack

```bash
cd /opt/daily-close
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build

# Watch containers until db, backend, proxy, and backup are healthy
docker compose --env-file .env.production -f docker-compose.prod.yml ps -a
docker logs --tail 30 dailyclose_prod_migrate
docker logs --tail 30 dailyclose_prod_backup
```

*Note: `telegram_bot` exits cleanly if `TELEGRAM_BOT_TOKEN` is left empty. If Telegram is unused, you can stop it cleanly with `docker compose -f docker-compose.prod.yml stop telegram_bot`.*

---

## 6. Post-Deploy Verification

```bash
DOMAIN="dailyclose.yourdomain.et"

# 1. Confirm HTTP -> HTTPS 301 redirect
curl -sI "http://${DOMAIN}/health" | head -n 5

# 2. Confirm HTTPS health & strict transport security headers
curl -sD - "https://${DOMAIN}/health"

# 3. Confirm landing page (`/`) and PWA shell (`/app/`) cache headers
curl -sI "https://${DOMAIN}/" | grep -i cache-control
curl -sI "https://${DOMAIN}/app/" | grep -i cache-control

# 4. Run manual backup + scratch-DB restore & RLS verification drill
docker exec dailyclose_prod_backup bash -c "bash /app/scripts/backup_db.sh && bash /app/scripts/restore_verify.sh"
docker exec dailyclose_prod_backup cat /var/backups/dailyclose/status.json
docker exec dailyclose_prod_backup cat /var/backups/dailyclose/verify_status.json
```

---

## 7. Automated Host Cron Backups & Monitoring

The `dailyclose_prod_backup` container runs `backup_db.sh` and `restore_verify.sh` automatically every `BACKUP_INTERVAL_SECONDS` (default `86400`s / 24h) into Docker volume `pgbackups_prod`. To trigger aligned 02:00 EAT (23:00 UTC) nightly backups from host cron plus retain logs on `/var/log/dailyclose-backup.log`:

```bash
sudo tee /etc/cron.d/dailyclose-nightly-backup > /dev/null <<'EOF'
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin

# 02:00 EAT (23:00 UTC) nightly checksummed PostgreSQL backup + scratch-DB RLS restore verification
0 23 * * * root cd /opt/daily-close && docker exec dailyclose_prod_backup bash -c "bash /app/scripts/backup_db.sh && bash /app/scripts/restore_verify.sh" >> /var/log/dailyclose-backup.log 2>&1
EOF
sudo chmod 644 /etc/cron.d/dailyclose-nightly-backup
```

### Emergency Database Restore Procedure

```bash
# List verified daily/weekly custom-format dumps inside backup container
docker exec dailyclose_prod_backup ls -lht /var/backups/dailyclose/daily/

# Copy latest dump & SHA-256 to host if transferring off-box
mkdir -p /root/recovery
docker cp dailyclose_prod_backup:/var/backups/dailyclose/daily/<DUMP_FILE>.dump /root/recovery/
docker cp dailyclose_prod_backup:/var/backups/dailyclose/daily/<DUMP_FILE>.dump.sha256 /root/recovery/
(cd /root/recovery && sha256sum -c <DUMP_FILE>.dump.sha256)
```
