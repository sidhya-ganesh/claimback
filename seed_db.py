"""Copy data/shipments.json into the database. Safe to rerun."""
import json
from datetime import date
from decimal import Decimal

from db import SessionLocal, Seller, Shipment


def parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None                                    # bad dates stay empty, like the tools expect


with open("data/shipments.json") as f:
    rows = json.load(f)

with SessionLocal() as session:
    for seller_id in sorted({r["seller_id"] for r in rows}):
        session.merge(Seller(id=seller_id))
    for r in rows:
        session.merge(Shipment(
            shipment_id=r["shipment_id"], seller_id=r["seller_id"],
            tracking_number=r.get("tracking_number"), carrier=r.get("carrier", "USPS"),
            service=r["service"], mailing_date=parse_date(r.get("mailing_date")),
            status=r["status"], last_scan_date=parse_date(r.get("last_scan_date")),
            contents=r.get("contents"), category=r.get("category"),
            declared_value=Decimal(str(r["declared_value"])), insured=r["insured"],
            insurance_amount=Decimal(str(r.get("insurance_amount") or 0)),
            destination_type=r.get("destination_type", "domestic"),
            surface_only=r.get("surface_only", False), documents=r["documents"],
            seller_note=r.get("seller_note"), existing_claim=r["existing_claim"]))
    session.commit()
print(f"seeded {len(rows)} shipments")