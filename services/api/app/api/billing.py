"""Billing: editions, subscriptions (monthly/annual), credits, metering, history, usage analytics.

Payments go through a pluggable provider (app.services.payments):
  * manual - pending invoices that an administrator marks as paid (enterprise invoicing / no card processor)
  * stripe - Stripe Checkout (hosted), Customer Portal and signed webhooks (IMS_PAYMENT_PROVIDER=stripe)
"""
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user, require
from app.models import BillingTransaction, Organization, StorageRecord, Subscription, UsageRecord, User
from app.services.audit import audit
from app.services import payments
from app.services.jobs import PLAN_DEFAULTS

router = APIRouter(prefix="/billing", tags=["billing"])

EDITIONS = {
    "creator": {"name": "Creator", "monthly_cents": 2900, "annual_cents": 29000,
                "features": ["Personal model generation", "Standard image editing", "Personal model library"]},
    "professional": {"name": "Professional", "monthly_cents": 9900, "annual_cents": 99000,
                     "features": ["Advanced identity management", "Batch generation", "Professional photoshoots",
                                  "Campaign management", "Identity LoRA training"]},
    "business": {"name": "Business", "monthly_cents": 39900, "annual_cents": 399000,
                 "features": ["Product photography", "E-commerce studio", "Team workspaces", "Brand management"]},
    "enterprise": {"name": "Enterprise", "monthly_cents": None, "annual_cents": None,
                   "features": ["Organization controls", "Private GPU infrastructure", "Advanced security (MFA policy, "
                                "audit export)", "Dedicated resources", "Private deployment options"]},
}
CREDIT_PACKS = {"small": (1_000, 1500), "medium": (5_000, 6500), "large": (25_000, 29000)}  # credits, cents


class SubscribeIn(BaseModel):
    plan: str = Field(pattern="^(creator|professional|business|enterprise)$")
    billing_cycle: str = Field(default="monthly", pattern="^(monthly|annual)$")


class CreditPurchaseIn(BaseModel):
    pack: str = Field(pattern="^(small|medium|large)$")


@router.get("/plans")
def plans():
    return [{"id": k, **v, **{f"limits_{lk}": lv for lk, lv in PLAN_DEFAULTS[k].items()}} for k, v in EDITIONS.items()] + \
        [{"credit_packs": {k: {"credits": c, "price_cents": p} for k, (c, p) in CREDIT_PACKS.items()}}]


@router.get("/summary")
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org = user.org
    sub = db.scalar(select(Subscription).where(Subscription.org_id == org.id, Subscription.status == "active")
                    .order_by(Subscription.created_at.desc()))
    month_start = date.today().replace(day=1)
    usage = db.execute(select(UsageRecord.kind, func.sum(UsageRecord.units), func.sum(UsageRecord.credits),
                              func.sum(UsageRecord.gpu_seconds))
                       .where(UsageRecord.org_id == org.id, UsageRecord.day >= month_start)
                       .group_by(UsageRecord.kind)).all()
    storage = db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0)).where(StorageRecord.org_id == org.id))
    limits = PLAN_DEFAULTS.get(org.plan, {})
    return {
        "plan": org.plan, "edition": EDITIONS.get(org.plan), "credit_balance": org.credit_balance,
        "subscription": None if sub is None else {
            "plan": sub.plan, "billing_cycle": sub.billing_cycle, "status": sub.status,
            "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
            "monthly_credits": sub.monthly_credits},
        "usage_this_month": [{"kind": k, "units": int(u or 0), "credits": int(c or 0), "gpu_seconds": float(g or 0)}
                             for k, u, c, g in usage],
        "storage_bytes": int(storage), "storage_quota_mb": org.policies.get("storage_quota_mb", limits.get("storage_mb")),
        "can_manage": user.org_role in ("owner", "admin"),
        "provider": payments.provider_name(),
        "has_billing_account": bool(org.billing_customer_id),
    }


@router.get("/transactions")
def transactions(limit: int = 100, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(BillingTransaction).where(BillingTransaction.org_id == user.org_id)
                      .order_by(BillingTransaction.created_at.desc()).limit(min(limit, 500))).all()
    return [{"id": str(t.id), "kind": t.kind, "description": t.description, "amount_cents": t.amount_cents,
             "currency": t.currency, "credits": t.credits, "status": t.status, "created_at": t.created_at.isoformat()}
            for t in rows]


