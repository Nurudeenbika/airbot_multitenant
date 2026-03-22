"""
services.py — Tenant-aware business logic.
Every function that calls an external API receives the Tenant object
and uses that tenant's credentials (falling back to platform defaults).
"""
import hashlib, uuid, logging
from decimal import Decimal
import requests
from django.conf import settings
from django.utils import timezone

from .models import (
    Tenant, BotUser, ConversationSession, Network, DataPlan,
    Transaction, MessageLog, WalletFundingRequest,
)

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Utilities
# ─────────────────────────────────────────────────────────────

def hash_pin(pin: str) -> str:
    return hashlib.sha256(pin.encode()).hexdigest()

def clean_phone(phone: str) -> str:
    phone = phone.strip().replace(' ', '').replace('-', '')
    if phone.startswith('+234'):
        phone = '0' + phone[4:]
    elif phone.startswith('234'):
        phone = '0' + phone[3:]
    return phone

def format_naira(amount) -> str:
    return f"₦{Decimal(amount):,.2f}"

def log_message(tenant, phone: str, direction: str, body: str, bot_user=None):
    try:
        MessageLog.objects.create(
            tenant=tenant, bot_user=bot_user,
            phone_number=phone, direction=direction, body=body,
        )
    except Exception as e:
        logger.error(f"log_message error: {e}")

def get_or_create_session(bot_user: BotUser) -> ConversationSession:
    session, _ = ConversationSession.objects.get_or_create(bot_user=bot_user)
    return session

def get_bot_user(tenant: Tenant, phone: str):
    clean = clean_phone(phone.replace('whatsapp:', ''))
    try:
        return BotUser.objects.get(tenant=tenant, phone_number=clean)
    except BotUser.DoesNotExist:
        return None


# ─────────────────────────────────────────────────────────────
# Menu builders
# ─────────────────────────────────────────────────────────────

def main_menu(tenant: Tenant) -> str:
    return (
        f"📱 *{tenant.bot_name} Menu*\n"
        "─────────────────\n"
        "1️⃣  Buy Airtime\n"
        "2️⃣  Buy Data\n"
        "3️⃣  Fund Wallet\n"
        "4️⃣  Check Balance\n"
        "5️⃣  Transaction History\n"
        "0️⃣  Logout\n\n"
        "Reply with a number to continue."
    )

def welcome_unregistered(tenant: Tenant) -> str:
    return (
        f"👋 *{tenant.get_welcome()}*\n\n"
        "You're not registered yet.\n"
        "Reply *REGISTER* to create your account\n"
        "or *HELP* for assistance."
    )

def network_menu(tenant: Tenant) -> str:
    nets = Network.objects.filter(tenant=tenant, is_active=True).order_by('shortcut')
    if not nets:
        return "⚠️ No networks available. Please contact support."
    lines = ["📡 *Select Network:*\n"]
    for n in nets:
        lines.append(f"{n.shortcut}️⃣  {n.name}")
    lines.append("\n0️⃣  ← Back to Menu")
    return '\n'.join(lines)

def data_plan_menu(tenant: Tenant, network: Network):
    plans = list(DataPlan.objects.filter(tenant=tenant, network=network, is_active=True))
    if not plans:
        return "⚠️ No data plans available for this network.", []
    lines = [f"📦 *{network.name} Data Plans:*\n"]
    for i, p in enumerate(plans, start=1):
        lines.append(f"{i}. {p.size} – {p.validity} → {format_naira(p.price)}")
    lines.append("\n0️⃣  ← Back")
    return '\n'.join(lines), plans


# ─────────────────────────────────────────────────────────────
# Registration flow
# ─────────────────────────────────────────────────────────────

