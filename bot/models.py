"""
models.py — Multi-tenant AirBot
Every model that holds business data carries a ForeignKey to Tenant.
Query discipline: always filter by tenant; never let cross-tenant data leak.
"""
import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.text import slugify


# ─────────────────────────────────────────────────────────────
# Tenant (one row per company that uses the platform)
# ─────────────────────────────────────────────────────────────

class Tenant(models.Model):
    """A company / reseller that runs their own branded WhatsApp bot."""

    PLAN_FREE       = 'free'
    PLAN_STARTER    = 'starter'
    PLAN_BUSINESS   = 'business'
    PLAN_ENTERPRISE = 'enterprise'
    PLAN_CHOICES = [
        (PLAN_FREE,       'Free'),
        (PLAN_STARTER,    'Starter  – ₦5,000/mo'),
        (PLAN_BUSINESS,   'Business – ₦15,000/mo'),
        (PLAN_ENTERPRISE, 'Enterprise – custom'),
    ]

    # Identity
    name   = models.CharField(max_length=150)
    slug   = models.SlugField(max_length=60, unique=True,
                              help_text="URL key, e.g. 'acedata'. Auto-filled if blank.")
    logo_url = models.URLField(blank=True)
    owner  = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                               related_name='owned_tenants',
                               help_text="Django admin user who manages this tenant")
    plan   = models.CharField(max_length=20, choices=PLAN_CHOICES, default=PLAN_FREE)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Bot branding
    bot_name       = models.CharField(max_length=80, default='AirBot',
                                      help_text="Name shown in bot greetings")
    welcome_message = models.TextField(
        blank=True,
        help_text="Custom welcome text. Use {name} for user's name, {bot} for bot name.")
    support_phone  = models.CharField(max_length=20, blank=True,
                                      help_text="Human agent number shown on errors")

    # Twilio (WhatsApp delivery)
    whatsapp_number   = models.CharField(max_length=30, blank=True,
                                         help_text="e.g. whatsapp:+2348012345678")
    twilio_account_sid = models.CharField(max_length=60, blank=True)
    twilio_auth_token  = models.CharField(max_length=60, blank=True)

    # VTpass (airtime & data fulfillment)
    vtpass_api_key    = models.CharField(max_length=120, blank=True)
    vtpass_secret_key = models.CharField(max_length=120, blank=True)
    vtpass_base_url   = models.URLField(
        default='https://sandbox.vtpass.com/api',
        help_text="Use https://vtpass.com/api for production")

    # Paystack (wallet funding)
    paystack_secret_key = models.CharField(max_length=120, blank=True)
    paystack_public_key = models.CharField(max_length=120, blank=True)

    # Revenue
    commission_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text="Platform commission on each transaction (%)")
    reseller_markup_pct = models.DecimalField(
        max_digits=5, decimal_places=2, default=0,
        help_text="Tenant markup on top of base cost (%)")

    class Meta:
        verbose_name = "Tenant"
        verbose_name_plural = "Tenants"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.slug})"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:60]
        super().save(*args, **kwargs)

    def effective_vtpass_key(self):
        from django.conf import settings
        return self.vtpass_api_key or settings.PLATFORM_VTPASS_API_KEY

    def effective_vtpass_secret(self):
        from django.conf import settings
        return self.vtpass_secret_key or settings.PLATFORM_VTPASS_SECRET_KEY

    def effective_vtpass_url(self):
        return self.vtpass_base_url

    def effective_paystack_secret(self):
        from django.conf import settings
        return self.paystack_secret_key or settings.PLATFORM_PAYSTACK_SECRET_KEY

    def effective_twilio_sid(self):
        from django.conf import settings
        return self.twilio_account_sid or settings.PLATFORM_TWILIO_ACCOUNT_SID

    def effective_twilio_token(self):
        from django.conf import settings
        return self.twilio_auth_token or settings.PLATFORM_TWILIO_AUTH_TOKEN

    def effective_whatsapp_number(self):
        from django.conf import settings
        return self.whatsapp_number or settings.PLATFORM_TWILIO_WA_NUMBER

    def get_welcome(self):
        if self.welcome_message:
            return self.welcome_message
        return f"Welcome to *{self.bot_name}!* 🤖\nYour smart airtime & data assistant."


# ─────────────────────────────────────────────────────────────
# TenantAdmin – extra admin users per tenant
# ─────────────────────────────────────────────────────────────

