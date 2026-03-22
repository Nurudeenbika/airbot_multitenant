<div align="center">

# AirBot

### Multi-Tenant WhatsApp Airtime & Data Platform

**Django · PostgreSQL · Twilio · VTpass · Paystack**

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python)](https://python.org)
[![Django](https://img.shields.io/badge/Django-4.2-green?style=flat-square&logo=django)](https://djangoproject.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-blue?style=flat-square&logo=postgresql)](https://postgresql.org)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

One deployment. Unlimited companies. Each with their own branded bot, users, pricing, API keys, and admin portal.

</div>

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Database Setup](#database-setup)
- [Running the Application](#running-the-application)
- [Webhook Setup](#webhook-setup)
- [Bot Conversation Flow](#bot-conversation-flow)
- [Admin Portal](#admin-portal)
- [Multi-Tenancy](#multi-tenancy)
- [Revenue Model](#revenue-model)
- [Management Commands](#management-commands)
- [API Integrations](#api-integrations)
- [Production Deployment](#production-deployment)
- [Project Structure](#project-structure)
- [Contributing](#contributing)

---

## Overview

AirBot is a production-ready SaaS platform that allows multiple businesses (tenants) to run their own branded WhatsApp chatbot for selling airtime and data bundles to their customers. Each tenant operates in complete isolation — their own users, their own product catalogue, their own payment accounts, and their own admin dashboard — all powered by a single Django deployment backed by PostgreSQL.

The platform owner earns revenue through subscription plans, per-transaction commissions, or reseller markups. All three models can be combined.

---

## Features

### Bot Capabilities
- **Buy Airtime** — purchase airtime for any Nigerian network (MTN, Airtel, Glo, 9mobile)
- **Buy Data** — browse and purchase data bundles with per-tenant pricing
- **Fund Wallet** — top up wallet balance via Paystack payment link
- **Wallet Balance** — instant balance check
- **Transaction History** — last 5 transactions on demand
- **Secure PIN** — SHA-256 hashed 4-digit PIN per user
- **Global shortcuts** — `MENU`, `BALANCE`, `HISTORY`, `CANCEL`, `LOGOUT`, `HELP` work anytime

### Multi-Tenancy
- Unlimited tenants on a single deployment
- Full data isolation — tenants never see each other's data
- Per-tenant branding (bot name, welcome message, support number)
- Per-tenant API credentials (Twilio, VTpass, Paystack) with platform fallback
- Per-tenant data plan catalogue with independent pricing
- Slug-based webhook routing (`/webhook/<slug>/whatsapp/`)

### Admin Portal
- **Super admin** — full platform visibility, tenant management, revenue dashboard
- **Tenant admin** — scoped to their own users, plans, transactions, and message logs
- Rich transaction list with status badges and daily volume stats
- Data plan margin tracking (price vs cost)
- Message log audit trail for every inbound and outbound message

### Platform Revenue
- Subscription plans (Free / Starter / Business / Enterprise)
- Per-transaction commission percentage
- Reseller markup on data plan costs
- Daily revenue snapshots per tenant

---

## Architecture

```
WhatsApp User
     │
     ▼
  Twilio
     │  POST
     ▼
/webhook/<slug>/whatsapp/
     │
     ├── Resolve Tenant by slug
     │
     ├── handler.process_message(tenant, phone, body)
     │        │
     │        ├── ConversationSession (state machine)
     │        ├── BotUser (wallet, PIN, registration)
     │        └── Services (VTpass · Paystack · Twilio)
     │
     └── TwiML response → Twilio → WhatsApp User

PostgreSQL ◄─── All models carry a tenant FK
```

---

## Prerequisites

| Requirement | Version |
|---|---|
| Python | 3.10 or higher |
| PostgreSQL | 15 or higher |
| ngrok (development) | Latest |
| Twilio account | WhatsApp sandbox or approved number |
| VTpass account | Sandbox or live |
| Paystack account | Test or live keys |

---

## Installation

**1. Clone the repository**

```bash
git clone https://github.com/your-org/airbot.git
cd airbot
```

**2. Create and activate a virtual environment**

```bash
python -m venv venv

# macOS / Linux
source venv/bin/activate

# Windows
venv\Scripts\activate
```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

---

## Configuration

**1. Copy the environment template**

```bash
cp .env.example .env
```

**2. Edit `.env` with your values**

```env
# Django
SECRET_KEY=your-long-random-secret-key
DEBUG=True
ALLOWED_HOSTS=*

# PostgreSQL
DATABASE_URL=postgres://airbot:yourpassword@localhost:5432/airbot_db
DB_SSL=False

# Twilio (platform-level fallback)
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886

# VTpass
VTPASS_API_KEY=your_vtpass_api_key
VTPASS_SECRET_KEY=your_vtpass_secret_key
VTPASS_BASE_URL=https://sandbox.vtpass.com/api

# Paystack
PAYSTACK_SECRET_KEY=sk_test_xxxxxxxxxxxxxxxxxxxx
PAYSTACK_PUBLIC_KEY=pk_test_xxxxxxxxxxxxxxxxxxxx

# Platform commission
PLATFORM_COMMISSION_PCT=1.5
```

> **Note:** Platform-level credentials are used as fallbacks when a tenant has not configured their own keys. Each tenant can override these in the admin panel.

---

## Database Setup

**1. Create the PostgreSQL database and user**

```bash
psql -U postgres
```

```sql
CREATE USER airbot WITH PASSWORD 'yourpassword';
CREATE DATABASE airbot_db OWNER airbot;
GRANT ALL PRIVILEGES ON DATABASE airbot_db TO airbot;
\q
```

**2. Run migrations**

```bash
python manage.py migrate
```

**3. Seed demo data**

```bash
python manage.py seed_tenants
```

This creates:

| Account | Username | Password | Access |
|---|---|---|---|
| Super Admin | `platform_admin` | `admin123` | Full platform |
| Tenant Admin | `acedata_admin` | `demo1234` | AceData Nigeria only |
| Tenant Admin | `quickair_admin` | `demo1234` | QuickAir NG only |

Networks (MTN, Airtel, Glo, 9mobile) and data plans are created per tenant.

---

## Running the Application

**Start the development server**

```bash
python manage.py runserver
```

**Expose to the internet (required for Twilio webhooks)**

```bash
ngrok http 8000
# Copy the https URL, e.g. https://abc123.ngrok.io
```

The Django admin is available at `http://localhost:8000/admin/`.

---

## Webhook Setup

### Twilio WhatsApp Sandbox

1. Log in to [twilio.com](https://twilio.com) → Messaging → Try it out → Send a WhatsApp message
2. Follow the on-screen steps to join the sandbox
3. Set the "When a message comes in" webhook to your tenant's URL:

```
https://abc123.ngrok.io/webhook/acedata/whatsapp/
```

Each tenant requires their own webhook URL in Twilio:

| Tenant | Webhook URL |
|---|---|
| AceData Nigeria | `https://yourapp.com/webhook/acedata/whatsapp/` |
| QuickAir NG | `https://yourapp.com/webhook/quickair/whatsapp/` |

### Paystack Webhooks

In Paystack Dashboard → Settings → API Keys & Webhooks, add the webhook URL for each tenant:

```
https://yourapp.com/webhook/acedata/paystack/
```

### Full Endpoint Reference

```
POST  /webhook/<slug>/whatsapp/           Receives WhatsApp messages from Twilio
POST  /webhook/<slug>/paystack/           Receives payment events from Paystack
GET   /webhook/<slug>/paystack/callback/  Browser redirect after payment completion
GET   /webhook/health/                    Platform health check
GET   /admin/                             Django admin portal
```

---

## Bot Conversation Flow

### New User Registration

```
User:  Hi
Bot:   Welcome to AceBot! Reply REGISTER to create your account.

User:  REGISTER
Bot:   What's your full name?

User:  Chidi Okeke
Bot:   Create a 4-digit PIN for your account:

User:  1234
Bot:   Confirm your PIN (enter it again):

User:  1234
Bot:   ✅ Registration complete! Welcome, Chidi! 🎉
       Wallet balance: ₦0.00
       [Main menu displayed]
```

### Buy Airtime

```
User:  1              → Select "Buy Airtime"
Bot:   Select network (MTN / Airtel / Glo / 9mobile)

User:  1              → MTN selected
Bot:   Enter the phone number to top up

User:  08012345678
Bot:   Enter airtime amount (₦) — Min ₦50, Max ₦50,000
       Your wallet: ₦2,000.00

User:  500
Bot:   Confirm: MTN airtime ₦500 to 08012345678?
       Wallet after: ₦1,500.00 — Reply YES to confirm

User:  YES
Bot:   ✅ Airtime Sent! 08012345678 received ₦500 (MTN)
       New balance: ₦1,500.00
```

### Buy Data

```
User:  2              → Select "Buy Data"
Bot:   Select network

User:  2              → Airtel selected
Bot:   Enter the phone number to top up

User:  08098765432
Bot:   Airtel Data Plans:
       1. 500MB – 14 days → ₦200
       2. 1.5GB – 30 days → ₦500
       3. 3GB – 30 days   → ₦1,000

User:  3              → 3GB plan selected
Bot:   Confirm: Airtel 3GB – 30 days → ₦1,000 for 08098765432?

User:  YES
Bot:   ✅ Data Bundle Activated! Airtel 3GB – 30 days
       New balance: ₦1,000.00
```

### Fund Wallet

```
User:  3              → Select "Fund Wallet"
Bot:   Enter the amount you want to add (₦) — Minimum ₦100

User:  2000
Bot:   💳 Fund Wallet – ₦2,000.00
       Click to pay: 🔗 https://paystack.com/pay/...
       ⏱ Link expires in 30 minutes.
       Your wallet will be credited automatically after payment.
```

### Global Commands

| Command | Description |
|---|---|
| `MENU` or `START` | Return to the main menu |
| `BALANCE` or `BAL` | Check current wallet balance |
| `HISTORY` or `HIST` | View last 5 transactions |
| `CANCEL` | Cancel the current action and return to menu |
| `LOGOUT` | Log out of the current session |
| `HELP` | Display all available commands |

---

## Admin Portal

Access at `/admin/` using any admin account.

### Super Admin (`platform_admin`)

Full platform visibility across all tenants:

| Section | Capabilities |
|---|---|
| **Tenants** | Create/edit companies, manage API keys, view 30-day volume |
| **Tenant Admin Users** | Create and link staff accounts to tenants |
| **Bot Users** | View all end-users, wallet balances, verification status |
| **Transactions** | Full audit trail with status badges, daily/total volume stats |
| **Networks** | Manage network providers per tenant |
| **Data Plans** | Configure plans with cost, price, and margin tracking |
| **Message Logs** | Every inbound and outbound WhatsApp message |
| **Platform Revenue** | Daily commission snapshots per tenant |

### Tenant Admin (`acedata_admin`)

Logs into the same `/admin/` URL but is silently scoped to their company's data only. The restriction is enforced server-side on every query — it is not just a UI filter.

Tenant admins can see and manage: their own bot users, data plans, transactions, and message logs. They cannot see other tenants, platform revenue, or other tenants' API keys.

---

## Multi-Tenancy

### Data Isolation

Every data model carries a `tenant` ForeignKey:

```
Tenant
 ├── Network
 ├── DataPlan
 ├── BotUser
 │    ├── ConversationSession
 │    ├── Transaction
 │    ├── MessageLog
 │    └── WalletFundingRequest
 └── PlatformRevenue
```

The `TenantScopedAdmin` base class overrides `get_queryset()` on every admin view. Superusers bypass the filter and see everything. All other admin users are silently scoped to their tenant.

### Adding a New Tenant

**Via Django Admin**

1. Log in as `platform_admin` → Tenants → Add Tenant
2. Fill in: name, slug, bot name, WhatsApp number
3. Optionally enter their own Twilio / VTpass / Paystack credentials
4. Save — their webhook is live immediately at `/webhook/<slug>/whatsapp/`
5. Add Networks and Data Plans linked to the new tenant
6. Create a Django User → Tenant Admin Users → link the user to the tenant

**Via management command**

```bash
python manage.py seed_tenants   # re-runs safely; skips existing records
```

### Credential Fallback Chain

When a request arrives for a tenant, credentials are resolved in this order:

```
1. Tenant's own key   (stored in the Tenant model, set via admin)
2. Platform-level key (from .env / environment variables)
```

A new tenant works immediately using shared platform credentials and can switch to their own keys at any time with no downtime.

---

## Revenue Model

Three monetisation strategies — fully combinable.

### Option A — Subscription Plans

Assign a `plan` to each tenant. Plans map to monthly fees you invoice outside the system.

| Plan | Monthly Fee |
|---|---|
| Free | ₦0 |
| Starter | ₦5,000 |
| Business | ₦15,000 |
| Enterprise | Custom |

### Option B — Per-Transaction Commission

Set `commission_pct` on the tenant (e.g. `1.5` for 1.5%). Every successful transaction records:

```
commission_amount = transaction_amount × commission_pct ÷ 100
```

Aggregated daily by the `snapshot_revenue` command into the `PlatformRevenue` table.

### Option C — Reseller Markup

Set `reseller_markup_pct` on the tenant. The seeder applies this to plan prices automatically:

```
plan price = base cost × (1 + markup ÷ 100)
```

The `DataPlan` model stores both `cost` and `price`; margin is visible in the admin.

---

## Management Commands

### `seed_tenants`

Creates demo tenants, admin users, networks, and data plans for development.

```bash
python manage.py seed_tenants
```

Safe to re-run — uses `get_or_create` throughout; existing records are not duplicated.

### `snapshot_revenue`

Aggregates daily transaction volume and commission per tenant into `PlatformRevenue`.

```bash
# Snapshot today
python manage.py snapshot_revenue

# Snapshot a specific past date
python manage.py snapshot_revenue --date 2025-06-01
```

Schedule this to run nightly:

```bash
# crontab -e
0 1 * * * /path/to/venv/bin/python /path/to/manage.py snapshot_revenue
```

---

## API Integrations

### Twilio

Used for receiving and sending WhatsApp messages.

| Setting | Description |
|---|---|
| Account SID | From the Twilio Console dashboard |
| Auth Token | From the Twilio Console dashboard |
| WhatsApp Number | Sandbox: `whatsapp:+14155238886` |

Twilio signature validation is included in `views.py` (commented out). Uncomment the validator block before going to production.

### VTpass

Used for airtime top-up and data bundle fulfillment.

| Environment | Base URL |
|---|---|
| Sandbox | `https://sandbox.vtpass.com/api` |
| Production | `https://vtpass.com/api` |

Set `vtpass_base_url` per tenant via the admin, or set `VTPASS_BASE_URL` globally in `.env`.

### Paystack

Used for wallet funding via card or bank transfer. Paystack fires a `charge.success` webhook event after a successful payment. The platform verifies the signature using the tenant's secret key, credits the user's wallet, and sends a WhatsApp confirmation automatically.

---

## Production Deployment

### Environment Variables

```env
DEBUG=False
SECRET_KEY=<64-char-random-string>
ALLOWED_HOSTS=yourdomain.com
DATABASE_URL=postgres://user:pass@host:5432/dbname
DB_SSL=True
```

### Gunicorn

```bash
# Collect static files
python manage.py collectstatic --no-input

# Run with Gunicorn
gunicorn airtime_bot.wsgi:application \
  --bind 0.0.0.0:8000 \
  --workers 4 \
  --timeout 120 \
  --access-logfile -
```

### Nginx

```nginx
server {
    listen 443 ssl;
    server_name yourdomain.com;

    ssl_certificate     /etc/ssl/certs/yourdomain.crt;
    ssl_certificate_key /etc/ssl/private/yourdomain.key;

    location /static/ {
        alias /path/to/staticfiles/;
        expires 30d;
    }

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Real-IP         $remote_addr;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
    }
}
```

### Cloud Providers

The application deploys to any standard cloud provider with no code changes — just set the environment variables.

| Provider | Notes |
|---|---|
| **Railway** | Connect a Postgres plugin; `DATABASE_URL` is set automatically |
| **Render** | Create a Postgres service; copy the external URL to `DATABASE_URL` |
| **Heroku** | `heroku addons:create heroku-postgresql` sets `DATABASE_URL` automatically |
| **DigitalOcean App Platform** | Attach a managed Postgres database in the app spec |
| **Supabase / Neon** | Copy the connection string; set `DB_SSL=True` |

### Production Checklist

- [ ] `DEBUG=False`
- [ ] Strong, unique `SECRET_KEY` (64+ characters)
- [ ] `ALLOWED_HOSTS` set to your domain
- [ ] `DB_SSL=True` for cloud-hosted Postgres
- [ ] Static files collected (`manage.py collectstatic`)
- [ ] Twilio signature validation enabled in `views.py`
- [ ] VTpass base URL switched to `https://vtpass.com/api`
- [ ] All tenant Paystack keys set to live credentials
- [ ] Paystack webhook URLs registered per tenant
- [ ] Daily cron for `snapshot_revenue`
- [ ] HTTPS / SSL certificate in place
- [ ] Consider `django-encrypted-fields` to encrypt tenant API keys at rest

---

## Project Structure

```
airbot_multitenant/
│
├── airtime_bot/                     # Django project config
│   ├── settings.py                  # All settings, env vars, platform credentials
│   ├── urls.py                      # Root URL routing
│   └── wsgi.py                      # WSGI entrypoint for Gunicorn
│
├── bot/                             # Core application
│   ├── models.py                    # Tenant + 8 tenant-scoped models
│   ├── admin.py                     # TenantScopedAdmin + all admin classes
│   ├── views.py                     # Webhook views (slug-routed per tenant)
│   ├── handler.py                   # Conversation state machine (15 states)
│   ├── services.py                  # VTpass, Paystack, wallet, Twilio logic
│   ├── urls.py                      # /webhook/<slug>/... URL patterns
│   ├── apps.py
│   └── management/
│       └── commands/
│           ├── seed_tenants.py      # Bootstrap demo tenants and data
│           └── snapshot_revenue.py  # Daily revenue aggregation cron
│
├── templates/
│   └── admin/                       # Admin template overrides
│
├── static/
│   ├── css/
│   └── js/
│
├── requirements.txt
├── manage.py
├── .env.example
└── README.md
```

---

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature-name`
3. Commit your changes: `git commit -m 'Add your feature'`
4. Push to the branch: `git push origin feature/your-feature-name`
5. Open a Pull Request

Please ensure that any new models include the `tenant` ForeignKey and are registered with `TenantScopedAdmin` to maintain data isolation.

---

<div align="center">

Built with Django · PostgreSQL · Twilio · VTpass · Paystack

</div>