import json
import random
from datetime import date, timedelta

random.seed(42)  # same "random" data every run, so tests are repeatable
TODAY = date(2026, 12, 25)

SERVICES = ["Priority Mail", "USPS Ground Advantage", "Priority Mail Express", "Registered Mail"]
CATEGORIES = ["general"] * 6 + ["fragile", "perishable", "collectible", "currency"]
CONTENTS = {
    "general": ["T-shirt", "Phone case", "Throw pillow", "Notebook set"],
    "fragile": ["Ceramic mug", "Glass vase", "Picture frame"],
    "perishable": ["Frozen cookies", "Fresh flowers"],
    "collectible": ["Vintage trading card", "Signed vinyl record"],
    "currency": ["Gift cash in card"],
}
NOTES = {
    "delivered": ["", "Customer said thanks!", ""],
    "in_transit": ["Tracking still moving", ""],
    "lost": ["Tracking hasn't updated in 3 weeks", "Customer says it never arrived",
             "Stuck at a sorting facility since early this month"],
    "damaged": ["Box showed up soaked and the mug inside was in pieces",
                "Customer sent photos, corner of the box crushed",
                "Item arrived cracked"],
    "missing_contents": ["Box arrived taped back up and half empty",
                         "Customer got the box but one item was missing"],
}
STATUSES = ["delivered"] * 6 + ["in_transit", "lost", "damaged", "missing_contents"]

def make_shipment(i):
    status = random.choice(STATUSES)
    category = random.choice(CATEGORIES)
    mailing_date = TODAY - timedelta(days=random.randint(1, 75))  # some past the 60-day limit
    value = round(random.uniform(15, 400), 2)
    insured = random.random() < 0.6
    last_scan = mailing_date + timedelta(days=random.randint(1, 10))

    return {
        "shipment_id": f"SHP-{1000 + i}",
        "tracking_number": f"9400{random.randint(10**17, 10**18 - 1)}",
        "seller_id": random.choice(["seller_a", "seller_b"]),
        "carrier": "USPS",
        "service": random.choice(SERVICES),
        "mailing_date": mailing_date.isoformat(),
        "status": status,
        "last_scan_date": min(last_scan, TODAY).isoformat(),
        "contents": random.choice(CONTENTS[category]),
        "category": category,
        "declared_value": value,
        "insured": insured,
        "insurance_amount": value if insured else 0,
        "documents": {
            "mailing_receipt": random.random() < 0.8,
            "proof_of_value": random.random() < 0.7,
            "packaging_kept": random.random() < 0.6,
            "photos": random.random() < 0.5,
        },
        "seller_note": random.choice(NOTES[status]),
        "existing_claim": status != "delivered" and random.random() < 0.15,
    }

if __name__ == "__main__":
    shipments = [make_shipment(i) for i in range(100)]
    for s in shipments:   # separate loop, so the random values above stay the same
        s["destination_type"] = "military" if random.random() < 0.05 else "domestic"
# A few delivered shipments whose notes describe a problem, for find_missed_claims to catch.
# No random calls here, so every other shipment stays exactly the same.
MISSED_NOTES = [
    "customer says it never arrived even though tracking says delivered, checked with neighbors too",
    "buyer emailed: box showed up but the necklace wasn't inside",
    "tracking says delivered but customer never got it, it's been 2 weeks",
]
delivered_b = [s for s in shipments if s["status"] == "delivered" and s["seller_id"] == "seller_b"]
for s, note in zip(delivered_b, MISSED_NOTES):
    s["seller_note"] = note
with open("data/shipments.json", "w") as f:
    json.dump(shipments, f, indent=2)

    by_status = {}
    for s in shipments:
        by_status[s["status"]] = by_status.get(s["status"], 0) + 1
    print("wrote 100 shipments:", by_status)