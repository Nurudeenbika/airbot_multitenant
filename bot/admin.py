"""
admin.py — Multi-tenant AirBot
- Superusers see everything across all tenants.
- TenantAdminUsers see only their tenant's data.
- All changeviews are scoped via get_queryset() overrides.
"""
from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Sum, Count, Q
from django.utils import timezone
from django.contrib.auth.models import User

from .models import (
    Tenant, TenantAdminUser, Network, DataPlan,
    BotUser, ConversationSession, Transaction,
    MessageLog, WalletFundingRequest, PlatformRevenue,
)


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def get_tenant_for_user(user):
    """Return the Tenant for a non-superuser admin, or None for superusers."""
    if user.is_superuser:
        return None
    try:
        return user.tenant_admin.tenant
    except TenantAdminUser.DoesNotExist:
        return None


class TenantScopedAdmin(admin.ModelAdmin):
    """
    Base class for all tenant-scoped admin views.
    Superusers see all rows; tenant admins see only their tenant's rows.
    """

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        tenant = get_tenant_for_user(request.user)
        if tenant:
            return qs.filter(tenant=tenant)
        return qs

    def save_model(self, request, obj, form, change):
        tenant = get_tenant_for_user(request.user)
        if tenant and not change:
            obj.tenant = tenant
        super().save_model(request, obj, form, change)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        tenant = get_tenant_for_user(request.user)
        if tenant and 'tenant' in form.base_fields:
            form.base_fields['tenant'].initial = tenant
            form.base_fields['tenant'].disabled = True
        return form


# ─────────────────────────────────────────────────────────────
# Tenant (superadmin only)
# ─────────────────────────────────────────────────────────────

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = [
        'name', 'slug', 'plan_badge', 'is_active',
        'user_count', 'transaction_volume_30d', 'commission_pct',
        'created_at',
    ]
    list_filter  = ['plan', 'is_active', 'created_at']
    search_fields = ['name', 'slug', 'owner__username']
    readonly_fields = ['created_at', 'updated_at', 'slug']
    prepopulated_fields = {'slug': ('name',)}

    fieldsets = (
        ('Identity', {
            'fields': ('name', 'slug', 'logo_url', 'owner', 'plan', 'is_active')
        }),
        ('Bot Branding', {
            'fields': ('bot_name', 'welcome_message', 'support_phone', 'whatsapp_number'),
        }),
        ('Twilio (WhatsApp)', {
            'classes': ('collapse',),
            'fields': ('twilio_account_sid', 'twilio_auth_token'),
        }),
        ('VTpass (Airtime/Data)', {
            'classes': ('collapse',),
            'fields': ('vtpass_api_key', 'vtpass_secret_key', 'vtpass_base_url'),
        }),
        ('Paystack (Wallet)', {
            'classes': ('collapse',),
            'fields': ('paystack_secret_key', 'paystack_public_key'),
        }),
        ('Revenue', {
            'fields': ('commission_pct', 'reseller_markup_pct'),
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
        }),
    )

    def plan_badge(self, obj):
        colors = {
            'free':       '#6b7280',
            'starter':    '#3b82f6',
            'business':   '#8b5cf6',
            'enterprise': '#f59e0b',
        }
        color = colors.get(obj.plan, '#6b7280')
        display_name = str(obj.get_plan_display() or "")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 10px;'
            'border-radius:12px;font-size:11px;font-weight:500;">{}</span>',
            color, display_name
        )
    plan_badge.short_description = 'Plan'

    def user_count(self, obj):
        return obj.bot_users.filter(is_verified=True).count()
    user_count.short_description = 'Users'

    @admin.display(description='30-day Volume')
    def transaction_volume_30d(self, obj):
        cutoff = timezone.now() - timezone.timedelta(days=30)
        total = obj.transactions.filter(
            status='SUCCESS', created_at__gte=cutoff
        ).aggregate(t=Sum('amount'))['t'] or 0

        # Make sure total is a float
        try:
            total = float(total)
        except (TypeError, ValueError):
            total = 0.0
        formatted_total = f"{total:,.2f}"
        return format_html('<strong>₦{}</strong>', formatted_total)
    transaction_volume_30d.short_description = '30-day Volume'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            return qs.filter(owner=request.user)
        return qs


@admin.register(TenantAdminUser)
class TenantAdminUserAdmin(admin.ModelAdmin):
    list_display  = ['user', 'tenant', 'can_edit_plans', 'can_manage_users', 'added_at']
    list_filter   = ['tenant', 'can_manage_users']
    search_fields = ['user__username', 'tenant__name']

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if not request.user.is_superuser:
            return qs.filter(tenant__owner=request.user)
        return qs


# ─────────────────────────────────────────────────────────────
# Network & DataPlan
# ─────────────────────────────────────────────────────────────