@router.get("/usage")
def usage_analytics(days: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    since = date.today() - timedelta(days=min(days, 365))
    rows = db.execute(select(UsageRecord.day, UsageRecord.kind, func.sum(UsageRecord.units), func.sum(UsageRecord.gpu_seconds))
                      .where(UsageRecord.org_id == user.org_id, UsageRecord.day >= since)
                      .group_by(UsageRecord.day, UsageRecord.kind).order_by(UsageRecord.day)).all()
    return [{"day": d.isoformat(), "kind": k, "units": int(u or 0), "gpu_seconds": float(g or 0)} for d, k, u, g in rows]


@router.post("/subscribe", status_code=201)
def subscribe(body: SubscribeIn, request: Request, user: User = Depends(require(org_role="owner")),
              db: Session = Depends(get_db)):
    ed = EDITIONS[body.plan]
    price = ed["monthly_cents"] if body.billing_cycle == "monthly" else ed["annual_cents"]
    tx = BillingTransaction(org_id=user.org_id, user_id=user.id, kind="subscription", status="pending",
                            amount_cents=price or 0, description=f"{ed['name']} ({body.billing_cycle})",
                            provider_ref=f"manual:{body.plan}:{body.billing_cycle}")
    db.add(tx)
    db.flush()
    audit(db, user.id, "billing.subscribe_requested", tx, request, plan=body.plan, cycle=body.billing_cycle)
    if price and payments.provider_name() == "stripe":
        url = payments.create_checkout(db, tx, user.org, user.email, mode="subscription",
                                       price_key=f"{body.plan}:{body.billing_cycle}")
        db.commit()
        return {"transaction_id": str(tx.id), "status": "pending", "checkout_url": url,
                "message": "Redirecting to secure checkout."}
    db.commit()
    return {"transaction_id": str(tx.id), "status": "pending",
            "message": "Invoice created. The plan activates when payment is confirmed."
            if price else "Enterprise plans are activated by your account manager."}


@router.post("/credits", status_code=201)
def buy_credits(body: CreditPurchaseIn, request: Request, user: User = Depends(require(org_role="admin")),
                db: Session = Depends(get_db)):
    credits, cents = CREDIT_PACKS[body.pack]
    tx = BillingTransaction(org_id=user.org_id, user_id=user.id, kind="credit_purchase", status="pending",
                            amount_cents=cents, credits=credits, description=f"{credits} credits",
                            provider_ref=f"manual:credits:{body.pack}")
    db.add(tx)
    db.flush()
    audit(db, user.id, "billing.credits_requested", tx, request, pack=body.pack)
    if payments.provider_name() == "stripe":
        url = payments.create_checkout(db, tx, user.org, user.email, mode="payment", price_key=f"credits:{body.pack}")
        db.commit()
        return {"transaction_id": str(tx.id), "status": "pending", "checkout_url": url}
    db.commit()
    return {"transaction_id": str(tx.id), "status": "pending"}


@router.post("/portal")
def billing_portal(user: User = Depends(require(org_role="admin"))):
    """Stripe Customer Portal: update card, download invoices, cancel or switch plan."""
    if payments.provider_name() != "stripe":
        raise HTTPException(409, "Online billing portal is not enabled (manual invoicing)")
    return {"url": payments.create_portal(user.org)}


@router.post("/webhooks/stripe", include_in_schema=False)
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    """Public endpoint authenticated by the Stripe-Signature HMAC (no user session)."""
    from app.core.config import get_settings

    secret = get_settings().stripe_webhook_secret
    if not secret:
        raise HTTPException(503, "Stripe webhooks are not configured")
    payload = await request.body()
    payments.verify_signature(payload, request.headers.get("stripe-signature"), secret)
    event = payments.parse_event(payload)
    outcome = payments.handle_stripe_event(db, event)
    db.commit()
    return {"received": True, "outcome": outcome}


def settle_transaction(db: Session, tx: BillingTransaction) -> Subscription | None:
    """Apply a paid transaction (called by admin 'mark paid' or a payment-provider webhook).
    Returns the new Subscription for subscription transactions."""
    if tx.status != "pending":
        raise HTTPException(409, f"Transaction is {tx.status}")
    org = db.get(Organization, tx.org_id)
    tx.status = "completed"
    if tx.kind == "credit_purchase":
        org.credit_balance += tx.credits
    elif tx.kind == "subscription":
        _, plan, cycle = (tx.provider_ref or "manual:creator:monthly").split(":")[:3]
        for s in db.scalars(select(Subscription).where(Subscription.org_id == org.id, Subscription.status == "active")):
            s.status = "replaced"
        now = datetime.now(UTC)
        credits = PLAN_DEFAULTS[plan]["monthly_credits"]
        sub = Subscription(org_id=org.id, user_id=tx.user_id, plan=plan, billing_cycle=cycle, monthly_credits=credits,
                           current_period_start=now,
                           current_period_end=now + timedelta(days=365 if cycle == "annual" else 30),
                           features=EDITIONS[plan]["features"])
        db.add(sub)
        org.plan = plan
        org.credit_balance += credits
        db.add(BillingTransaction(org_id=org.id, user_id=tx.user_id, kind="credit_grant", credits=credits,
                                  description=f"{EDITIONS[plan]['name']} plan credits"))
        return sub
    return None