def handle_registration_flow(session: ConversationSession, message: str) -> str:
    state = session.state
    ctx   = session.context
    tenant = session.bot_user.tenant

    if state == 'AWAIT_REGISTER_NAME':
        if len(message.strip()) < 2:
            return "❌ Please enter a valid name."
        ctx['reg_name'] = message.strip()
        session.state   = 'AWAIT_REGISTER_PIN'
        session.context = ctx
        session.save()
        return f"👍 Hi *{ctx['reg_name']}*!\n\nCreate a 4-digit PIN for your account:"

    elif state == 'AWAIT_REGISTER_PIN':
        if not message.isdigit() or len(message) != 4:
            return "❌ PIN must be exactly 4 digits. Try again:"
        ctx['reg_pin'] = message
        session.state   = 'AWAIT_REGISTER_PIN_CONFIRM'
        session.context = ctx
        session.save()
        return "🔐 Confirm your PIN (enter it again):"

    elif state == 'AWAIT_REGISTER_PIN_CONFIRM':
        if message != ctx.get('reg_pin'):
            session.state = 'AWAIT_REGISTER_PIN'
            ctx.pop('reg_pin', None)
            session.context = ctx
            session.save()
            return "❌ PINs don't match. Enter your 4-digit PIN again:"

        user = session.bot_user
        user.name        = ctx['reg_name']
        user.pin         = hash_pin(ctx['reg_pin'])
        user.is_verified = True
        user.save()
        session.state   = 'IDLE'
        session.context = {}
        session.save()
        return (
            f"✅ *Registration complete!*\n\n"
            f"Welcome, *{user.name}*! 🎉\n"
            f"Wallet balance: {format_naira(user.wallet_balance)}\n\n"
            + main_menu(tenant)
        )

    return main_menu(tenant)


# ─────────────────────────────────────────────────────────────
# VTpass — tenant-scoped credentials
# ─────────────────────────────────────────────────────────────

def _vtpass_headers(tenant: Tenant) -> dict:
    return {
        'api-key':    tenant.effective_vtpass_key(),
        'secret-key': tenant.effective_vtpass_secret(),
        'Content-Type': 'application/json',
    }

def vtpass_purchase_airtime(tenant: Tenant, phone: str, network_code: str,
                             amount: Decimal, request_id: str) -> dict:
    url = f"{tenant.effective_vtpass_url()}/pay"
    payload = {
        'request_id': request_id,
        'serviceID':  network_code,
        'amount':     str(amount),
        'phone':      phone,
    }
    try:
        resp = requests.post(url, json=payload, headers=_vtpass_headers(tenant), timeout=30)
        data = resp.json()
        logger.info(f"[{tenant.slug}] VTpass airtime: {data}")
        if data.get('code') in ('000', '099'):
            return {'success': True,
                    'provider_ref': data.get('requestId', request_id)}
        return {'success': False,
                'message': data.get('response_description', 'Purchase failed')}
    except Exception as e:
        logger.error(f"[{tenant.slug}] VTpass airtime error: {e}")
        return {'success': False, 'message': 'Network error. Please try again.'}

def vtpass_purchase_data(tenant: Tenant, phone: str, variation_code: str,
                          service_id: str, amount: Decimal, request_id: str) -> dict:
    url = f"{tenant.effective_vtpass_url()}/pay"
    payload = {
        'request_id':     request_id,
        'serviceID':      service_id,
        'billersCode':    phone,
        'variation_code': variation_code,
        'amount':         str(amount),
        'phone':          phone,
    }
    try:
        resp = requests.post(url, json=payload, headers=_vtpass_headers(tenant), timeout=30)
        data = resp.json()
        if data.get('code') in ('000', '099'):
            return {'success': True,
                    'provider_ref': data.get('requestId', request_id)}
        return {'success': False,
                'message': data.get('response_description', 'Purchase failed')}
    except Exception as e:
        logger.error(f"[{tenant.slug}] VTpass data error: {e}")
        return {'success': False, 'message': 'Network error. Please try again.'}


# ─────────────────────────────────────────────────────────────
# Paystack — tenant-scoped credentials
# ─────────────────────────────────────────────────────────────