@admin.register(Network)
class NetworkAdmin(TenantScopedAdmin):
    list_display  = ['tenant', 'shortcut', 'name', 'code', 'plan_count', 'is_active']
    list_filter   = ['tenant', 'is_active']
    list_editable = ['is_active']
    search_fields = ['name', 'code']

    def plan_count(self, obj):
        return obj.data_plans.filter(is_active=True).count()
    plan_count.short_description = 'Active Plans'

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
        return cols


@admin.register(DataPlan)
class DataPlanAdmin(TenantScopedAdmin):
    list_display  = ['tenant', 'network', 'name', 'size', 'validity',
                     'price', 'cost', 'margin_display', 'is_active']
    list_filter   = ['tenant', 'network', 'is_active']
    list_editable = ['price', 'is_active']
    search_fields = ['name', 'vtpass_code']
    ordering      = ['tenant', 'network', 'price']

    def margin_display(self, obj):
        try:
            m = float(obj.margin or 0)
        except (TypeError, ValueError):
            m = 0
        color = '#10b981' if m > 0 else '#ef4444'
        formatted_margin = f"{m:,.2f}"
        return format_html('<span style="color:{};">₦{}</span>', color, formatted_margin)
    margin_display.short_description = 'Margin'

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'network':
            tenant = get_tenant_for_user(request.user)
            if tenant:
                kwargs['queryset'] = Network.objects.filter(tenant=tenant)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
        return cols


# ─────────────────────────────────────────────────────────────
# BotUser
# ─────────────────────────────────────────────────────────────

@admin.register(BotUser)
class BotUserAdmin(TenantScopedAdmin):
    list_display  = ['phone_number', 'name', 'tenant', 'wallet_display',
                     'is_verified', 'is_active', 'tx_count', 'date_joined']
    list_filter   = ['tenant', 'is_active', 'is_verified', 'date_joined']
    search_fields = ['phone_number', 'name', 'email']
    readonly_fields = ['date_joined', 'last_seen', 'wallet_balance']
    ordering      = ['-date_joined']

    fieldsets = (
        ('Identity',   {'fields': ('tenant', 'phone_number', 'name', 'email')}),
        ('Security',   {'fields': ('pin', 'is_verified', 'is_active')}),
        ('Wallet',     {'fields': ('wallet_balance',)}),
        ('Timestamps', {'fields': ('date_joined', 'last_seen')}),
    )

    def wallet_display(self, obj):
        try:
            balance = float(obj.wallet_balance or 0)
        except (TypeError, ValueError):
            balance = 0

        color = (
            '#10b981' if balance >= 500 else
            '#f59e0b' if balance > 0 else
            '#ef4444'
        )
        formatted_balance = f"{balance:,.2f}"
        return format_html(
            '<span style="color:{};font-weight:500;">₦{}</span>',
            color, formatted_balance
        )
    wallet_display.short_description = 'Wallet'

    def tx_count(self, obj):
        return obj.transactions.count()
    tx_count.short_description = 'Txns'

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
        return cols


# ─────────────────────────────────────────────────────────────
# Transaction
# ─────────────────────────────────────────────────────────────

@admin.register(Transaction)
class TransactionAdmin(TenantScopedAdmin):
    list_display  = ['short_ref', 'tenant', 'bot_user', 'transaction_type',
                     'amount_display', 'commission_display', 'status_badge',
                     'recipient_phone', 'created_at']
    list_filter   = ['tenant', 'transaction_type', 'status', 'network', 'created_at']
    search_fields = ['bot_user__phone_number', 'reference', 'provider_reference',
                     'recipient_phone']
    readonly_fields = ['reference', 'created_at', 'updated_at',
                       'wallet_balance_before', 'wallet_balance_after']
    date_hierarchy = 'created_at'
    ordering       = ['-created_at']

    fieldsets = (
        ('Transaction', {
            'fields': ('reference', 'tenant', 'bot_user', 'transaction_type',
                       'amount', 'commission_amount', 'status', 'description')
        }),
        ('Recipient', {'fields': ('recipient_phone', 'network', 'data_plan')}),
        ('Wallet Snapshot', {
            'fields': ('wallet_balance_before', 'wallet_balance_after')
        }),
        ('Provider', {'fields': ('provider_reference',)}),
        ('Timestamps', {'fields': ('created_at', 'updated_at')}),
    )

    def short_ref(self, obj):
        return str(obj.reference)[:8] + '…'
    short_ref.short_description = 'Ref'

    def amount_display(self, obj):
        try:
            amt = float(obj.amount or 0)
        except (TypeError, ValueError):
            amt = 0
        formatted_amt = f"{amt:,.2f}"    
        return format_html('<strong>₦{}</strong>', formatted_amt)
    amount_display.short_description = 'Amount'

    def commission_display(self, obj):
        try:
            comm = float(obj.commission_amount or 0)
        except (TypeError, ValueError):
            comm = 0

        if comm > 0:
            formatted_comm = f"{comm:,.2f}"
            return format_html('<span style="color:#8b5cf6;">₦{}</span>', formatted_comm)
        return '—'
    commission_display.short_description = 'Commission'

    def status_badge(self, obj):
        colors = {
            'PENDING':  '#f59e0b',
            'SUCCESS':  '#10b981',
            'FAILED':   '#ef4444',
            'REVERSED': '#6366f1',
        }
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:12px;font-size:11px;">{}</span>',
            colors.get(obj.status, '#6b7280'), obj.status
        )
    status_badge.short_description = 'Status'

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        tenant = get_tenant_for_user(request.user)
        qs = Transaction.objects.filter(status='SUCCESS')
        if tenant:
            qs = qs.filter(tenant=tenant)
        today = timezone.now().date()
        extra_context['today_volume'] = qs.filter(
            created_at__date=today
        ).aggregate(t=Sum('amount'))['t'] or 0
        extra_context['today_count']  = qs.filter(created_at__date=today).count()
        extra_context['total_volume'] = qs.aggregate(t=Sum('amount'))['t'] or 0
        return super().changelist_view(request, extra_context=extra_context)

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
            cols.remove('commission_display')
        return cols


