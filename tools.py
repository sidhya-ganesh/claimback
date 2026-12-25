import json
from datetime import date
from rag import retrieve

TODAY = date(2026, 12, 25)
CLAIMABLE = {"lost", "damaged", "missing_contents"}

with open("data/shipments.json") as f:
    SHIPMENTS = {s["shipment_id"]: s for s in json.load(f)}


def _get(shipment_id, seller_id):
    s = SHIPMENTS.get(shipment_id.strip())
    if s is None or s["seller_id"] != seller_id:   # never reveal another seller's shipment
        return None
    return s


def lookup_shipment(shipment_id, seller_id):
    s = _get(shipment_id, seller_id)
    if s is None:
        return {"found": False, "message": f"No shipment '{shipment_id}' found for this seller."}
    return {"found": True, "shipment": s}


def list_problem_shipments(seller_id):
    problems = [
        {"shipment_id": s["shipment_id"], "status": s["status"], "contents": s["contents"]}
        for s in SHIPMENTS.values()
        if s["seller_id"] == seller_id and s["status"] in CLAIMABLE and not s["existing_claim"]
    ]
    return {"count": len(problems), "shipments": problems}


def check_eligibility(shipment_id, seller_id):
    s = _get(shipment_id, seller_id)
    if s is None:
        return {"found": False, "message": f"No shipment '{shipment_id}' found for this seller."}

    reasons, missing, rules = [], [], []
    days_since = (TODAY - date.fromisoformat(s["mailing_date"])).days
    days_left = 60 - days_since

    if s["status"] not in CLAIMABLE:
        reasons.append(f"Status is '{s['status']}', which isn't a claimable problem.")
    if s["existing_claim"]:
        reasons.append("A claim already exists for this shipment.")
    if days_left < 0:
        reasons.append(f"Mailed {days_since} days ago; the 60-day filing limit has passed.")
        rules.append("1.4")
    if s["status"] == "lost":
        minimum = 7 if s["service"] == "Priority Mail Express" else 15
        if days_since < minimum:
            reasons.append(f"Lost-package claims can't be filed until {minimum} days after mailing.")
            rules.append("1.4")
    if not s["insured"] and s["service"] != "Priority Mail Express":
        reasons.append("Shipment wasn't insured.")
        rules.append("4.3")
    if s["category"] == "perishable" and s["status"] == "damaged":
        reasons.append("Spoiled or melted perishables aren't covered.")
        rules.append("4.3")

    docs = s["documents"]
    if not docs["proof_of_value"]:
        missing.append("proof of value (receipt or invoice)")
        rules.append("3.2")
    if not docs["mailing_receipt"]:
        missing.append("mailing receipt or label record")
        rules.append("3.1")
    if s["status"] in {"damaged", "missing_contents"} and not docs["packaging_kept"]:
        missing.append("the original box and packaging")
        rules.append("2.0")

    max_payout = s["insurance_amount"] if s["insured"] else 100.0  # PME includes $100
    if s["category"] == "currency":
        max_payout = min(max_payout, 15.0)
        rules.append("4.1")

    return {
        "found": True,
        "eligible": not reasons and not missing,
        "blocking_reasons": reasons,
        "missing_documents": missing,
        "days_left_to_file": max(days_left, 0),
        "max_payout": round(min(max_payout, s["declared_value"]), 2),
        "rules": sorted(set(rules)),
    }


def search_rules(query):
    return {"results": [r["text"] for r in retrieve(query)]}


if __name__ == "__main__":
    for item in list_problem_shipments("seller_b")["shipments"]:
        r = check_eligibility(item["shipment_id"], "seller_b")
        verdict = "FILE" if r["eligible"] else ("ASK SELLER" if not r["blocking_reasons"] else "REFUSE")
        print(f"{item['shipment_id']}  {item['status']:<17} {verdict:<11} "
              f"blocked={r['blocking_reasons']} missing={r['missing_documents']}")
    print(lookup_shipment("SHP-1015", "seller_b"))   # should be "not found"