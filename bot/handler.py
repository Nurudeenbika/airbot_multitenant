"""
handler.py — Tenant-aware conversation state machine.
Every call receives the resolved Tenant so all menus, messages,
and API calls are scoped to that company.
"""
from decimal import Decimal, InvalidOperation
from .models import Tenant, BotUser, Network, DataPlan
from .services import (
    hash_pin, clean_phone, format_naira, log_message,
    get_or_create_session, network_menu, data_plan_menu,
    handle_registration_flow, vtpass_purchase_airtime,
    vtpass_purchase_data, create_paystack_payment_link,
    debit_wallet, recent_transactions, welcome_unregistered,
    main_menu,
)


# ─────────────────────────────────────────────────────────────
# Entry point (called by views.py after tenant is resolved)
# ─────────────────────────────────────────────────────────────

def process_message(tenant: Tenant, from_phone: str, body: str) -> str:
    phone   = clean_phone(from_phone.replace('whatsapp:', '').strip())
    message = body.strip()

    log_message(tenant, phone, 'IN', message)

    upper = message.upper()

    # Global shortcuts
    if upper in ('MENU', 'START', 'HI', 'HELLO', 'HEY'):
        return _handle_menu_or_login(tenant, phone)
    if upper == 'HELP':
        reply = (
            f"ℹ️ *{tenant.bot_name} Help*\n\n"
            "Send any of these anytime:\n"
            "• *MENU* – Main menu\n"
            "• *BALANCE* – Wallet balance\n"
            "• *HISTORY* – Last 5 transactions\n"
            "• *CANCEL* – Cancel current action\n"
            "• *LOGOUT* – Log out\n"
        )
        if tenant.support_phone:
            reply += f"• *SUPPORT* – Talk to an agent ({tenant.support_phone})\n"
        log_message(tenant, phone, 'OUT', reply)
        return reply

    if upper == 'CANCEL':
        return _cancel(tenant, phone)
    if upper == 'LOGOUT':
        return _logout(tenant, phone)
    if upper in ('BALANCE', 'BAL'):
        return _check_balance(tenant, phone)
    if upper in ('HISTORY', 'HIST'):
        return _get_history(tenant, phone)

    # Get or create user
    user, created = BotUser.objects.get_or_create(
        tenant=tenant, phone_number=phone
    )
    if created:
        session = get_or_create_session(user)
        session.state = 'IDLE'
        session.save()

    session = get_or_create_session(user)

    # Not registered
    if not user.is_verified:
        if upper == 'REGISTER' and session.state == 'IDLE':
            session.state = 'AWAIT_REGISTER_NAME'
            session.save()
            reply = "👤 Let's set up your account!\n\nWhat's your full name?"
            log_message(tenant, phone, 'OUT', reply, user)
            return reply

        if session.state in ('AWAIT_REGISTER_NAME', 'AWAIT_REGISTER_PIN',
                              'AWAIT_REGISTER_PIN_CONFIRM'):
            reply = handle_registration_flow(session, message)
            log_message(tenant, phone, 'OUT', reply, user)
            return reply

        reply = welcome_unregistered(tenant)
        log_message(tenant, phone, 'OUT', reply, user)
        return reply

    # Registered — route by state
    reply = _route_state(tenant, user, session, message)
    log_message(tenant, phone, 'OUT', reply, user)
    return reply


# ─────────────────────────────────────────────────────────────
# Global actions
# ─────────────────────────────────────────────────────────────

def _handle_menu_or_login(tenant, phone):
    user, created = BotUser.objects.get_or_create(tenant=tenant, phone_number=phone)
    if created or not user.is_verified:
        reply = welcome_unregistered(tenant)
        log_message(tenant, phone, 'OUT', reply)
        return reply
    session = get_or_create_session(user)
    session.state   = 'IDLE'
    session.context = {}
    session.save()
    reply = f"👋 Welcome back, *{user.name}*!\n\n" + main_menu(tenant)
    log_message(tenant, phone, 'OUT', reply, user)
    return reply

def _cancel(tenant, phone):
    try:
        user = BotUser.objects.get(tenant=tenant, phone_number=phone)
        session = get_or_create_session(user)
        session.state = 'IDLE'; session.context = {}; session.save()
        reply = "❌ Action cancelled.\n\n" + main_menu(tenant)
    except BotUser.DoesNotExist:
        reply = welcome_unregistered(tenant)
    log_message(tenant, phone, 'OUT', reply)
    return reply

def _logout(tenant, phone):
    try:
        user = BotUser.objects.get(tenant=tenant, phone_number=phone)
        session = get_or_create_session(user)
        session.state = 'IDLE'; session.context = {}; session.save()
        reply = f"👋 Logged out. Goodbye, *{user.name}*!\nSend *HI* to log back in."
    except BotUser.DoesNotExist:
        reply = welcome_unregistered(tenant)
    log_message(tenant, phone, 'OUT', reply)
    return reply

