"""
views.py — Tenant-aware webhook endpoints.
Each tenant gets their own webhook URL containing their slug:
  POST /webhook/<slug>/whatsapp/
  POST /webhook/<slug>/paystack/
  GET  /webhook/<slug>/paystack/callback/

The slug resolves the Tenant at request time; from that point
all logic is scoped to that tenant.
"""
import json
import logging
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404

from .models import Tenant
from .handler import process_message
from .services import confirm_paystack_payment, notify_user, log_message

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# WhatsApp webhook
# ─────────────────────────────────────────────────────────────

@csrf_exempt
def whatsapp_webhook(request, tenant_slug):
    if request.method != 'POST':
        return HttpResponse("Method not allowed", status=405)

    tenant = get_object_or_404(Tenant, slug=tenant_slug, is_active=True)

    from_phone = request.POST.get('From', '')
    body       = request.POST.get('Body', '').strip()
    num_media  = int(request.POST.get('NumMedia', 0))

    logger.info(f"[{tenant.slug}] WA IN | {from_phone}: {body[:80]}")

    if not from_phone or (not body and num_media == 0):
        return HttpResponse("", content_type='text/xml')

    if num_media > 0 and not body:
        body = "IMAGE"

    # Optional: validate Twilio signature in production
    # from twilio.request_validator import RequestValidator
    # validator = RequestValidator(tenant.effective_twilio_token())
    # sig = request.META.get('HTTP_X_TWILIO_SIGNATURE', '')
    # if not validator.validate(request.build_absolute_uri(), request.POST, sig):
    #     return HttpResponse("Forbidden", status=403)

    try:
        reply = process_message(tenant, from_phone, body)
    except Exception as e:
        logger.exception(f"[{tenant.slug}] Error processing message: {e}")
        reply = "⚠️ An error occurred. Please try again or send *MENU*."

    from twilio.twiml.messaging_response import MessagingResponse
    resp = MessagingResponse()
    resp.message(reply)
    return HttpResponse(str(resp), content_type='text/xml')


# ─────────────────────────────────────────────────────────────
# Paystack webhook
# ─────────────────────────────────────────────────────────────

@csrf_exempt
def paystack_webhook(request, tenant_slug):
    if request.method != 'POST':
        return HttpResponse("Method not allowed", status=405)

    tenant = get_object_or_404(Tenant, slug=tenant_slug, is_active=True)

    # Verify Paystack signature
    import hmac, hashlib
    sig      = request.META.get('HTTP_X_PAYSTACK_SIGNATURE', '')
    payload  = request.body
    expected = hmac.new(
        tenant.effective_paystack_secret().encode(),
        payload, hashlib.sha512
    ).hexdigest()

    if sig != expected:
        logger.warning(f"[{tenant.slug}] Invalid Paystack signature")
        return HttpResponse("Forbidden", status=403)

    try:
        data  = json.loads(payload)
        event = data.get('event')
        if event == 'charge.success':
            reference = data['data']['reference']
            result    = confirm_paystack_payment(reference)
            if result['success']:
                bot_user = result['bot_user']
                amount   = result['amount']
                notify_user(
                    tenant, bot_user.phone_number,
                    f"✅ *Wallet Funded!*\n\n"
                    f"₦{amount:,.2f} added to your {tenant.bot_name} wallet.\n"
                    f"New balance: ₦{bot_user.wallet_balance:,.2f}\n\n"
                    "Send *MENU* to continue."
                )
    except Exception as e:
        logger.exception(f"[{tenant.slug}] Paystack webhook error: {e}")

    return HttpResponse("OK", status=200)


# ─────────────────────────────────────────────────────────────
# Paystack browser callback (redirect after payment page)
# ─────────────────────────────────────────────────────────────

def paystack_callback(request, tenant_slug):
    tenant    = get_object_or_404(Tenant, slug=tenant_slug, is_active=True)
    reference = request.GET.get('reference', '')
    if reference:
        result = confirm_paystack_payment(reference)
        if result['success']:
            return HttpResponse(
                f"<h2>✅ Payment successful!</h2>"
                f"<p>Your {tenant.bot_name} wallet has been funded.</p>"
                f"<p>Return to WhatsApp to continue.</p>",
                content_type='text/html'
            )
    return HttpResponse(
        "<h2>Payment pending.</h2>"
        "<p>Your wallet will be credited shortly.</p>",
        content_type='text/html'
    )


# ─────────────────────────────────────────────────────────────
# Platform health check
# ─────────────────────────────────────────────────────────────

def health(request):
    return HttpResponse("OK", status=200)
