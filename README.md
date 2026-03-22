# 🤖 AirBot — Multi-Tenant WhatsApp Airtime & Data Platform

One Django deployment. Unlimited companies. Each with their own branded bot,
own users, own pricing, own API keys, and own restricted admin portal.

---

## 📁 Project Structure

```
airbot_multitenant/
├── airtime_bot/
│   ├── settings.py          # All settings + platform-level fallback credentials
│   └── urls.py              # Root URL config
├── bot/
│   ├── models.py            # Tenant + all 8 scoped models
│   ├── admin.py             # TenantScopedAdmin base + all admin classes
│   ├── views.py             # Webhook endpoints (slug-routed)
│   ├── handler.py           # Tenant-aware conversation state machine
│   ├── services.py          # VTpass / Paystack / wallet (per-tenant credentials)
│   ├── urls.py              # /webhook/<slug>/whatsapp/ etc.
│   └── management/commands/
│       ├── seed_tenants.py      # Create demo companies
│       └── snapshot_revenue.py  # Daily revenue aggregation
├── requirements.txt
├── manage.py
└── .env.example
```

---

## 🚀 Quick Start

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in platform-level API keys

python manage.py migrate
python manage.py seed_tenants # creates 2 demo tenants + admin users
python manage.py runserver

# Expose to internet for Twilio
ngrok http 8000
```

---

## 🌐 Webhook URLs (per tenant)

Each company gets their own set of endpoints using their slug:

```
POST https://yourapp.com/webhook/acedata/whatsapp/       ← AceData's Twilio webhook
POST https://yourapp.com/webhook/acedata/paystack/       ← AceData's Paystack webhook
GET  https://yourapp.com/webhook/acedata/paystack/callback/

POST https://yourapp.com/webhook/quickair/whatsapp/      ← QuickAir's Twilio webhook
POST https://yourapp.com/webhook/quickair/paystack/
```

Set each company's Twilio Sandbox webhook to their URL.

---

## 👤 Admin Access Levels

| Role | Login | Sees |
|---|---|---|
| **Super Admin** | `/admin/` — platform_admin / admin123 | All tenants, all transactions, all revenue |
| **Tenant Admin** | `/admin/` — acedata_admin / demo1234 | Only AceData's users, plans, transactions |
| **Tenant Admin** | `/admin/` — quickair_admin / demo1234 | Only QuickAir's users, plans, transactions |

Tenant admins cannot see other tenants' data. The `TenantScopedAdmin` base class
enforces this via `get_queryset()` filtering on every model.

---

## 🏢 Tenant Configuration (via Admin)

Each tenant can configure in the Django admin:

**Bot Branding**
- Bot name (shown in all messages)
- Custom welcome message (supports `{name}` placeholder)
- Support phone number

**Their own API keys** (optional — falls back to platform keys if blank)
- Twilio SID + token + WhatsApp number
- VTpass API key + secret + environment URL
- Paystack secret + public key

**Pricing**
- Per-tenant data plan catalogue with their own prices
- `cost` field tracks real cost; `margin` is calculated automatically
- `reseller_markup_pct` applied automatically during seeding

**Revenue tracking**
- `commission_pct` — platform's cut on every transaction
- `reseller_markup_pct` — tenant's markup over base cost

---

## 💬 Bot Flow (same for all tenants, branded per tenant)

```
User → WhatsApp → Twilio → /webhook/acedata/whatsapp/
                                  ↓
                         Resolve Tenant (slug=acedata)
                                  ↓
                         handler.process_message(tenant, phone, body)
                                  ↓
                         All menus show "AceBot" branding
                         All API calls use AceData's VTpass/Paystack keys
                         All DB writes tagged with tenant FK
```

---

## 💰 Revenue Model Options

**Option A: Subscription** — charge each company a monthly fee (Starter ₦5k, Business ₦15k).
Set `plan` on the Tenant model; enforce limits in middleware.

**Option B: Per-transaction commission** — set `commission_pct` on the Tenant.
Every successful transaction records `commission_amount = amount × commission_pct / 100`.
The `snapshot_revenue` command aggregates this daily into `PlatformRevenue`.

**Option C: Reseller markup** — you supply airtime/data at cost; the tenant marks it up.
Set `reseller_markup_pct` on the Tenant. The `seed_tenants` command applies this
to plan prices automatically.

**All three can be combined.**

---

## 🔄 Adding a New Tenant (step by step)

1. Go to `/admin/` as super admin
2. Click **Tenants → Add Tenant**
3. Fill in: name, slug, bot name, WhatsApp number
4. Optionally add their own Twilio/VTpass/Paystack keys
5. Save — their webhook URL is immediately live at `/webhook/<slug>/whatsapp/`
6. Go to **Networks → Add** — create MTN, Airtel etc. linked to the new tenant
7. Go to **Data Plans → Add** — create their plan catalogue
8. Create a Django User, then **Tenant Admin Users → Add** to link them

Or run: `python manage.py seed_tenants` to populate demo data.

---

## 🗓 Cron / Scheduled Tasks

```bash
# Run daily (add to crontab or Celery beat)
python manage.py snapshot_revenue

# Or for a specific date:
python manage.py snapshot_revenue --date 2025-01-15
```

---

## 🚢 Production Checklist

- [ ] `DEBUG=False`
- [ ] Strong `SECRET_KEY`
- [ ] `ALLOWED_HOSTS` set to your domain
- [ ] Switch to PostgreSQL (`dj-database-url`)
- [ ] Use django-encrypted-fields for tenant API keys
- [ ] Enable Twilio signature validation in `views.py`
- [ ] Switch VTpass URLs to live (`https://vtpass.com/api`)
- [ ] Switch Paystack to live keys per tenant
- [ ] Set up daily cron for `snapshot_revenue`
- [ ] Serve behind Nginx + Gunicorn + SSL