def _check_balance(tenant, phone):
    try:
        user = BotUser.objects.get(tenant=tenant, phone_number=phone, is_verified=True)
        reply = (
            f"💰 *Wallet Balance*\n\n"
            f"👤 {user.name}\n"
            f"📞 {user.phone_number}\n"
            f"💵 *{format_naira(user.wallet_balance)}*\n\n"
            "Reply *MENU* for main menu."
        )
    except BotUser.DoesNotExist:
        reply = welcome_unregistered(tenant)
    log_message(tenant, phone, 'OUT', reply)
    return reply

def _get_history(tenant, phone):
    try:
        user  = BotUser.objects.get(tenant=tenant, phone_number=phone, is_verified=True)
        reply = recent_transactions(user) + "\n\nReply *MENU* for main menu."
    except BotUser.DoesNotExist:
        reply = welcome_unregistered(tenant)
    log_message(tenant, phone, 'OUT', reply)
    return reply


# ─────────────────────────────────────────────────────────────
# State router
# ─────────────────────────────────────────────────────────────

def _route_state(tenant, user, session, message):
    state = session.state
    msg   = message.strip()

    if state == 'IDLE':
        return _idle(tenant, user, session, msg)
    elif state == 'BUY_AIRTIME_NETWORK':
        return _airtime_network(tenant, user, session, msg)
    elif state == 'BUY_AIRTIME_PHONE':
        return _airtime_phone(tenant, user, session, msg)
    elif state == 'BUY_AIRTIME_AMOUNT':
        return _airtime_amount(tenant, user, session, msg)
    elif state == 'BUY_AIRTIME_CONFIRM':
        return _airtime_confirm(tenant, user, session, msg)
    elif state == 'BUY_DATA_NETWORK':
        return _data_network(tenant, user, session, msg)
    elif state == 'BUY_DATA_PHONE':
        return _data_phone(tenant, user, session, msg)
    elif state == 'BUY_DATA_PLAN':
        return _data_plan(tenant, user, session, msg)
    elif state == 'BUY_DATA_CONFIRM':
        return _data_confirm(tenant, user, session, msg)
    elif state == 'FUND_WALLET_AMOUNT':
        return _fund_wallet(tenant, user, session, msg)

    return "⚠️ Something went wrong. Send *MENU* to restart."


# ─────────────────────────────────────────────────────────────
# IDLE
# ─────────────────────────────────────────────────────────────

def _idle(tenant, user, session, msg):
    if msg == '1':
        session.state = 'BUY_AIRTIME_NETWORK'; session.save()
        return network_menu(tenant)
    elif msg == '2':
        session.state = 'BUY_DATA_NETWORK'; session.save()
        return network_menu(tenant)
    elif msg == '3':
        session.state = 'FUND_WALLET_AMOUNT'; session.save()
        return ("💳 *Fund Your Wallet*\n\n"
                "Enter the amount you want to add (₦):\n_(Minimum ₦100)_")
    elif msg == '4':
        return (f"💰 *Balance:* *{format_naira(user.wallet_balance)}*\n\n"
                + main_menu(tenant))
    elif msg == '5':
        return recent_transactions(user) + "\n\n" + main_menu(tenant)
    elif msg == '0':
        return _logout(tenant, user.phone_number)
    return "❓ Invalid option.\n\n" + main_menu(tenant)


# ─────────────────────────────────────────────────────────────
# Airtime flow
# ─────────────────────────────────────────────────────────────

def _airtime_network(tenant, user, session, msg):
    if msg == '0':
        session.state = 'IDLE'; session.save(); return main_menu(tenant)
    try:
        net = Network.objects.get(tenant=tenant, shortcut=msg, is_active=True)
    except Network.DoesNotExist:
        return "❌ Invalid selection.\n\n" + network_menu(tenant)
    session.state   = 'BUY_AIRTIME_PHONE'
    session.context = {'network_id': net.id, 'network_name': net.name,
                       'network_code': net.code}
    session.save()
    return (f"📡 *{net.name} Airtime*\n\n"
            "Enter the phone number to top up:\n_(e.g. 08012345678)_\n\n0️⃣  ← Back")

def _airtime_phone(tenant, user, session, msg):
    if msg == '0':
        session.state = 'BUY_AIRTIME_NETWORK'; session.save()
        return network_menu(tenant)
    phone = clean_phone(msg)
    if len(phone) != 11 or not phone.isdigit():
        return "❌ Invalid phone number. Enter an 11-digit number:"
    session.context['recipient'] = phone
    session.state = 'BUY_AIRTIME_AMOUNT'; session.save()
    return (f"💰 Enter airtime amount (₦):\n_(Min ₦50, Max ₦50,000)_\n\n"
            f"Your wallet: *{format_naira(user.wallet_balance)}*\n\n0️⃣  ← Back")

