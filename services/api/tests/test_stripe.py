"""Stripe integration against a mock Stripe REST API (httpx MockTransport) + signed webhooks."""
import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import parse_qsl

import httpx
import pytest
from conftest import API

WHSEC = "whsec_test_secret"
PRICES = {"professional:monthly": "price_pro_m", "professional:annual": "price_pro_y", "credits:small": "price_cred_s"}


@pytest.fixture
def stripe(monkeypatch):
    """Switch the app to Stripe and capture every outgoing Stripe API call."""
    from app.core.config import get_settings
    from app.services import payments

    s = get_settings()
    monkeypatch.setattr(s, "payment_provider", "stripe")
    monkeypatch.setattr(s, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(s, "stripe_webhook_secret", WHSEC)
    monkeypatch.setattr(s, "stripe_prices", PRICES)
    calls = []

    def handler(request: httpx.Request):
        form = dict(parse_qsl(request.content.decode()))
        calls.append({"path": request.url.path, "form": form, "idem": request.headers.get("Idempotency-Key"),
                      "auth": request.headers.get("Authorization")})
        if request.url.path.endswith("/customers"):
            return httpx.Response(200, json={"id": "cus_123"})
        if request.url.path.endswith("/checkout/sessions"):
            return httpx.Response(200, json={"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"})
        if request.url.path.endswith("/billing_portal/sessions"):
            return httpx.Response(200, json={"url": "https://billing.stripe.com/p/session_1"})
        return httpx.Response(404, json={"error": {"message": "unexpected"}})

    monkeypatch.setattr(payments, "stripe_client",
                        lambda: payments.StripeClient("sk_test_123", transport=httpx.MockTransport(handler)))
    return calls


def signed(client, event: dict, secret=WHSEC, ts=None):
    body = json.dumps(event).encode()
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return client.post(f"{API}/billing/webhooks/stripe", content=body,
                       headers={"Stripe-Signature": f"t={ts},v1={sig}", "Content-Type": "application/json"})


def checkout_event(tx_id, org_id, sub="sub_123", amount=9900):
    return {"id": f"evt_{uuid.uuid4().hex[:10]}", "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_test_1", "payment_status": "paid", "customer": "cus_123", "subscription": sub,
                                "amount_total": amount, "metadata": {"tx_id": tx_id, "org_id": org_id}}}}


def test_subscription_checkout_webhook_settlement_and_idempotency(user, client, stripe):
    r = user.post("/billing/subscribe", json={"plan": "professional", "billing_cycle": "monthly"})
    assert r.status_code == 201 and r.json()["checkout_url"].startswith("https://checkout.stripe.com/")
    cust, sess = stripe[0], stripe[1]
    assert cust["path"].endswith("/customers") and cust["idem"].startswith("customer-")
    assert sess["form"]["mode"] == "subscription" and sess["form"]["line_items[0][price]"] == "price_pro_m"
    assert sess["form"]["metadata[tx_id]"] == r.json()["transaction_id"] and sess["form"]["customer"] == "cus_123"
    assert sess["form"]["subscription_data[metadata][org_id]"] == user.org_id
    assert sess["idem"] == f"checkout-{r.json()['transaction_id']}" and sess["auth"].startswith("Basic ")
    before = user.get("/billing/summary").json()
    assert before["plan"] == "creator" and before["provider"] == "stripe"
    ev = checkout_event(r.json()["transaction_id"], user.org_id)
    w = signed(client, ev)
    assert w.status_code == 200 and w.json()["outcome"] == "settled subscription"
    after = user.get("/billing/summary").json()
    assert after["plan"] == "professional" and after["credit_balance"] == before["credit_balance"] + 5000
    assert signed(client, ev).json()["outcome"].startswith("duplicate")  # Stripe retries are applied once
    assert user.get("/billing/summary").json()["credit_balance"] == after["credit_balance"]


def test_webhook_signature_is_enforced(client, stripe):
    ev = {"id": "evt_x", "type": "checkout.session.completed", "data": {"object": {}}}
    assert signed(client, ev, secret="whsec_wrong").status_code == 400
    assert signed(client, ev, ts=int(time.time()) - 3600).status_code == 400  # replayed / stale
    r = client.post(f"{API}/billing/webhooks/stripe", content=b"{}")
    assert r.status_code == 400


def test_credit_purchase_renewal_failure_and_cancellation(user, client, stripe):
    from app.core.db import SessionLocal
    from app.models import Notification

    r = user.post("/billing/credits", json={"pack": "small"})
    assert stripe[-1]["form"]["mode"] == "payment" and stripe[-1]["form"]["line_items[0][price]"] == "price_cred_s"
    bal = user.get("/billing/summary").json()["credit_balance"]
    signed(client, checkout_event(r.json()["transaction_id"], user.org_id, sub=None, amount=1500))
    assert user.get("/billing/summary").json()["credit_balance"] == bal + 1000

    t = user.post("/billing/subscribe", json={"plan": "professional", "billing_cycle": "annual"}).json()
    signed(client, checkout_event(t["transaction_id"], user.org_id, sub="sub_renew"))
    bal = user.get("/billing/summary").json()["credit_balance"]
    renew = {"id": "evt_renew_1", "type": "invoice.paid", "data": {"object": {
        "id": "in_1", "billing_reason": "subscription_cycle", "subscription": "sub_renew", "amount_paid": 99000}}}
    assert signed(client, renew).json()["outcome"] == "renewed"
    assert user.get("/billing/summary").json()["credit_balance"] == bal + 5000
    failed = {"id": "evt_fail_1", "type": "invoice.payment_failed", "data": {"object": {"subscription": "sub_renew"}}}
    assert signed(client, failed).json()["outcome"] == "owner notified"
    with SessionLocal() as db:
        assert db.query(Notification).filter(Notification.kind == "billing.payment_failed").count() >= 1
    gone = {"id": "evt_del_1", "type": "customer.subscription.deleted", "data": {"object": {"id": "sub_renew"}}}
    assert signed(client, gone).json()["outcome"] == "canceled"
    assert user.get("/billing/summary").json()["plan"] == "creator"
    assert user.post("/billing/portal").json()["url"].startswith("https://billing.stripe.com/")


def test_manual_mode_unchanged(user):
    r = user.post("/billing/subscribe", json={"plan": "professional", "billing_cycle": "monthly"})
    assert r.status_code == 201 and "checkout_url" not in r.json()
    assert user.get("/billing/summary").json()["provider"] == "manual"
    assert user.post("/billing/portal").status_code == 409


def test_stripe_form_encoding():
    from app.services.payments import _flatten

    enc = dict(_flatten({"line_items": [{"price": "p", "quantity": 1}], "metadata": {"a": "b"}, "x": True, "n": None}))
    assert enc == {"line_items[0][price]": "p", "line_items[0][quantity]": "1", "metadata[a]": "b", "x": "true"}
