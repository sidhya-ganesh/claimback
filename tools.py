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

    blocking, missing = [], []
    days_since = (TODAY - date.fromisoformat(s["mailing_date"])).days
    days_left = 60 - days_since

    if s["status"] not in CLAIMABLE:
        blocking.append({"reason": f"Status is '{s['status']}', not a claimable problem.", "rule": None})
    if s["existing_claim"]:
        blocking.append({"reason": "A claim already exists for this shipment.", "rule": None})
    if days_left < 0:
        blocking.append({"reason": f"Mailed {days_since} days ago; the 60-day filing limit has passed.", "rule": "1.4"})
    if s["status"] == "lost":
        minimum = 7 if s["service"] == "Priority Mail Express" else 15
        if days_since < minimum:
            blocking.append({"reason": f"Lost-package claims can't be filed until {minimum} days after mailing "
                                       f"({minimum - days_since} days from now).", "rule": "1.4"})
    if not s["insured"] and s["service"] != "Priority Mail Express":
        blocking.append({"reason": "Shipment wasn't insured.", "rule": "4.3"})
    if s["category"] == "perishable" and s["status"] == "damaged":
        blocking.append({"reason": "Spoiled or melted perishables aren't covered.", "rule": "4.3"})

    docs = s["documents"]
    if not docs["proof_of_value"]:
        missing.append({"document": "proof of value (receipt or invoice)", "rule": "3.2"})
    if not docs["mailing_receipt"]:
        missing.append({"document": "mailing receipt or label record", "rule": "3.1"})
    if s["status"] in {"damaged", "missing_contents"} and not docs["packaging_kept"]:
        missing.append({"document": "the original box and packaging", "rule": "2.0"})

    max_payout = s["insurance_amount"] if s["insured"] else 100.0   # Priority Mail Express includes $100
    if s["category"] == "currency":
        max_payout = min(max_payout, 15.0)
    max_payout = round(min(max_payout, s["declared_value"]), 2)

    if blocking:
        verdict, next_step = "REFUSE", "Do not file. Explain each blocking reason. Do not ask for documents."
        missing, max_payout = [], 0.0     # documents don't matter if it can never be claimed
    elif missing:
        verdict, next_step = "ASK_SELLER", f"Ask the seller for the missing documents before the deadline ({days_left} days left)."
    else:
        verdict, next_step = "FILE", "Eligible. A claim can be drafted for the seller to approve."

    return {
        "found": True,
        "shipment_id": s["shipment_id"],
        "verdict": verdict,
        "next_step": next_step,
        "blocking_reasons": blocking,
        "missing_documents": missing,
        "days_left_to_file": max(days_left, 0),
        "max_payout": max_payout,
    }

def check_all_problem_shipments(seller_id):
    results = [check_eligibility(item["shipment_id"], seller_id)
               for item in list_problem_shipments(seller_id)["shipments"]]
    order = {"ASK_SELLER": 0, "FILE": 1, "REFUSE": 2}
    results.sort(key=lambda r: (order[r["verdict"]], r["days_left_to_file"]))
    return {"count": len(results), "results": results}

def search_rules(query):
    return {"results": [r["text"] for r in retrieve(query)]}


if __name__ == "__main__":
    for r in check_all_problem_shipments("seller_b")["results"]:
        print(f"{r['shipment_id']}  {r['verdict']:<11} {r['next_step']}")