def _airtime_amount(tenant, user, session, msg):
    if msg == '0':
        session.state = 'BUY_AIRTIME_PHONE'; session.save()
        return "📞 Enter the recipient phone number:"
    try:
        amount = Decimal(msg)
        if amount < 50:    return "❌ Minimum is ₦50. Enter amount:"
        if amount > 50000: return "❌ Maximum is ₦50,000. Enter amount:"
    except InvalidOperation:
        return "❌ Invalid amount. Enter a number (e.g. 200):"

    if user.wallet_balance < amount:
        return (f"❌ *Insufficient balance!*\n\n"
                f"Wallet: {format_naira(user.wallet_balance)}\n"
                f"Required: {format_naira(amount)}\n\n"
                "Reply *3* to fund wallet or *0* to go back.")

    ctx = session.context
    ctx['amount']   = str(amount)
    session.state   = 'BUY_AIRTIME_CONFIRM'
    session.context = ctx; session.save()
    return (f"📋 *Confirm Airtime Purchase*\n"
            f"─────────────────────\n"
            f"📡 Network:   {ctx['network_name']}\n"
            f"📞 Phone:     {ctx['recipient']}\n"
            f"💵 Amount:    {format_naira(amount)}\n"
            f"💰 After:     {format_naira(user.wallet_balance - amount)}\n"
            f"─────────────────────\n\n"
            "Reply *YES* to confirm or *NO* to cancel.")

def _airtime_confirm(tenant, user, session, msg):
    if msg.upper() != 'YES':
        session.state = 'IDLE'; session.context = {}; session.save()
        return "❌ Cancelled.\n\n" + main_menu(tenant)

    ctx    = session.context
    amount = Decimal(ctx['amount'])
    if user.wallet_balance < amount:
        session.state = 'IDLE'; session.context = {}; session.save()
        return "❌ Insufficient balance.\n\n" + main_menu(tenant)

    net = Network.objects.get(tenant=tenant, id=ctx['network_id'])
    tx  = debit_wallet(tenant, user, amount,
                        f"Airtime for {ctx['recipient']} ({ctx['network_name']})",
                        'AIRTIME', ctx['recipient'], network=net)

    import uuid as _uuid
    result = vtpass_purchase_airtime(
        tenant, ctx['recipient'], ctx['network_code'],
        amount, f"AIRBOT-{_uuid.uuid4().hex[:12]}"
    )

    session.state = 'IDLE'; session.context = {}; session.save()

    if result['success']:
        tx.status = 'SUCCESS'; tx.provider_reference = result.get('provider_ref', '')
        tx.save()
        return (f"✅ *Airtime Sent!*\n\n"
                f"📞 {ctx['recipient']} received {format_naira(amount)}\n"
                f"📡 {ctx['network_name']}\n"
                f"💰 New balance: {format_naira(user.wallet_balance)}\n\n"
                + main_menu(tenant))
    else:
        user.wallet_balance += amount; user.save()
        tx.status = 'FAILED'; tx.save()
        return (f"❌ *Purchase Failed*\n\n{result.get('message', 'Unknown error')}\n"
                f"Refunded: {format_naira(amount)}\n\n" + main_menu(tenant))


# ─────────────────────────────────────────────────────────────
# Data flow
# ─────────────────────────────────────────────────────────────

def _data_network(tenant, user, session, msg):
    if msg == '0':
        session.state = 'IDLE'; session.save(); return main_menu(tenant)
    try:
        net = Network.objects.get(tenant=tenant, shortcut=msg, is_active=True)
    except Network.DoesNotExist:
        return "❌ Invalid selection.\n\n" + network_menu(tenant)
    session.context = {'network_id': net.id, 'network_name': net.name,
                       'network_code': net.code}
    session.state   = 'BUY_DATA_PHONE'; session.save()
    return (f"📡 *{net.name} Data*\n\n"
            "Enter the phone number to top up:\n_(e.g. 08012345678)_\n\n0️⃣  ← Back")

def _data_phone(tenant, user, session, msg):
    if msg == '0':
        session.state = 'BUY_DATA_NETWORK'; session.save()
        return network_menu(tenant)
    phone = clean_phone(msg)
    if len(phone) != 11 or not phone.isdigit():
        return "❌ Invalid phone number:"
    session.context['recipient'] = phone
    session.state   = 'BUY_DATA_PLAN'
    net  = Network.objects.get(tenant=tenant, id=session.context['network_id'])
    menu_text, plans = data_plan_menu(tenant, net)
    session.context['plan_ids'] = [p.id for p in plans]
    session.save()
    return menu_text

