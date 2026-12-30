"""Reproducible synthetic V1 acceptance dataset seeder (isolated local/test DB ONLY).

Safety guard: refuses to run against any hosted Supabase database URL.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import os
import sys
import uuid
from typing import Any

from sqlalchemy.orm import Session

from backend.app.auth.password_auth import hash_password
from backend.app.db.models import (
    AccountSubscription,
    AiInteractionEvent,
    Bill,
    ConversationSession,
    DishCostProfile,
    Menu,
    MenuItemIndex,
    MenuRevision,
    Order,
    OrderItem,
    QrVisitEvent,
    Restaurant,
    RestaurantBillingConfig,
    RestaurantMembership,
    RestaurantTable,
    UserProfile,
)
from backend.app.services.billing import compute_bill_totals


def _assert_not_hosted_supabase(db_url: str) -> None:
    lower = (db_url or "").lower()
    if "supabase.co" in lower or "supabase.com" in lower:
        raise RuntimeError(
            "REFUSED: seed_v1_acceptance_data.py must NEVER run against hosted Supabase."
        )


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def seed_acceptance_dataset(session: Session, *, now: datetime | None = None) -> dict[str, Any]:
    """Seed Palate Test Bistro (A), Palate Portfolio Test (B), and Outsider Kitchen (C)."""
    ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    # --- Users ---
    owner_id = uuid.uuid4()
    manager_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    chef_id = uuid.uuid4()
    outsider_id = uuid.uuid4()

    users = [
        UserProfile(id=owner_id, email="owner@palate-audit.test", full_name="Audit Owner", account_role="standard", is_active=True),
        UserProfile(id=manager_id, email="manager@palate-audit.test", full_name="Audit Manager", account_role="standard", is_active=True),
        UserProfile(id=staff_id, email="staff@palate-audit.test", full_name="Audit Staff", account_role="standard", is_active=True),
        UserProfile(
            id=chef_id,
            email="chef@palate-audit.test",
            full_name="Audit Kitchen Manager",
            password_hash=hash_password("AuditChefPass!2026"),
            account_role="chef",
            is_active=True,
        ),
        UserProfile(id=outsider_id, email="outsider@palate-audit.test", full_name="Outsider Owner", account_role="standard", is_active=True),
    ]
    session.add_all(users)
    session.flush()

    # --- Subscriptions (active Professional plans for seeded owners) ---
    owner_sub = AccountSubscription(
        id=uuid.uuid4(),
        owner_user_id=owner_id,
        plan_code="professional",
        status="active",
        pricing_status="tbd",
        version=1,
    )
    outsider_sub = AccountSubscription(
        id=uuid.uuid4(),
        owner_user_id=outsider_id,
        plan_code="professional",
        status="active",
        pricing_status="tbd",
        version=1,
    )
    session.add_all([owner_sub, outsider_sub])
    session.flush()

    # --- Restaurants ---
    rest_a = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=owner_sub.id,
        name="Palate Test Bistro",
        slug="palate-test-bistro",
        currency="INR",
        timezone="Asia/Kolkata",
        status="active",
        address="14 Residency Road",
        city="Bengaluru",
        country="India",
        phone="+91 80 4123 4567",
        website="https://palate-audit.example",
    )
    rest_b = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=owner_sub.id,
        name="Palate Portfolio Test",
        slug="palate-portfolio-test",
        currency="INR",
        timezone="Asia/Kolkata",
        status="active",
        address="88 Indiranagar 100ft Rd",
        city="Bengaluru",
        country="India",
        phone="+91 80 4987 6543",
    )
    rest_c = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=outsider_sub.id,
        name="Palate Outsider Kitchen",
        slug="palate-outsider-kitchen",
        currency="INR",
        timezone="Asia/Kolkata",
        status="active",
        city="Chennai",
        country="India",
    )
    session.add_all([rest_a, rest_b, rest_c])
    session.flush()

    # --- Memberships ---
    session.add_all([
        RestaurantMembership(restaurant_id=rest_a.id, user_id=owner_id, role="owner"),
        RestaurantMembership(restaurant_id=rest_a.id, user_id=manager_id, role="manager"),
        RestaurantMembership(restaurant_id=rest_a.id, user_id=staff_id, role="staff"),
        RestaurantMembership(restaurant_id=rest_a.id, user_id=chef_id, role="chef"),
        RestaurantMembership(restaurant_id=rest_b.id, user_id=owner_id, role="owner"),
        RestaurantMembership(restaurant_id=rest_c.id, user_id=outsider_id, role="owner"),
    ])

    # --- Billing configs ---
    session.add(
        RestaurantBillingConfig(
            restaurant_id=rest_a.id,
            legal_name="Palate Test Bistro Hospitality Pvt Ltd",
            gstin="29ABCDE1234F1Z5",
            state="Karnataka",
            pin_code="560025",
            tagline="Modern Coastal & Tandoor Kitchen",
            show_gstin=True,
            tax_inclusive=False,
            tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
            service_charge_bps=500,
            rounding_mode="nearest_rupee",
            invoice_prefix="PTB",
            receipt_header="Tax Invoice",
            receipt_footer="Thank you for dining at Palate Test Bistro!",
            receipt_terms="Subject to Bengaluru jurisdiction.",
            receipt_return_message="Visit us again soon!",
            kot_header="MAIN KITCHEN - NO PRICES",
            show_receipt_qr=True,
            paper_width_mm=80,
        )
    )
    session.add(
        RestaurantBillingConfig(
            restaurant_id=rest_b.id,
            legal_name="Palate Portfolio Test LLP",
            gstin="29ZYXWV9876E1Z2",
            state="Karnataka",
            pin_code="560038",
            show_gstin=True,
            tax_inclusive=False,
            tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
            service_charge_bps=0,
            rounding_mode="none",
            invoice_prefix="PPT",
            receipt_footer="Thanks for visiting Palate Portfolio Test!",
            paper_width_mm=80,
        )
    )

    # --- Menus & Item Index (12 items across 3 categories for Rest A) ---
    menu_a = Menu(id=uuid.uuid4(), restaurant_id=rest_a.id, name="All Day Menu", status="active")
    menu_b = Menu(id=uuid.uuid4(), restaurant_id=rest_b.id, name="Portfolio Menu", status="active")
    session.add_all([menu_a, menu_b])
    session.flush()

    rev_a = MenuRevision(
        id=uuid.uuid4(), restaurant_id=rest_a.id, menu_id=menu_a.id, revision_number=1,
        snapshot={"currency": "INR", "categories": []}, content_hash="seed-a-v1", review_status="published",
    )
    rev_b = MenuRevision(
        id=uuid.uuid4(), restaurant_id=rest_b.id, menu_id=menu_b.id, revision_number=1,
        snapshot={"currency": "INR", "categories": []}, content_hash="seed-b-v1", review_status="published",
    )
    session.add_all([rev_a, rev_b])
    session.flush()
    menu_a.current_published_revision_id = rev_a.id
    menu_b.current_published_revision_id = rev_b.id

    items_a = [
        # (item_id, name, category, unit_price_minor, cost_minor_or_None)
        ("d-star", "Malabar Pepper Chicken With Extra Flaky Parotta", "Mains", 40000, 12000),      # Star (high margin, high qty)
        ("d-plow", "Masala Dosa", "Mains", 15000, 10000),                                         # Plowhorse (low margin, high qty)
        ("d-puzzle", "Artisan Truffle Paneer Platter", "Starters", 60000, 15000),                 # Puzzle (high margin, low qty)
        ("d-dog", "Plain Steamed Rice Bowl", "Mains", 10000, 8000),                               # Dog (low margin, low qty)
        ("d-st1", "Crispy Calamari", "Starters", 32000, 14000),
        ("d-st2", "Smoked Paneer Tikka", "Starters", 28000, 10000),
        ("d-mn1", "Butter Naan Basket", "Mains", 12000, 3500),
        ("d-mn2", "Hyderabadi Veg Biryani", "Mains", 29000, 11000),
        ("d-mn3", "Ghee Roast Dosa", "Mains", 18000, 7000),
        ("d-bv1", "Fresh Lime Soda", "Beverages", 10000, 2000),
        ("d-bv2", "Filter Coffee", "Beverages", 8000, 2200),
        ("d-bv3", "Seasonal Mango Lassi", "Beverages", 14000, None),                              # Uncosted item
    ]
    for iid, name, cat, _price, cost in items_a:
        session.add(
            MenuItemIndex(
                restaurant_id=rest_a.id,
                menu_id=menu_a.id,
                revision_id=rev_a.id,
                persistent_item_id=iid,
                item_name=name,
                category_name=cat,
                dietary_type="veg" if "Chicken" not in name and "Calamari" not in name else "non_veg",
                availability="available",
                is_archived=False,
            )
        )
        if cost is not None:
            session.add(
                DishCostProfile(
                    restaurant_id=rest_a.id,
                    item_id=iid,
                    item_name=name,
                    ingredient_cost_minor=cost,
                    currency="INR",
                    updated_by="owner@palate-audit.test",
                )
            )

    # --- Tables for Rest A (including 1 empty unused table!) ---
    t1 = RestaurantTable(id=uuid.uuid4(), restaurant_id=rest_a.id, public_code="PTB-T1", name="Table 1", section="Main Hall", capacity=4, status="active")
    t2 = RestaurantTable(id=uuid.uuid4(), restaurant_id=rest_a.id, public_code="PTB-T2", name="Table 2", section="Main Hall", capacity=4, status="active")
    t3 = RestaurantTable(id=uuid.uuid4(), restaurant_id=rest_a.id, public_code="PTB-T3", name="Table 3", section="Patio", capacity=6, status="active")
    t4_empty = RestaurantTable(id=uuid.uuid4(), restaurant_id=rest_a.id, public_code="PTB-T4", name="Table 4", section="Patio", capacity=2, status="active")
    tb1 = RestaurantTable(id=uuid.uuid4(), restaurant_id=rest_b.id, public_code="PPT-T1", name="Table B1", section="Lounge", capacity=4, status="active")
    session.add_all([t1, t2, t3, t4_empty, tb1])
    session.flush()

    # --- Orders & Bills across 35 days for Rest A ---
    guest_raw_token = "guest-audit-valid-token-001"
    guest_order_id: uuid.UUID | None = None
    draft_bill_id: uuid.UUID | None = None
    finalized_bill_id: uuid.UUID | None = None
    other_rest_bill_id: uuid.UUID | None = None

    order_seq = 0
    bill_seq = 0
    for days_ago in range(34, -1, -1):
        created = ref_now - timedelta(days=days_ago, hours=4)
        order_seq += 1
        table = [t1, t2, t3][days_ago % 3]
        is_latest = days_ago == 0
        is_rejected = days_ago == 5
        is_cancelled = days_ago == 11

        status = "rejected" if is_rejected else ("cancelled" if is_cancelled else ("placed" if is_latest else "closed"))
        o = Order(
            id=uuid.uuid4(),
            restaurant_id=rest_a.id,
            menu_id=menu_a.id,
            table_id=table.id,
            table_number=table.name,
            table_key=table.name.lower(),
            order_number=f"ORD-{order_seq:04d}",
            status=status,
            currency="INR",
            total_minor=0,
            customer_notes="Allergy: peanuts" if is_latest else None,
            rejection_reason="Kitchen out of stock" if is_rejected else None,
            created_at=created,
            updated_at=created + timedelta(minutes=35),
            completed_at=None if status in {"rejected", "cancelled", "placed"} else created + timedelta(minutes=22),
            closed_at=None if status in {"rejected", "cancelled", "placed"} else created + timedelta(minutes=45 + (days_ago % 3) * 10),
            closed_by="manager@palate-audit.test" if status == "closed" else None,
            customer_session_token_hash=_hash_token(guest_raw_token) if is_latest else None,
            customer_session_expires_at=(ref_now + timedelta(hours=12)) if is_latest else None,
        )
        session.add(o)
        session.flush()

        # Assign items across orders (star & plowhorse popular, puzzle & dog low qty)
        line_specs = [("d-star", "Malabar Pepper Chicken With Extra Flaky Parotta", 40000, 2, "pending" if is_latest else "completed")]
        if days_ago % 2 == 0:
            line_specs.append(("d-plow", "Masala Dosa", 15000, 2, "pending" if is_latest else "completed"))
        if days_ago == 2:
            line_specs.append(("d-puzzle", "Artisan Truffle Paneer Platter", 60000, 1, "completed"))
            line_specs.append(("d-dog", "Plain Steamed Rice Bowl", 10000, 1, "completed"))
            # Add a rejected item that MUST be excluded from bill & dish sales!
            line_specs.append(("d-bv3", "Seasonal Mango Lassi", 14000, 1, "rejected"))
        if days_ago in (1, 3, 4):
            line_specs.append(("d-bv1", "Fresh Lime Soda", 10000, 2, "completed"))

        live_total = 0
        bill_items_snap = []
        for idx, (iid, iname, unit_p, qty, it_st) in enumerate(line_specs):
            lt = unit_p * qty
            session.add(
                OrderItem(
                    order_id=o.id,
                    restaurant_id=rest_a.id,
                    item_id=iid,
                    item_name=iname,
                    quantity=qty,
                    unit_price_minor=unit_p,
                    line_total_minor=lt,
                    variant_label="Full" if "Chicken" in iname else None,
                    addon_labels=["Extra Gravy"] if "Chicken" in iname else [],
                    specifications="Less spicy" if idx == 0 and is_latest else None,
                    sort_order=idx,
                    status="rejected" if (is_rejected or it_st == "rejected") else it_st,
                    created_at=created,
                    updated_at=created + timedelta(minutes=15),
                )
            )
            if not is_rejected and it_st != "rejected":
                live_total += lt
                bill_items_snap.append({
                    "item_name": iname,
                    "quantity": qty,
                    "unit_price_minor": unit_p,
                    "line_total_minor": lt,
                    "variant_label": "Full" if "Chicken" in iname else None,
                    "addon_labels": ["Extra Gravy"] if "Chicken" in iname else [],
                    "combo_labels": [],
                    "specifications": "Less spicy" if idx == 0 and is_latest else None,
                })
        o.total_minor = live_total
        session.flush()

        # Finalize bills for most valid orders, keep one draft (days_ago == 1), leave some unbilled (days_ago in {3, 4})
        if not is_rejected and not is_cancelled and days_ago not in {3, 4}:
            bill_seq += 1
            is_draft = days_ago == 1
            totals = compute_bill_totals(
                subtotal_minor=live_total,
                discount_minor=0,
                discount_type="percent" if days_ago == 2 else "flat",
                discount_bps=1000 if days_ago == 2 else 0,
                service_charge_bps=500,
                tax_components=[{"name": "CGST", "bps": 250}, {"name": "SGST", "bps": 250}],
                tax_inclusive=False,
                rounding_mode="nearest_rupee",
            )
            bn = f"PTB-{bill_seq:04d}"
            b = Bill(
                id=uuid.uuid4(),
                restaurant_id=rest_a.id,
                order_id=o.id,
                bill_number=bn,
                status="draft" if is_draft else "finalized",
                currency="INR",
                subtotal_minor=totals["subtotal_minor"],
                discount_type=totals["discount_type"],
                discount_bps=totals["discount_bps"],
                discount_minor=totals["discount_minor"],
                discount_reason="Audit 10% off" if days_ago == 2 else None,
                service_charge_minor=totals["service_charge_minor"],
                round_off_minor=totals["round_off_minor"],
                tax_breakdown=totals["tax_breakdown"],
                tax_total_minor=totals["tax_total_minor"],
                grand_total_minor=totals["grand_total_minor"],
                paid_minor=0,
                refunded_minor=0,
                customer_name="Aarav" if is_latest else None,
                receipt_snapshot={
                    "bill_number": bn,
                    "order_id": str(o.id),
                    "order_number": o.order_number,
                    "table_number": o.table_number,
                    "customer_name": "Aarav" if is_latest else None,
                    "cashier_email": "manager@palate-audit.test",
                    "timezone": "Asia/Kolkata",
                    "currency": "INR",
                    "restaurant": {
                        "name": rest_a.name,
                        "legal_name": "Palate Test Bistro Hospitality Pvt Ltd",
                        "slug": rest_a.slug,
                        "address": rest_a.address,
                        "city": rest_a.city,
                        "state": "Karnataka",
                        "pin_code": "560025",
                        "phone": rest_a.phone,
                        "website": rest_a.website,
                        "tagline": "Modern Coastal & Tandoor Kitchen",
                        "gstin": "29ABCDE1234F1Z5",
                        "has_logo": False,
                        "receipt_header": "Tax Invoice",
                        "receipt_footer": "Thank you for dining at Palate Test Bistro!",
                        "receipt_terms": "Subject to Bengaluru jurisdiction.",
                        "receipt_return_message": "Visit us again soon!",
                        "show_receipt_qr": True,
                    },
                    "items": bill_items_snap,
                    "subtotal_minor": totals["subtotal_minor"],
                    "discount_type": totals["discount_type"],
                    "discount_bps": totals["discount_bps"],
                    "discount_minor": totals["discount_minor"],
                    "discount_reason": "Audit 10% off" if days_ago == 2 else None,
                    "service_charge_minor": totals["service_charge_minor"],
                    "round_off_minor": totals["round_off_minor"],
                    "tax_inclusive": False,
                    "tax_breakdown": totals["tax_breakdown"],
                    "tax_total_minor": totals["tax_total_minor"],
                    "grand_total_minor": totals["grand_total_minor"],
                    "finalized_at": created.isoformat(),
                },
                created_by="manager@palate-audit.test",
                finalized_at=None if is_draft else created,
                finalized_by=None if is_draft else "manager@palate-audit.test",
                created_at=created,
                updated_at=created,
            )
            session.add(b)
            session.flush()
            if is_latest:
                guest_order_id = o.id
                finalized_bill_id = b.id
            if is_draft:
                draft_bill_id = b.id

        # QR visits on t1/t2/t3 (leave t4_empty at 0!)
        if days_ago % 2 == 0:
            session.add(QrVisitEvent(restaurant_id=rest_a.id, table_id=table.id, table_public_code=table.public_code, menu_id=menu_a.id, event_type="qr_landing", anonymous_session_id=f"qr-{days_ago}", occurred_at=created))
            session.add(QrVisitEvent(restaurant_id=rest_a.id, table_id=table.id, table_public_code=table.public_code, menu_id=menu_a.id, event_type="menu_view", anonymous_session_id=f"qr-{days_ago}", occurred_at=created))

    # --- Restaurant B (Portfolio Test) ---
    for days_ago in (1, 5, 10, 18):
        created = ref_now - timedelta(days=days_ago, hours=3)
        ob = Order(
            id=uuid.uuid4(),
            restaurant_id=rest_b.id,
            menu_id=menu_b.id,
            table_id=tb1.id,
            table_number="Table B1",
            table_key="table b1",
            order_number=f"ORB-{days_ago:03d}",
            status="closed",
            currency="INR",
            total_minor=50000,
            created_at=created,
            updated_at=created,
            closed_at=created + timedelta(minutes=30),
        )
        session.add(ob)
        session.flush()
        bb = Bill(
            id=uuid.uuid4(),
            restaurant_id=rest_b.id,
            order_id=ob.id,
            bill_number=f"PPT-{days_ago:04d}",
            status="finalized",
            currency="INR",
            subtotal_minor=50000,
            discount_minor=0,
            service_charge_minor=0,
            round_off_minor=0,
            tax_breakdown=[{"name": "CGST", "bps": 250, "amount_minor": 1250}, {"name": "SGST", "bps": 250, "amount_minor": 1250}],
            tax_total_minor=2500,
            grand_total_minor=52500,
            paid_minor=0,
            refunded_minor=0,
            receipt_snapshot={"order_number": ob.order_number, "table_number": "Table B1", "currency": "INR", "items": [], "restaurant": {"name": rest_b.name, "legal_name": rest_b.name}},
            created_at=created,
            updated_at=created,
            finalized_at=created,
        )
        session.add(bb)
        other_rest_bill_id = bb.id

    # --- Ask Palate synthetic telemetry for Rest A ---
    conv = ConversationSession(
        id=uuid.uuid4(),
        session_token="ask-audit-session-001",
        restaurant_id=rest_a.id,
        menu_id=menu_a.id,
        published_revision_id=rev_a.id,
        published_revision_number=1,
        table_id=t1.id,
        table_number="Table 1",
        messages=[],
        preferences={},
        last_recommendations=[{"item_id": "d-star", "name": "Malabar Pepper Chicken", "unit_price_minor": 40000}],
        status="active",
        expires_at=ref_now + timedelta(hours=12),
    )
    session.add(conv)
    session.flush()
    session.add_all([
        AiInteractionEvent(
            restaurant_id=rest_a.id, menu_id=menu_a.id, session_id=conv.id,
            event_type="conversation_turn", intent_category="recommend",
            scrubbed_query="veg dinner under [redacted] email [email]",
            recommended_item_ids=["d-star", "d-plow"],
            dietary_preferences=["vegetarian"], taste_preferences=["spicy"],
            model_name="gemini-2.5-flash", prompt_tokens=1200, completion_tokens=400,
            embedding_calls=2, estimated_cost_micros=1400, latency_ms=390,
            created_at=ref_now - timedelta(days=1),
        ),
        AiInteractionEvent(
            restaurant_id=rest_a.id, menu_id=menu_a.id, session_id=conv.id,
            event_type="recommendation_click", accepted_item_id="d-star",
            created_at=ref_now - timedelta(days=1),
        ),
        AiInteractionEvent(
            restaurant_id=rest_a.id, menu_id=menu_a.id, session_id=conv.id,
            event_type="shortlist_add", accepted_item_id="d-star",
            created_at=ref_now - timedelta(days=1),
        ),
        AiInteractionEvent(
            restaurant_id=rest_a.id, menu_id=menu_a.id, session_id=conv.id, order_id=guest_order_id,
            event_type="order_conversion", accepted_item_id="d-star", recommended_item_ids=["d-star"],
            created_at=ref_now - timedelta(hours=1),
        ),
        AiInteractionEvent(
            restaurant_id=rest_a.id, menu_id=menu_a.id, session_id=conv.id,
            event_type="unfulfilled_request", scrubbed_query="jain pizza",
            unfulfilled_reason="No matching published dish",
            created_at=ref_now - timedelta(days=2),
        ),
    ])

    session.flush()
    return {
        "owner_id": owner_id,
        "manager_id": manager_id,
        "staff_id": staff_id,
        "chef_id": chef_id,
        "outsider_id": outsider_id,
        "rest_a_id": rest_a.id,
        "rest_a_slug": rest_a.slug,
        "rest_b_id": rest_b.id,
        "rest_c_id": rest_c.id,
        "guest_order_id": guest_order_id,
        "guest_order_token": guest_raw_token,
        "ask_session_token": conv.session_token,
        "draft_bill_id": draft_bill_id,
        "finalized_bill_id": finalized_bill_id,
        "other_rest_bill_id": other_rest_bill_id,
        "empty_table_id": t4_empty.id,
    }


def main() -> None:
    db_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
    if not db_url:
        print("Set TEST_DATABASE_URL or DATABASE_URL (local/test PostgreSQL only).", file=sys.stderr)
        sys.exit(1)
    _assert_not_hosted_supabase(db_url)
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(db_url)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as session:
        ids = seed_acceptance_dataset(session)
        session.commit()
    print("Seeded acceptance dataset:", {k: str(v) for k, v in ids.items() if "token" not in k})


if __name__ == "__main__":
    main()
