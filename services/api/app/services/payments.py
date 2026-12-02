"""Payment providers: manual invoices (admin marks paid) and Stripe (Checkout + Customer Portal + webhooks).

Stripe is called over its REST API with httpx (no SDK dependency). Card data never touches this platform:
customers pay on Stripe-hosted Checkout, and the platform reacts to signed webhooks.

Configuration (env):  IMS_PAYMENT_PROVIDER=stripe, IMS_STRIPE_SECRET_KEY, IMS_STRIPE_WEBHOOK_SECRET,
IMS_STRIPE_PRICES='{"creator:monthly":"price_...","creator:annual":"price_...",...,"credits:small":"price_..."}'
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import BillingTransaction, Organization, OrganizationMember, PaymentEvent, Subscription

log = logging.getLogger("ims.payments")
SIGNATURE_TOLERANCE_SECONDS = 300


def provider_name() -> str:
    s = get_settings()
    return "stripe" if s.payment_provider == "stripe" and s.stripe_secret_key else "manual"


# ---------------------------------------------------------------- Stripe REST client
def _flatten(data: dict, prefix: str = "") -> list[tuple[str, str]]:
    """Encode nested dicts/lists the way Stripe expects: line_items[0][price]=..., metadata[k]=..."""
    out: list[tuple[str, str]] = []
    for k, v in data.items():
        key = f"{prefix}[{k}]" if prefix else str(k)
        if isinstance(v, dict):
            out += _flatten(v, key)
        elif isinstance(v, list):
            for i, item in enumerate(v):
                out += _flatten(item, f"{key}[{i}]") if isinstance(item, dict) else [(f"{key}[{i}]", str(item))]
        elif v is not None:
            out.append((key, str(v).lower() if isinstance(v, bool) else str(v)))
    return out


class StripeClient:
    def __init__(self, secret_key: str, api_base: str | None = None, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(base_url=api_base or get_settings().stripe_api_base, timeout=30,
                                    auth=(secret_key, ""), transport=transport,
                                    headers={"Stripe-Version": "2024-06-20"})

    def post(self, path: str, data: dict, idempotency_key: str | None = None) -> dict:
        from urllib.parse import urlencode

        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        # Explicit form encoding: Stripe needs repeated/bracketed keys (line_items[0][price]=...).
        r = self._client.post(path, content=urlencode(_flatten(data)), headers=headers)
        if r.status_code >= 400:
            msg = r.json().get("error", {}).get("message", r.text) if r.headers.get("content-type", "").startswith(
                "application/json") else r.text
            log.error("Stripe %s failed: %s %s", path, r.status_code, msg)
            raise HTTPException(502, f"Payment provider error: {msg[:200]}")
        return r.json()


def stripe_client() -> StripeClient:
    s = get_settings()
    if not s.stripe_secret_key:
        raise HTTPException(503, "Stripe is not configured")
    return StripeClient(s.stripe_secret_key)


def price_id(key: str) -> str:
    pid = (get_settings().stripe_prices or {}).get(key)
    if not pid:
        raise HTTPException(422, f"No Stripe price configured for '{key}' (set IMS_STRIPE_PRICES)")
    return pid


def _base_url() -> str:
    return get_settings().public_base_url.rstrip("/")


def ensure_customer(db: Session, client: StripeClient, org: Organization, email: str) -> str:
    if org.billing_customer_id:
        return org.billing_customer_id
    cus = client.post("/customers", {"email": email, "name": org.name, "metadata": {"org_id": str(org.id)}},
                      idempotency_key=f"customer-{org.id}")
    org.billing_customer_id = cus["id"]
    return cus["id"]


def create_checkout(db: Session, tx: BillingTransaction, org: Organization, email: str, *, mode: str,
                    price_key: str) -> str:
    """Create a Stripe Checkout Session for a pending transaction; returns the hosted payment URL."""
    client = stripe_client()
    customer = ensure_customer(db, client, org, email)
    meta = {"tx_id": str(tx.id), "org_id": str(org.id)}
    data = {
        "mode": mode, "customer": customer, "client_reference_id": str(tx.id),
        "line_items": [{"price": price_id(price_key), "quantity": 1}],
        "success_url": f"{_base_url()}/billing/?checkout=success&tx={tx.id}",
        "cancel_url": f"{_base_url()}/billing/?checkout=cancelled&tx={tx.id}",
        "metadata": meta,
    }
    if mode == "subscription":
        data["subscription_data"] = {"metadata": meta}
    else:
        data["payment_intent_data"] = {"metadata": meta}
    session = client.post("/checkout/sessions", data, idempotency_key=f"checkout-{tx.id}")
    tx.provider_ref = f"stripe:{price_key}:{session['id']}"
    return session["url"]


def create_portal(org: Organization) -> str:
    if not org.billing_customer_id:
        raise HTTPException(409, "No billing account yet - subscribe or buy credits first")
    session = stripe_client().post("/billing_portal/sessions", {"customer": org.billing_customer_id,
                                                                "return_url": f"{_base_url()}/billing/"})
    return session["url"]


# ---------------------------------------------------------------- webhooks
def verify_signature(payload: bytes, header: str | None, secret: str, now: float | None = None) -> None:
    """Stripe-Signature: t=<unix>,v1=<hex hmac-sha256(secret, f"{t}.{payload}")> (multiple v1 allowed)."""
    if not header:
        raise HTTPException(400, "Missing Stripe-Signature header")
    parts = [p.split("=", 1) for p in header.split(",") if "=" in p]
    ts = next((v for k, v in parts if k == "t"), None)
    sigs = [v for k, v in parts if k == "v1"]
    if not ts or not sigs or not ts.isdigit():
        raise HTTPException(400, "Malformed Stripe-Signature header")
    if abs((now or time.time()) - int(ts)) > SIGNATURE_TOLERANCE_SECONDS:
        raise HTTPException(400, "Stale webhook timestamp")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in sigs):
        raise HTTPException(400, "Invalid webhook signature")


def _org_owner(db: Session, org_id: uuid.UUID) -> uuid.UUID | None:
    m = db.scalar(select(OrganizationMember).where(OrganizationMember.org_id == org_id,
                                                   OrganizationMember.role == "owner").order_by(OrganizationMember.created_at))
    return m.user_id if m else None


def handle_stripe_event(db: Session, event: dict) -> str:
    """Apply one verified Stripe event exactly once. Returns a short outcome string."""
    from app.api.billing import settle_transaction  # local import avoids a cycle
    from app.services.notify import notify

    if db.scalar(select(PaymentEvent).where(PaymentEvent.provider == "stripe", PaymentEvent.event_id == event["id"])):
        return "duplicate (already processed)"
    etype, obj = event.get("type", ""), (event.get("data") or {}).get("object") or {}
    meta = obj.get("metadata") or {}
    org_id = uuid.UUID(meta["org_id"]) if meta.get("org_id") else None
    outcome = "ignored"

    if etype == "checkout.session.completed" and obj.get("payment_status") in ("paid", "no_payment_required"):
        tx = db.get(BillingTransaction, uuid.UUID(meta["tx_id"])) if meta.get("tx_id") else None
        if tx is None:
            outcome = "unknown transaction"
        elif tx.status == "pending":
            tx.amount_cents = obj.get("amount_total") or tx.amount_cents
            sub = settle_transaction(db, tx)  # returns the newly created Subscription (no stale lookup)
            org = db.get(Organization, tx.org_id)
            if obj.get("customer") and not org.billing_customer_id:
                org.billing_customer_id = obj["customer"]
            if sub is not None and obj.get("subscription"):
                sub.provider, sub.provider_subscription_id = "stripe", obj["subscription"]
            outcome = f"settled {tx.kind}"
        else:
            outcome = f"transaction already {tx.status}"

    elif etype == "invoice.paid" and obj.get("billing_reason") == "subscription_cycle":
        sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == obj.get("subscription")))
        if sub:
            org = db.get(Organization, sub.org_id)
            org_id = org.id
            now = datetime.now(UTC)
            sub.status, sub.current_period_start = "active", now
            sub.current_period_end = now + timedelta(days=365 if sub.billing_cycle == "annual" else 30)
            org.credit_balance += sub.monthly_credits
            db.add(BillingTransaction(org_id=org.id, kind="subscription", status="completed",
                                      amount_cents=obj.get("amount_paid") or 0, credits=sub.monthly_credits,
                                      description=f"{sub.plan.title()} renewal", provider_ref=f"stripe:{obj.get('id')}"))
            outcome = "renewed"
        else:
            outcome = "unknown subscription"

    elif etype == "invoice.payment_failed":
        sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == obj.get("subscription")))
        if sub:
            org_id = sub.org_id
            owner = _org_owner(db, sub.org_id)
            if owner:
                notify(db, owner, "billing.payment_failed", "Subscription payment failed",
                       body="Please update your payment method in the billing portal.", link="/billing")
            outcome = "owner notified"

    elif etype == "customer.subscription.deleted":
        sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == obj.get("id")))
        if sub:
            org_id = sub.org_id
            sub.status = "canceled"
            org = db.get(Organization, sub.org_id)
            org.plan = "creator"
            owner = _org_owner(db, sub.org_id)
            if owner:
                notify(db, owner, "billing.subscription_canceled", f"{sub.plan.title()} subscription ended",
                       body="Your organization is back on the Creator plan.", link="/billing")
            outcome = "canceled"

    db.add(PaymentEvent(provider="stripe", event_id=event["id"], event_type=etype, org_id=org_id, outcome=outcome[:200]))
    return outcome


def parse_event(payload: bytes) -> dict:
    try:
        event = json.loads(payload)
    except json.JSONDecodeError as e:
        raise HTTPException(400, "Invalid JSON") from e
    if not isinstance(event, dict) or "id" not in event or "type" not in event:
        raise HTTPException(400, "Not a Stripe event")
    return event