def _data_plan(tenant, user, session, msg):
    if msg == '0':
        session.state = 'BUY_DATA_NETWORK'; session.save()
        return network_menu(tenant)
    try:
        idx      = int(msg) - 1
        plan_ids = session.context.get('plan_ids', [])
        if idx < 0 or idx >= len(plan_ids): raise ValueError
        plan = DataPlan.objects.get(tenant=tenant, id=plan_ids[idx])
    except (ValueError, DataPlan.DoesNotExist):
        return "❌ Invalid selection. Enter a plan number:"

    ctx = session.context
    ctx.update({'plan_id': plan.id, 'plan_name': f"{plan.size} – {plan.validity}",
                'plan_price': str(plan.price), 'vtpass_code': plan.vtpass_code})
    session.state   = 'BUY_DATA_CONFIRM'
    session.context = ctx; session.save()
    return (f"📋 *Confirm Data Purchase*\n"
            f"─────────────────────\n"
            f"📡 Network:  {ctx['network_name']}\n"
            f"📞 Phone:    {ctx['recipient']}\n"
            f"📦 Plan:     {ctx['plan_name']}\n"
            f"💵 Amount:   {format_naira(plan.price)}\n"
            f"💰 After:    {format_naira(user.wallet_balance - plan.price)}\n"
            f"─────────────────────\n\n"
            "Reply *YES* to confirm or *NO* to cancel.")

def _data_confirm(tenant, user, session, msg):
    if msg.upper() != 'YES':
        session.state = 'IDLE'; session.context = {}; session.save()
        return "❌ Cancelled.\n\n" + main_menu(tenant)

    ctx    = session.context
    amount = Decimal(ctx['plan_price'])
    if user.wallet_balance < amount:
        session.state = 'IDLE'; session.context = {}; session.save()
        return (f"❌ Insufficient balance!\n"
                f"Required: {format_naira(amount)} | "
                f"Wallet: {format_naira(user.wallet_balance)}\n\n" + main_menu(tenant))

    net  = Network.objects.get(tenant=tenant, id=ctx['network_id'])
    plan = DataPlan.objects.get(tenant=tenant, id=ctx['plan_id'])
    tx   = debit_wallet(tenant, user, amount,
                         f"Data {ctx['plan_name']} for {ctx['recipient']}",
                         'DATA', ctx['recipient'], network=net, data_plan=plan)

    import uuid as _uuid
    result = vtpass_purchase_data(
        tenant, ctx['recipient'], ctx['vtpass_code'],
        ctx['network_code'], amount, f"AIRBOT-{_uuid.uuid4().hex[:12]}"
    )
    session.state = 'IDLE'; session.context = {}; session.save()

    if result['success']:
        tx.status = 'SUCCESS'; tx.provider_reference = result.get('provider_ref', '')
        tx.save()
        return (f"✅ *Data Activated!*\n\n"
                f"📞 {ctx['recipient']}\n"
                f"📦 {ctx['plan_name']} – {ctx['network_name']}\n"
                f"💰 New balance: {format_naira(user.wallet_balance)}\n\n"
                + main_menu(tenant))
    else:
        user.wallet_balance += amount; user.save()
        tx.status = 'FAILED'; tx.save()
        return (f"❌ Failed: {result.get('message', 'Unknown error')}\n"
                f"Refunded: {format_naira(amount)}\n\n" + main_menu(tenant))


# ─────────────────────────────────────────────────────────────
# Wallet funding
# ─────────────────────────────────────────────────────────────

def _fund_wallet(tenant, user, session, msg):
    if msg == '0':
        session.state = 'IDLE'; session.context = {}; session.save()
        return main_menu(tenant)
    try:
        amount = Decimal(msg)
        if amount < 100:      return "❌ Minimum is ₦100:"
        if amount > 1000000:  return "❌ Maximum is ₦1,000,000:"
    except InvalidOperation:
        return "❌ Invalid amount. Enter a number:"

    result = create_paystack_payment_link(tenant, user, amount)
    session.state = 'IDLE'; session.context = {}; session.save()

    if result['success']:
        return (f"💳 *Fund Wallet – {format_naira(amount)}*\n\n"
                f"Click to pay:\n🔗 {result['url']}\n\n"
                f"⏱ Link expires in 30 minutes.\n"
                f"Your wallet is credited automatically after payment.\n\n"
                f"Ref: `{result['reference']}`\n\n" + main_menu(tenant))
    return (f"❌ Could not generate link.\n{result.get('message', '')}\n\n"
            + main_menu(tenant))