# ─────────────────────────────────────────────────────────────
# MessageLog
# ─────────────────────────────────────────────────────────────

@admin.register(MessageLog)
class MessageLogAdmin(TenantScopedAdmin):
    list_display  = ['timestamp', 'direction_badge', 'tenant', 'phone_number', 'body_preview']
    list_filter   = ['tenant', 'direction', 'timestamp']
    search_fields = ['phone_number', 'body']
    readonly_fields = ['timestamp', 'direction', 'phone_number', 'body',
                       'bot_user', 'media_url', 'tenant']
    date_hierarchy = 'timestamp'

    def direction_badge(self, obj):
        color = '#3b82f6' if obj.direction == 'IN' else '#10b981'
        label = '← IN' if obj.direction == 'IN' else 'OUT →'
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:12px;font-size:11px;">{}</span>',
            color, label
        )
    direction_badge.short_description = 'Dir'

    def body_preview(self, obj):
        return obj.body[:100] + '…' if len(obj.body) > 100 else obj.body
    body_preview.short_description = 'Message'

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
        return cols


# ─────────────────────────────────────────────────────────────
# WalletFundingRequest
# ─────────────────────────────────────────────────────────────

@admin.register(WalletFundingRequest)
class WalletFundingRequestAdmin(TenantScopedAdmin):
    list_display  = ['tenant', 'bot_user', 'amount', 'status', 'created_at', 'paid_at']
    list_filter   = ['tenant', 'status', 'created_at']
    search_fields = ['bot_user__phone_number', 'reference']
    readonly_fields = ['created_at', 'paid_at', 'reference', 'payment_url']

    def get_list_display(self, request):
        cols = list(super().get_list_display(request))
        if not request.user.is_superuser:
            cols.remove('tenant')
        return cols


# ─────────────────────────────────────────────────────────────
# ConversationSession
# ─────────────────────────────────────────────────────────────

@admin.register(ConversationSession)
class ConversationSessionAdmin(TenantScopedAdmin):
    list_display  = ['bot_user_display', 'state', 'context_preview', 'updated_at']
    list_filter   = ['state', 'bot_user__tenant']
    search_fields = ['bot_user__phone_number']
    readonly_fields = ['updated_at']

    def get_queryset(self, request):
        qs = super(admin.ModelAdmin, self).get_queryset(request)
        tenant = get_tenant_for_user(request.user)
        if tenant:
            return qs.filter(bot_user__tenant=tenant)
        return qs

    def bot_user_display(self, obj):
        return str(obj.bot_user)
    bot_user_display.short_description = 'Bot User'

    def context_preview(self, obj):
        s = str(obj.context)
        return s[:80] + '…' if len(s) > 80 else s
    context_preview.short_description = 'Context'


# ─────────────────────────────────────────────────────────────
# PlatformRevenue (superadmin only)
# ─────────────────────────────────────────────────────────────

@admin.register(PlatformRevenue)
class PlatformRevenueAdmin(admin.ModelAdmin):
    list_display  = ['date', 'tenant', 'transaction_count',
                     'total_volume_display', 'total_commission_display']
    list_filter   = ['tenant', 'date']
    date_hierarchy = 'date'
    readonly_fields = ['date', 'tenant', 'total_volume', 'total_commission',
                       'transaction_count']

    def total_volume_display(self, obj):
        try:
            vol = float(obj.total_volume or 0)
        except (TypeError, ValueError):
            vol = 0
        formatted_vol = f"{vol:,.2f}"    
        return format_html('<strong>₦{:,.2f}</strong>', formatted_vol)
    total_volume_display.short_description = 'Volume'

    def total_commission_display(self, obj):
        try:
            comm = float(obj.total_commission or 0)
        except (TypeError, ValueError):
            comm = 0
        formatted_comm = f"{comm:,.2f}"    
        return format_html('<span style="color:#8b5cf6;font-weight:500;">₦{}</span>', formatted_comm)
    total_commission_display.short_description = 'Commission'

    def has_add_permission(self, request):
        return False  # populated by management command only
