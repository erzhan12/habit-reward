# Habit Reward Bot - Deployment Guide

> **Note:** All deployment files are located in the `/deployment` directory:
> - Docker configs: `/deployment/docker/`
> - Caddy configs: `/deployment/caddy/`
> - Scripts: `/deployment/scripts/`
> - See `/deployment/README.md` for details

## Table of Contents

1. [Overview](#overview)
2. [Prerequisites](#prerequisites)
3. [Architecture](#architecture)
4. [Initial VPS Setup](#initial-vps-setup)
5. [GitHub Repository Setup](#github-repository-setup)
6. [SSL Certificate Setup](#ssl-certificate-setup)
7. [Deployment Process](#deployment-process)
8. [Post-Deployment Configuration](#post-deployment-configuration)
9. [Monitoring & Maintenance](#monitoring--maintenance)
10. [Troubleshooting](#troubleshooting)
11. [Rollback Procedures](#rollback-procedures)

---

## Overview

This guide provides step-by-step instructions to deploy the Habit Reward Telegram Bot to a production environment using:

- **Docker Compose** for container orchestration
- **SQLite** database persisted on disk
- **Caddy** as reverse proxy with automatic HTTPS
- **GitHub Actions** for CI/CD automation
- **Let's Encrypt** (via Caddy) for free SSL certificates

**Deployment Flow:**
```
Push to GitHub (main) → GitHub Actions → CI checks (ci.yml) →
Build Docker Image → Push to Registry → SSH to VPS → Pull & Deploy → Verify
```

The deploy `test` job calls `.github/workflows/ci.yml` (YER-250), so production uses the same ruff, pytest, vitest, frontend build and Caddyfile checks as a pull request. The SSH host-key pin check is a separate `ssh-pin` job. If that gate is red and a hotfix cannot wait, use the manual fallback in `deployment/scripts/deploy-caddy.sh` (on the server the same script sits in `scripts/`, because `deployment/` is unpacked flat there).

---

## Prerequisites

### Required Services & Accounts

1. **VPS/Cloud Server**
   - Minimum specs: 1 CPU, 2GB RAM, 20GB storage
   - Ubuntu 22.04 LTS or similar Linux distribution
   - Root or sudo access
   - Static IP address

2. **Domain Name**
   - A registered domain pointed to your VPS IP
   - DNS A record: `yourdomain.com` → `VPS_IP_ADDRESS`
   - DNS A record: `www.yourdomain.com` → `VPS_IP_ADDRESS` (optional)

3. **Telegram Bot**
   - Bot token from [@BotFather](https://t.me/BotFather)
   - Bot should be created and ready to use

4. **GitHub Account**
   - Repository for your code
   - GitHub Actions enabled (free for public repos)

### Required Tools (on your local machine)

- Git
- SSH client
- Text editor

---

## Architecture

### Container Architecture

```
┌─────────────────────────────────────────────────────────┐
│                       VPS Server                        │
│                                                         │
│  ┌──────────────────────────────────────────────────┐  │
│  │               Docker Network                     │  │
│  │                                                  │  │
│  │  ┌─────────┐  ┌──────────┐                     │  │
│  │  │  Caddy  │  │   Web    │                     │  │
│  │  │ (Proxy) │←→│ (Django  │                     │  │
│  │  │         │  │   + Bot) │                     │  │
│  │  └────┬────┘  └──────────┘                     │  │
│  │       │                                          │  │
│  └───────┼──────────────────────────────────────────┘  │
│          │                                             │
└──────────┼─────────────────────────────────────────────┘
           │
     ┌─────┴─────┐
     │  Internet │
     │ (Port 443)│
     └───────────┘
```

### Data Persistence

- **SQLite Data**: bind mount `deployment/docker/data/db.sqlite3` → `/app/data/db.sqlite3`
- **Static Files**: bind mount `deployment/docker/staticfiles` → `/app/staticfiles`
- **Caddy Certificates/State**: docker volumes `caddy_data` / `caddy_config`

---

## Initial VPS Setup

### Step 1: Connect to Your VPS

```bash
ssh root@YOUR_VPS_IP
```

### Step 2: Update System

```bash
apt update && apt upgrade -y
```

### Step 3: Install Docker

```bash
# Install required packages
apt install -y apt-transport-https ca-certificates curl software-properties-common

# Add Docker's official GPG key
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg

# Add Docker repository
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null

# Install Docker
apt update
apt install -y docker-ce docker-ce-cli containerd.io

# Start and enable Docker
systemctl start docker
systemctl enable docker

# Verify installation
docker --version
```

### Step 4: Install Docker Compose

```bash
# Download Docker Compose
DOCKER_COMPOSE_VERSION="2.24.0"
curl -L "https://github.com/docker/compose/releases/download/v${DOCKER_COMPOSE_VERSION}/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose

# Make executable
chmod +x /usr/local/bin/docker-compose

# Verify installation
docker-compose --version
```

### Step 5: Create Deployment User (Recommended)

```bash
# Create deploy user
adduser deploy

# Add to docker group
usermod -aG docker deploy

# Grant sudo privileges (if needed)
usermod -aG sudo deploy

# Switch to deploy user
su - deploy
```

### Step 6: Create Deployment Directory

```bash
mkdir -p /home/deploy/habit_reward_bot
cd /home/deploy/habit_reward_bot
```

### Step 7: Configure Firewall

```bash
# Allow SSH, HTTP, HTTPS
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp

# Enable firewall
ufw enable

# Check status
ufw status
```

### Step 8: Generate SSH Key for GitHub Actions

```bash
# On your VPS, generate SSH key pair
ssh-keygen -t ed25519 -C "github-actions-deploy" -f ~/.ssh/github_actions -N ""

# Display public key (add this to ~/.ssh/authorized_keys)
cat ~/.ssh/github_actions.pub

# Add public key to authorized_keys
cat ~/.ssh/github_actions.pub >> ~/.ssh/authorized_keys

# Display private key (add this to GitHub Secrets)
cat ~/.ssh/github_actions
```

**Save the private key** - you'll add it to GitHub Secrets later.

---

## GitHub Repository Setup

### Step 1: Configure Repository Secrets

Go to your GitHub repository: **Settings → Secrets and variables → Actions → New repository secret**

Add the following secrets:

#### Database Secrets
Production uses SQLite (no separate DB container). The deploy workflow sets:

```
DATABASE_URL=sqlite:////app/data/db.sqlite3
```

#### Django Secrets
```
DJANGO_SECRET_KEY=<generate-with-python>
API_SECRET_KEY=<generate-with-openssl>
ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com
CSRF_TRUSTED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
```

To generate `DJANGO_SECRET_KEY`:
```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

To generate `API_SECRET_KEY` (signs the REST API's JWTs, must differ from `DJANGO_SECRET_KEY`):
```bash
openssl rand -hex 32
```

The deploy stops before it touches the server if either key is missing or weak.

#### Telegram Secrets
```
TELEGRAM_BOT_TOKEN=<your-bot-token-from-botfather>
TELEGRAM_WEBHOOK_URL=https://yourdomain.com/webhook/telegram
```

#### Superuser Secrets
```
DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_EMAIL=admin@yourdomain.com
DJANGO_SUPERUSER_PASSWORD=<generate-strong-password>
```

#### Deployment Secrets
```
SERVER_HOST=<your-vps-ip-or-domain>
SSH_USER=deploy
SSH_PRIVATE_KEY=<paste-private-key-from-step-8>
DEPLOY_PATH=/home/deploy/habit_reward_bot
```

#### SSH Host Key (repository variable)
Add under **Settings → Secrets and variables → Actions → Variables** (a variable, not a secret):

```
PRODUCTION_SSH_HOST_KEY=ssh-ed25519 AAAA...
```

The deploy trusts only this key for `SERVER_HOST` (`StrictHostKeyChecking=yes`, no `ssh-keyscan`),
and fails if the variable is empty. `scripts/pin_ssh_host_key.sh` writes that pin and an
`~/.ssh/config` block so later `ssh`/`scp` calls stay strict. Both SSH jobs, including
`prune-images`, check out the repository so that script is on disk. It is the same droplet,
and the same value, as in progrev-stories.
Read it on the server with `cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub`, and compare the
fingerprint (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`) with the one the deploy log prints
in "Pin SSH host key". Deploys fail from the moment the server's host key changes until the
variable matches it: after a server rebuild or key rotation, update `PRODUCTION_SSH_HOST_KEY` right
away, then re-run the deploy. No `ssh-keyscan` step is needed for the workflow.
The pin step overwrites `~/.ssh/known_hosts` with this one entry, so any other host these jobs
ssh to (for example `git@github.com`) needs its own pinned line. `SERVER_HOST` is written as is,
so SSH must stay on port 22; a non-default port needs the `[host]:port` form in that line.
`scripts/check_deploy_ssh_pin.sh` scans every workflow under `.github/workflows/` and blocks
changes that bring `ssh-keyscan` back or drop strict checking.

#### GitHub Token (automatic)
The `GITHUB_TOKEN` is automatically provided by GitHub Actions.

### Step 2: Enable GitHub Actions

1. Go to **Settings → Actions → General**
2. Under "Actions permissions", select **Allow all actions and reusable workflows**
3. Under "Workflow permissions", select **Read and write permissions**
4. Click **Save**

### Step 3: Enable GitHub Container Registry

1. Go to **Settings → Packages**
2. Make sure package visibility is set appropriately (public or private)
3. No additional setup needed - GitHub Actions will automatically push images

---

## SSL Certificate (Automatic)

HTTPS is handled by Caddy. Certificates are provisioned and renewed automatically after the containers start.

To debug HTTPS issues:

```bash
cd /home/deploy/habit_reward_bot
docker-compose --env-file .env -f docker/docker-compose.yml logs -f caddy
```

---

## Deployment Process

### Method 1: Automated Deployment (Recommended)

Once everything is set up, deployment is automatic:

1. **Commit and push to main branch:**
   ```bash
   git add .
   git commit -m "feat: add new feature"
   git push origin main
   ```

2. **Monitor GitHub Actions:**
   - Go to **Actions** tab in your GitHub repository
   - Watch the workflow progress
   - Check for any errors

3. **Verify deployment:**
   - SSH to your VPS
   - Check container status:
     ```bash
     cd /home/deploy/habit_reward_bot
     docker-compose --env-file .env -f docker/docker-compose.yml ps
     ```

### Method 2: Manual Deployment

If you need to deploy manually:

1. **SSH to your VPS:**
   ```bash
   ssh deploy@YOUR_VPS_IP
   cd /home/deploy/habit_reward_bot
   ```

2. **Clone or pull repository:**
   ```bash
   # First time
   git clone https://github.com/YOUR_USERNAME/habit_reward.git .

   # Updates
   git pull origin main
   ```

3. **Create .env file:**
   ```bash
   cp .env.example .env
   nano .env  # Edit with your actual values
   ```

4. **(Optional) Update Caddyfile:**
   ```bash
   nano caddy/Caddyfile
   ```

5. **Start containers:**
   ```bash
   docker-compose --env-file .env -f docker/docker-compose.yml up -d

   # View logs
   docker-compose --env-file .env -f docker/docker-compose.yml logs -f
   ```

---

## Post-Deployment Configuration

### Step 1: Verify Containers Are Running

```bash
docker-compose --env-file .env -f docker/docker-compose.yml ps
```

Expected output:
```
NAME                    STATUS    PORTS
habit_reward_web        Up        8000/tcp
habit_reward_caddy      Up        0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp
```

### Step 2: Check Application Logs

```bash
# All containers
docker-compose --env-file .env -f docker/docker-compose.yml logs

# Specific container
docker-compose --env-file .env -f docker/docker-compose.yml logs web
docker-compose --env-file .env -f docker/docker-compose.yml logs caddy
```

### Step 3: Verify Database Migrations

```bash
docker-compose --env-file .env -f docker/docker-compose.yml exec web python manage.py showmigrations
```

All migrations should show `[X]` indicating they've been applied.

### Step 4: Access Django Admin

1. Open browser: `https://yourdomain.com/admin/`
2. Login with superuser credentials (from GitHub Secrets)
3. Verify you can see the admin panel

### Step 5: Test Telegram Bot

1. Open Telegram and find your bot
2. Send `/start` command
3. Verify bot responds

### Step 6: Verify Webhook

```bash
docker-compose --env-file .env -f docker/docker-compose.yml exec web python -c "
import asyncio
from telegram import Bot

async def check_webhook():
    bot = Bot('YOUR_BOT_TOKEN')
    info = await bot.get_webhook_info()
    print(f'Webhook URL: {info.url}')
    print(f'Pending updates: {info.pending_update_count}')

asyncio.run(check_webhook())
"
```

---

## Monitoring & Maintenance

### Daily Monitoring

**View Logs:**
```bash
docker-compose --env-file .env -f docker/docker-compose.yml logs -f --tail=100
```

**Check Container Health:**
```bash
docker-compose --env-file .env -f docker/docker-compose.yml ps
docker stats
```

**Database Size (SQLite file):**
```bash
ls -lh docker/data/db.sqlite3
```

### Backup Database (SQLite)

**Create Backup (on VPS):**
```bash
cp docker/data/db.sqlite3 docker/data/db.sqlite3.backup_$(date +%Y%m%d_%H%M%S)
```

**Restore from Backup (on VPS):**
```bash
docker-compose --env-file .env -f docker/docker-compose.yml stop web
cp docker/data/db.sqlite3.backup_YYYYMMDD_HHMMSS docker/data/db.sqlite3
docker-compose --env-file .env -f docker/docker-compose.yml start web
```

### Update Application

**Automated (via GitHub Actions):**
Just push to main branch - GitHub Actions handles everything.

**Manual Update:**
```bash
cd /home/deploy/habit_reward_bot
git pull origin main
docker-compose --env-file .env -f docker/docker-compose.yml pull web
docker-compose --env-file .env -f docker/docker-compose.yml up -d
```

### Renew SSL Certificates

Certificates are managed by Caddy automatically. If HTTPS looks broken, check the Caddy logs and DNS.

---

## Troubleshooting

### Issue: Containers Won't Start

**Solution:**
```bash
# Check logs
docker-compose --env-file .env -f docker/docker-compose.yml logs

# Check .env file
cat .env

# Verify syntax
docker-compose --env-file .env -f docker/docker-compose.yml config
```

### Issue: Database / Persistence Failed

**Solution:**
```bash
# Check DATABASE_URL in .env
grep DATABASE_URL .env

# Check SQLite file exists and is writable by the container
ls -la docker/data/db.sqlite3
```

### Issue: Reverse Proxy 502 Bad Gateway

**Solution:**
```bash
# Check if web container is running
docker-compose --env-file .env -f docker/docker-compose.yml ps web

# Check web logs
docker-compose --env-file .env -f docker/docker-compose.yml logs web

# Check reverse proxy logs
docker-compose --env-file .env -f docker/docker-compose.yml logs caddy

# Restart web container
docker-compose --env-file .env -f docker/docker-compose.yml restart web
```

### Issue: SSL Certificate Error

**Solution:**
```bash
# Check Caddy logs and DNS
docker-compose --env-file .env -f docker/docker-compose.yml logs caddy
```

### Issue: Telegram Webhook Not Working

**Solution:**
```bash
# Check webhook URL
docker-compose --env-file .env -f docker/docker-compose.yml exec web python -c "
import asyncio
from telegram import Bot
async def check():
    bot = Bot('$TELEGRAM_BOT_TOKEN')
    info = await bot.get_webhook_info()
    print(info)
asyncio.run(check())
"

# Manually set webhook
docker-compose --env-file .env -f docker/docker-compose.yml exec web python -c "
import asyncio
from telegram import Bot
async def set_webhook():
    bot = Bot('$TELEGRAM_BOT_TOKEN')
    await bot.set_webhook('$TELEGRAM_WEBHOOK_URL')
    print('Webhook set')
asyncio.run(set_webhook())
"

# Check HTTPS is working
curl -I https://yourdomain.com/webhook/telegram
```

### Issue: Out of Disk Space

**Solution:**
```bash
# Check disk usage
df -h

# Remove old habit-reward images, keep the running one plus two for rollback
cd /home/deploy/habit_reward_bot && bash scripts/prune-images.sh

# Remove dangling layers. Not `prune -a`: it deletes the rollback images
# of every project on this server.
docker image prune -f

# Remove unused volumes
docker volume prune -f

# Remove old logs
docker-compose --env-file .env -f docker/docker-compose.yml logs --no-log-prefix | tail -n 1000 > recent.log
# Then manually clean log files
```

---

## Rollback Procedures

### Rollback to Previous Image

Every deploy runs an image tagged with its full commit SHA, and the server keeps
the running image plus the two before it. To go back to one of them:

```bash
cd /home/deploy/habit_reward_bot

# Pick a tag (match it against `git log` on main)
docker images ghcr.io/erzhan12/habit-reward

# Pin it and recreate only web
sed -i "s|^IMAGE_TAG=.*|IMAGE_TAG='<commit-sha>'|" .env
docker-compose --env-file .env -f docker/docker-compose.yml up -d --no-deps --pull never web

# Expect "healthy" within about a minute
docker inspect habit_reward_web --format '{{.Config.Image}} {{.State.Health.Status}}'
```

- Do not run `down`: it also stops Caddy, which serves every `*.habitreward.org` site.
- Keep `--pull never`: the image is already on the server, and the registry login
  from the last deploy has expired, so a pull would fail.
- The next push to main deploys that commit and ends the rollback. Revert the bad
  commit first.
- Rolling back does not undo database migrations. If the bad release added one,
  see below before starting the old image.

### Rollback Database Migration

```bash
# List migrations
docker-compose --env-file .env -f docker/docker-compose.yml exec web python manage.py showmigrations

# Rollback to specific migration
docker-compose --env-file .env -f docker/docker-compose.yml exec web python manage.py migrate core 0001_initial

# Restart web container
docker-compose --env-file .env -f docker/docker-compose.yml restart web
```

---

## Security Best Practices

1. **Never commit .env file** - it contains secrets
2. **Use strong passwords** - generate with: `openssl rand -base64 32`
3. **Keep system updated** - `apt update && apt upgrade`
4. **Limit SSH access** - use SSH keys, disable password auth
5. **Enable firewall** - only allow necessary ports
6. **Regular backups** - automate database backups
7. **Monitor logs** - check for suspicious activity
8. **Rotate secrets** - periodically change passwords and keys

---

## Additional Resources

- [Docker Documentation](https://docs.docker.com/)
- [Docker Compose Documentation](https://docs.docker.com/compose/)
- [Django Deployment Checklist](https://docs.djangoproject.com/en/5.0/howto/deployment/checklist/)
- [Telegram Bot API](https://core.telegram.org/bots/api)
- [Let's Encrypt Documentation](https://letsencrypt.org/docs/)
- [GitHub Actions Documentation](https://docs.github.com/en/actions)

---

## Support

If you encounter issues not covered in this guide:

1. Check application logs
2. Review GitHub Actions workflow logs
3. Search for similar issues in the repository
4. Create a new issue with:
   - Detailed description
   - Error messages
   - Logs (redact sensitive info)
   - Steps to reproduce

---

**Last Updated:** 2025-11-08
**Version:** 1.0.0
