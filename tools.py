import os
import json
from datetime import date
from dotenv import load_dotenv
from rag import retrieve

load_dotenv()   # today() reads CLAIMBACK_TODAY; don't rely on another module to load .env

CLAIMABLE = {"lost", "damaged", "missing_contents"}

with open("data/shipments.json") as f:
    SHIPMENTS = {s["shipment_id"]: s for s in json.load(f)}


def today():
    """The current date, read at each check. Set CLAIMBACK_TODAY=YYYY-MM-DD to pin it for demo data."""
    override = os.getenv("CLAIMBACK_TODAY")
    if not override:
        return date.today()
    try:
        return date.fromisoformat(override)
    except ValueError:
        raise ValueError(f"CLAIMBACK_TODAY must be YYYY-MM-DD, got '{override}'.") from None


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


def _filing_window(s):
    """(earliest, latest) days after mailing that a claim can be filed. Rule 1.4."""
    if s["status"] != "lost":                      # damaged or missing contents: same limit everywhere
        return 0, 60
    express = s["service"] == "Priority Mail Express"
    if s.get("destination") == "military":         # APO/FPO/DPO
        if express:
            return 21, 180
        return (75 if s.get("surface_only") else 45), 365
    return (7 if express else 15), 60


def check_eligibility(shipment_id, seller_id):
    s = _get(shipment_id, seller_id)
    if s is None:
        return {"found": False, "message": f"No shipment '{shipment_id}' found for this seller."}

    try:
        mailed = date.fromisoformat(s.get("mailing_date"))
    except (TypeError, ValueError):                # absent, empty, or not a real date
        return {"found": True, "shipment_id": s["shipment_id"],
                "error": "mailing_date is missing or invalid, so eligibility and the filing deadline "
                         "can't be determined. The seller needs to add it to the shipment record."}

    blocking, missing = [], []
    days_since = (today() - mailed).days
    if days_since < 0:
        return {"found": True, "shipment_id": s["shipment_id"],
                "error": "mailing_date is in the future, so eligibility and the filing deadline "
                         "can't be determined. The seller needs to correct it in the shipment record."}
    earliest, latest = _filing_window(s)
    days_left = latest - days_since
    # a lost package with no destination may still be inside the longer military window
    unknown_destination = (s["status"] == "lost" and s.get("destination") not in {"domestic", "military"}
                           and days_since <= _filing_window({**s, "destination": "military"})[1])

    if s["status"] not in CLAIMABLE:
        blocking.append({"reason": f"Status is '{s['status']}', not a claimable problem.", "rule": None})
    if s["existing_claim"]:
        blocking.append({"reason": "A claim already exists for this shipment.", "rule": None})
    if days_left < 0:
        blocking.append({"reason": f"Mailed {days_since} days ago; the {latest}-day filing limit has passed.", "rule": "1.4"})
    wait_days = max(earliest - days_since, 0)      # not blocking: it becomes claimable later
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
        if unknown_destination and all(b["rule"] == "1.4" for b in blocking):
            next_step = ("Do not file yet. Say the domestic deadline has passed, but it may still be possible to file "
                         "if this went to a military address. Ask the seller to add the destination to the shipment "
                         "record. Never say this is final or that nothing can be done.")
        missing, max_payout = [], 0.0
    elif wait_days:
        verdict = "WAIT"
        next_step = (f"Too early to file a lost-package claim [1.4]. It can be filed in {wait_days} days. "
                     + ("Gather the missing documents meanwhile." if missing else "Nothing else is missing."))
    elif missing:
        verdict, next_step = "ASK_SELLER", f"Ask the seller for the missing documents before the deadline ({days_left} days left)."
    else:
        verdict, next_step = "FILE", "Eligible. A claim can be drafted for the seller to approve."

    result = {
        "found": True,
        "shipment_id": s["shipment_id"],
        "verdict": verdict,
        "next_step": next_step,
        "blocking_reasons": blocking,
        "missing_documents": missing,
        "days_left_to_file": max(days_left, 0),
        "wait_days": wait_days,
        "max_payout": max_payout,
    }
    # the destination only changes the answer for lost packages that nothing else rules out
    other_blocks = any(b["rule"] != "1.4" for b in blocking)
    if unknown_destination and not other_blocks:
        result["note"] = ("I used the domestic filing dates because the shipment record doesn't give a destination type. "
                          "Lost packages sent to a military address (APO/FPO/DPO) have a later start date and a "
                          "longer deadline [1.4]. If this was one, add that to the shipment record and check again.")
    return result

def check_all_problem_shipments(seller_id):
    results = [check_eligibility(item["shipment_id"], seller_id)
               for item in list_problem_shipments(seller_id)["shipments"]]
    order = {"ASK_SELLER": 0, "FILE": 1, "WAIT": 2, "REFUSE": 3}
    # errors have no verdict or deadline; list them first because the seller has to act
    results.sort(key=lambda r: (-1, 0) if "error" in r else (order[r["verdict"]], r["days_left_to_file"]))
    return {"count": len(results), "results": results}

def search_rules(query):
    return {"results": [r["text"] for r in retrieve(query)]}

CLAIMS_FILE = "data/claims.json"


def _load_claims():
    if not os.path.exists(CLAIMS_FILE):
        return {}
    with open(CLAIMS_FILE) as f:
        return json.load(f)


def _save_claims(claims):
    with open(CLAIMS_FILE, "w") as f:
        json.dump(claims, f, indent=2)


def draft_claim(shipment_id, seller_id):
    check = check_eligibility(shipment_id, seller_id)
    if not check.get("found"):
        return check
    if "error" in check:
        return {"drafted": False, "message": f"{shipment_id} can't be drafted: {check['error']}"}
    if check["verdict"] != "FILE":
        result = {"drafted": False, "shipment_id": check["shipment_id"],
                  "message": f"{shipment_id} isn't eligible to file ({check['verdict']})."}
        if "note" in check:
            result["note"] = check["note"]
        return result

    shipment_id = check["shipment_id"]             # the stored ID, without stray spaces
    claims = _load_claims()
    if shipment_id in claims:                      # never draft twice
        return {"drafted": False, "message": "A draft already exists.", "claim": claims[shipment_id]}

    s = SHIPMENTS[shipment_id]
    claim = {
        "shipment_id": shipment_id,
        "seller_id": seller_id,
        "tracking_number": s["tracking_number"],
        "type": s["status"],
        "mailing_date": s["mailing_date"],
        "amount": check["max_payout"],
        "status": "pending_approval",            # only a person can change this
        "created": today().isoformat(),
    }
    if "note" in check:
        claim["note"] = check["note"]            # saved, so whoever approves the draft sees it
    claims[shipment_id] = claim
    _save_claims(claims)
    return {"drafted": True, "claim": claim}


def approve_claim(shipment_id, seller_id):
    """Called by a person (CLI now, a button later). Never exposed to the agent."""
    claims = _load_claims()
    c = claims.get(shipment_id)
    if c is None or c["seller_id"] != seller_id:
        return {"approved": False, "message": "No draft found."}
    c["status"] = "approved"
    _save_claims(claims)
    return {"approved": True, "claim": c}

if __name__ == "__main__":
    for r in check_all_problem_shipments("seller_b")["results"]:
        print(f"{r['shipment_id']}  {r.get('verdict', 'ERROR'):<11} {r.get('next_step') or r['error']}")