def create_paystack_payment_link(tenant: Tenant, bot_user: BotUser,
                                  amount: Decimal) -> dict:
    reference = f"AIRBOT-{tenant.slug.upper()}-{uuid.uuid4().hex[:10].upper()}"
    url = "https://api.paystack.co/transaction/initialize"
    headers = {'Authorization': f"Bearer {tenant.effective_paystack_secret()}"}
    payload = {
        'email':     bot_user.email or
                     f"{bot_user.phone_number.replace('+', '')}@{tenant.slug}.airbot.ng",
        'amount':    int(amount * 100),
        'reference': reference,
        'metadata':  {
            'tenant_slug':  tenant.slug,
            'bot_user_id':  bot_user.id,
            'phone_number': bot_user.phone_number,
        },
        'callback_url': f'https://yourapp.com/webhook/{tenant.slug}/paystack/callback/',
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        data = resp.json()
        if data.get('status'):
            link = data['data']['authorization_url']
            WalletFundingRequest.objects.create(
                tenant=tenant, bot_user=bot_user,
                amount=amount, reference=reference, payment_url=link,
            )
            return {'success': True, 'url': link, 'reference': reference}
        return {'success': False,
                'message': data.get('message', 'Failed to create payment link')}
    except Exception as e:
        logger.error(f"[{tenant.slug}] Paystack error: {e}")
        return {'success': False, 'message': 'Could not generate payment link.'}

def confirm_paystack_payment(reference: str) -> dict:
    """Verify payment and credit wallet. Reference encodes the tenant slug."""
    # Determine tenant from the WalletFundingRequest
    try:
        funding_req = WalletFundingRequest.objects.select_related(
            'tenant', 'bot_user'
        ).get(reference=reference)
    except WalletFundingRequest.DoesNotExist:
        return {'success': False, 'message': 'Unknown reference'}

    tenant   = funding_req.tenant
    bot_user = funding_req.bot_user
    headers  = {'Authorization': f"Bearer {tenant.effective_paystack_secret()}"}

    try:
        resp = requests.get(
            f"https://api.paystack.co/transaction/verify/{reference}",
            headers=headers, timeout=15,
        )
        data = resp.json()
        if data.get('status') and data['data']['status'] == 'success':
            amount = Decimal(data['data']['amount']) / 100
            if not Transaction.objects.filter(provider_reference=reference,
                                               status='SUCCESS').exists():
                commission = amount * (tenant.commission_pct / 100)
                balance_before        = bot_user.wallet_balance
                bot_user.wallet_balance += amount
                bot_user.save()

                Transaction.objects.create(
                    tenant=tenant, bot_user=bot_user,
                    transaction_type='WALLET_FUND',
                    amount=amount,
                    commission_amount=commission,
                    status='SUCCESS',
                    provider_reference=reference,
                    description='Wallet funded via Paystack',
                    wallet_balance_before=balance_before,
                    wallet_balance_after=bot_user.wallet_balance,
                )
                WalletFundingRequest.objects.filter(reference=reference).update(
                    status='PAID', paid_at=timezone.now()
                )
            return {'success': True, 'amount': amount,
                    'tenant': tenant, 'bot_user': bot_user}
        return {'success': False, 'message': 'Payment not successful'}
    except Exception as e:
        logger.error(f"[{tenant.slug}] Paystack verify error: {e}")
        return {'success': False, 'message': 'Verification failed'}


# ─────────────────────────────────────────────────────────────
# Wallet helpers
# ─────────────────────────────────────────────────────────────

def debit_wallet(tenant, bot_user, amount, description, tx_type,
                  recipient_phone='', network=None, data_plan=None):
    commission = amount * (tenant.commission_pct / 100)
    balance_before        = bot_user.wallet_balance
    bot_user.wallet_balance -= amount
    bot_user.save()
    return Transaction.objects.create(
        tenant=tenant, bot_user=bot_user,
        transaction_type=tx_type,
        amount=amount,
        commission_amount=commission,
        status='PENDING',
        description=description,
        recipient_phone=recipient_phone,
        network=network, data_plan=data_plan,
        wallet_balance_before=balance_before,
        wallet_balance_after=bot_user.wallet_balance,
    )

def recent_transactions(bot_user: BotUser, limit=5) -> str:
    txs = bot_user.transactions.order_by('-created_at')[:limit]
    if not txs:
        return "📭 No transactions yet."
    lines = ["📜 *Recent Transactions:*\n"]
    for tx in txs:
        icon = '✅' if tx.status == 'SUCCESS' else '❌' if tx.status == 'FAILED' else '⏳'
        lines.append(
            f"{icon} {tx.transaction_type} – {format_naira(tx.amount)}\n"
            f"   {tx.created_at.strftime('%d %b %Y %H:%M')}\n"
            f"   {tx.description[:50]}"
        )
    return '\n\n'.join(lines)


# ─────────────────────────────────────────────────────────────
# Twilio outbound notification
# ─────────────────────────────────────────────────────────────

def notify_user(tenant: Tenant, phone: str, message: str):
    """Send a proactive WhatsApp message on behalf of a tenant."""
    try:
        from twilio.rest import Client
        client = Client(tenant.effective_twilio_sid(), tenant.effective_twilio_token())
        wa_to = f"whatsapp:+234{phone[1:]}" if phone.startswith('0') else f"whatsapp:{phone}"
        client.messages.create(
            from_=tenant.effective_whatsapp_number(),
            to=wa_to,
            body=message,
        )
        log_message(tenant, phone, 'OUT', message)
    except Exception as e:
        logger.error(f"[{tenant.slug}] notify_user error: {e}")