class TenantAdminUser(models.Model):
    """Links a Django User to a Tenant as an admin (not superuser)."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='admin_users')
    user   = models.OneToOneField(User, on_delete=models.CASCADE, related_name='tenant_admin')
    can_edit_plans    = models.BooleanField(default=True)
    can_view_messages = models.BooleanField(default=True)
    can_manage_users  = models.BooleanField(default=False)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('tenant', 'user')
        verbose_name = "Tenant Admin User"

    def __str__(self):
        return f"{self.user.username} → {self.tenant.slug}"


# ─────────────────────────────────────────────────────────────
# Network & DataPlan (per-tenant catalogue)
# ─────────────────────────────────────────────────────────────

class Network(models.Model):
    tenant   = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='networks')
    name     = models.CharField(max_length=50)
    code     = models.CharField(max_length=20, help_text="VTpass service ID e.g. mtn")
    is_active = models.BooleanField(default=True)
    shortcut  = models.CharField(max_length=5,
                                 help_text="Bot menu number shown to users e.g. 1")

    class Meta:
        ordering = ['tenant', 'shortcut']
        unique_together = ('tenant', 'code')

    def __str__(self):
        return f"[{self.tenant.slug}] {self.name}"


class DataPlan(models.Model):
    tenant   = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='data_plans')
    network  = models.ForeignKey(Network, on_delete=models.CASCADE, related_name='data_plans')
    name     = models.CharField(max_length=100)
    size     = models.CharField(max_length=20)
    validity = models.CharField(max_length=50)
    price    = models.DecimalField(max_digits=10, decimal_places=2,
                                   help_text="Price charged to end user (₦)")
    cost     = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                                   help_text="Actual cost to tenant (₦) — for margin tracking")
    vtpass_code = models.CharField(max_length=60)
    is_active   = models.BooleanField(default=True)

    class Meta:
        ordering = ['tenant', 'network', 'price']

    def __str__(self):
        return f"[{self.tenant.slug}] {self.network.name} {self.name} ₦{self.price}"

    @property
    def margin(self):
        return self.price - self.cost


# ─────────────────────────────────────────────────────────────
# BotUser (WhatsApp end-users, scoped per tenant)
# ─────────────────────────────────────────────────────────────

class BotUser(models.Model):
    tenant       = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='bot_users')
    phone_number = models.CharField(max_length=20)
    name         = models.CharField(max_length=100, blank=True)
    email        = models.EmailField(blank=True)
    pin          = models.CharField(max_length=64, blank=True,
                                    help_text="SHA-256 hashed PIN")
    wallet_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    is_active    = models.BooleanField(default=True)
    is_verified  = models.BooleanField(default=False,
                                       help_text="True after registration PIN is set")
    date_joined  = models.DateTimeField(default=timezone.now)
    last_seen    = models.DateTimeField(auto_now=True)
    referral_code = models.CharField(max_length=12, blank=True, unique=True, null=True)

    class Meta:
        verbose_name = "Bot User"
        verbose_name_plural = "Bot Users"
        ordering = ['-date_joined']
        # A phone number can belong to different tenants (same person, different bots)
        unique_together = ('tenant', 'phone_number')

    def __str__(self):
        return f"[{self.tenant.slug}] {self.phone_number} ({self.name or 'Unregistered'})"


# ─────────────────────────────────────────────────────────────
# ConversationSession
# ─────────────────────────────────────────────────────────────

class ConversationSession(models.Model):
    STATE_CHOICES = [
        ('IDLE', 'Idle / Main Menu'),
        ('AWAIT_PIN', 'Awaiting PIN'),
        ('AWAIT_REGISTER_NAME', 'Registration – Name'),
        ('AWAIT_REGISTER_PIN', 'Registration – PIN'),
        ('AWAIT_REGISTER_PIN_CONFIRM', 'Registration – Confirm PIN'),
        ('BUY_AIRTIME_NETWORK', 'Airtime – Network'),
        ('BUY_AIRTIME_PHONE', 'Airtime – Phone'),
        ('BUY_AIRTIME_AMOUNT', 'Airtime – Amount'),
        ('BUY_AIRTIME_CONFIRM', 'Airtime – Confirm'),
        ('BUY_DATA_NETWORK', 'Data – Network'),
        ('BUY_DATA_PHONE', 'Data – Phone'),
        ('BUY_DATA_PLAN', 'Data – Plan'),
        ('BUY_DATA_CONFIRM', 'Data – Confirm'),
        ('FUND_WALLET_AMOUNT', 'Fund Wallet – Amount'),
    ]

    bot_user   = models.OneToOneField(BotUser, on_delete=models.CASCADE,
                                      related_name='session')
    state      = models.CharField(max_length=40, choices=STATE_CHOICES, default='IDLE')
    context    = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.bot_user} → {self.state}"


# ─────────────────────────────────────────────────────────────
# Transaction
# ─────────────────────────────────────────────────────────────

class Transaction(models.Model):
    TYPE_CHOICES = [
        ('AIRTIME',      'Airtime Purchase'),
        ('DATA',         'Data Purchase'),
        ('WALLET_FUND',  'Wallet Funding'),
        ('WALLET_DEBIT', 'Wallet Debit'),
        ('COMMISSION',   'Platform Commission'),
        ('REFUND',       'Refund'),
    ]
    STATUS_CHOICES = [
        ('PENDING',  'Pending'),
        ('SUCCESS',  'Success'),
        ('FAILED',   'Failed'),
        ('REVERSED', 'Reversed'),
    ]

    reference        = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tenant           = models.ForeignKey(Tenant, on_delete=models.SET_NULL, null=True,
                                         related_name='transactions')
    bot_user         = models.ForeignKey(BotUser, on_delete=models.SET_NULL, null=True,
                                         related_name='transactions')
    transaction_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    amount           = models.DecimalField(max_digits=12, decimal_places=2)
    commission_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0,
                                            help_text="Platform fee on this transaction")
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES,
                                        default='PENDING')
    description      = models.TextField(blank=True)
    recipient_phone  = models.CharField(max_length=20, blank=True)
    network          = models.ForeignKey(Network, on_delete=models.SET_NULL, null=True,
                                         blank=True)
    data_plan        = models.ForeignKey(DataPlan, on_delete=models.SET_NULL, null=True,
                                         blank=True)
    provider_reference = models.CharField(max_length=100, blank=True)
    wallet_balance_before = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    wallet_balance_after  = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.tenant.slug if self.tenant else '?'}] {self.transaction_type} ₦{self.amount} ({self.status})"


# ─────────────────────────────────────────────────────────────
# MessageLog
# ─────────────────────────────────────────────────────────────

class MessageLog(models.Model):
    DIRECTION_CHOICES = [('IN', 'Inbound'), ('OUT', 'Outbound')]

    tenant       = models.ForeignKey(Tenant, on_delete=models.SET_NULL, null=True,
                                     related_name='message_logs')
    bot_user     = models.ForeignKey(BotUser, on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name='messages')
    phone_number = models.CharField(max_length=20)
    direction    = models.CharField(max_length=3, choices=DIRECTION_CHOICES)
    body         = models.TextField()
    timestamp    = models.DateTimeField(default=timezone.now)
    media_url    = models.URLField(blank=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"[{self.direction}] {self.phone_number}: {self.body[:60]}"


# ─────────────────────────────────────────────────────────────
# WalletFundingRequest
# ─────────────────────────────────────────────────────────────

class WalletFundingRequest(models.Model):
    STATUS_CHOICES = [('PENDING', 'Pending'), ('PAID', 'Paid'), ('EXPIRED', 'Expired')]

    tenant   = models.ForeignKey(Tenant, on_delete=models.CASCADE,
                                  related_name='funding_requests')
    bot_user = models.ForeignKey(BotUser, on_delete=models.CASCADE,
                                  related_name='funding_requests')
    amount      = models.DecimalField(max_digits=12, decimal_places=2)
    reference   = models.CharField(max_length=100, unique=True)
    payment_url = models.URLField()
    status      = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING')
    created_at  = models.DateTimeField(auto_now_add=True)
    paid_at     = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"[{self.tenant.slug}] {self.bot_user.phone_number} ₦{self.amount} ({self.status})"


# ─────────────────────────────────────────────────────────────
# PlatformRevenue  (super-admin view of earnings)
# ─────────────────────────────────────────────────────────────

class PlatformRevenue(models.Model):
    """Aggregated daily revenue snapshot per tenant (populated by a cron/celery task)."""
    tenant       = models.ForeignKey(Tenant, on_delete=models.CASCADE,
                                      related_name='revenue_snapshots')
    date         = models.DateField()
    total_volume = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_commission = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transaction_count = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ('tenant', 'date')
        ordering = ['-date']

    def __str__(self):
        return f"{self.tenant.slug} {self.date} – ₦{self.total_commission} commission"
