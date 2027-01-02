import csv
import io
import os
import json
from datetime import date, timedelta
from dotenv import load_dotenv
from rag import retrieve

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "classifier"))

STATUS_TO_NOTE = {"lost": "lost", "damaged": "damaged", "missing_contents": "missing_contents"}
READABLE = {"lost": "a lost package", "damaged": "a damaged item", "missing_contents": "missing items",
            "perishable_spoiled": "spoiled food, plants or animals", "not_a_claim": "no real problem"}
NOTE_TRUST = 0.95          # only flag a missed claim when the classifier is this sure


def classify_note(text, use_llm=True):
    """Wrapper so tests can replace it, and the app still runs if the model isn't downloaded."""
    try:
        from predict import classify_note as _classify
        return _classify(text, use_llm)
    except Exception as e:
        return {"label": None, "confidence": 0.0, "source": None, "error": type(e).__name__}


def _note_label(s, use_llm=True):
    """The label saved on the shipment at upload, or the classifier's answer for older rows."""
    if s.get("note_label"):
        return {"label": s["note_label"], "confidence": s.get("note_confidence") or 0.0,
                "source": s.get("note_source")}
    return classify_note((s.get("seller_note") or "").strip(), use_llm)


def _note_check(s):
    """What the seller's note says, and a warning if it disagrees with the record."""
    note = (s.get("seller_note") or "").strip()
    if not note:
        return None
    c = _note_label(s)
    if not c.get("label"):
        return None
    check = {"note_says": c["label"], "confidence": c["confidence"], "source": c["source"], "warning": None}
    expected = STATUS_TO_NOTE.get(s["status"])
    if c["label"] == "perishable_spoiled" and s["category"] != "perishable":
        check["warning"] = ("The seller's note describes spoiled food, plants or animals, but the shipment "
                            "isn't marked perishable. Ask the seller to check the record, since spoiled "
                            "perishables aren't covered [4.3].")
    elif expected and c["label"] == "not_a_claim":
        check["warning"] = (f"The seller's note suggests there may be no real problem, but the status says "
                            f"{s['status']}. Ask the seller to confirm before filing.")
    elif expected and c["label"] not in (expected, "perishable_spoiled"):
        check["warning"] = (f"The seller's note sounds like {READABLE[c['label']]}, but the status says "
                            f"{s['status']}. Ask the seller which is right, since the rules and required "
                            f"documents differ.")
    return check

load_dotenv()   # today() reads CLAIMBACK_TODAY; don't rely on another module to load .env

CLAIMABLE = {"lost", "damaged", "missing_contents"}
DECIDED = {"approved", "rejected"}                 # claim statuses the seller has already settled

USE_DB = os.getenv("CLAIMBACK_STORAGE") == "db"     # tests and old demos use the JSON files


def _shipment_to_dict(row):
    """A database row in the same shape as shipments.json, so the rest of the code doesn't change."""
    return {
        "shipment_id": row.shipment_id, "seller_id": row.seller_id,
        "tracking_number": row.tracking_number, "carrier": row.carrier, "service": row.service,
        "mailing_date": row.mailing_date.isoformat() if row.mailing_date else None,
        "status": row.status,
        "last_scan_date": row.last_scan_date.isoformat() if row.last_scan_date else None,
        "contents": row.contents, "category": row.category,
        "declared_value": float(row.declared_value), "insured": row.insured,
        "insurance_amount": float(row.insurance_amount or 0),
        "destination_type": row.destination_type, "surface_only": row.surface_only,
        "documents": row.documents or {}, "seller_note": row.seller_note,
        "existing_claim": row.existing_claim,
        "note_label": row.note_label, "note_confidence": row.note_confidence, "note_source": row.note_source,
    }


def _load_shipments():
    if USE_DB:
        from db import SessionLocal, Shipment
        with SessionLocal() as session:
            return {r.shipment_id: _shipment_to_dict(r) for r in session.query(Shipment)}
    with open("data/shipments.json") as f:
        return {s["shipment_id"]: s for s in json.load(f)}


SHIPMENTS = _load_shipments()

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
    # the verdict comes with the details, so the model never works out eligibility on its own
    return {"found": True, "shipment": s, "eligibility": check_eligibility(shipment_id, seller_id)}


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
    if s.get("destination_type", "domestic") == "military":   # APO/FPO/DPO; missing means domestic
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

    if s["status"] not in CLAIMABLE:
        blocking.append({"reason": f"Status is '{s['status']}', not a claimable problem.", "rule": None})
    if s["existing_claim"]:                        # filed outside ClaimBack, per the seller's records
        blocking.append({"reason": "A claim already exists for this shipment.", "rule": None})
    claim = _load_claims().get(s["shipment_id"])   # claims made in ClaimBack; works in json and db mode
    if claim and claim["status"] in DECIDED:       # a pending draft doesn't block: approval needs FILE
        blocking.append({"reason": f"You already {claim['status']} a claim for this shipment.",
                         "rule": None})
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
        missing, max_payout = [], 0.0
    elif wait_days:
        verdict = "WAIT"
        next_step = (f"Too early to file a lost-package claim [1.4]. It can be filed in {wait_days} days. "
                     + ("Gather the missing documents meanwhile." if missing else "Nothing else is missing."))
    elif missing:
        verdict, next_step = "ASK_SELLER", f"Ask the seller for the missing documents before the deadline ({days_left} days left)."
    else:
        verdict, next_step = "FILE", "Eligible. A claim can be drafted for the seller to approve."

    note = _note_check(s)
    if note and note["warning"]:
        next_step += " Also tell the seller: " + note["warning"]

    return {
        "found": True,
        "shipment_id": s["shipment_id"],
        "verdict": verdict,
        "next_step": next_step,
        "note_check": note,
        "blocking_reasons": blocking,
        "missing_documents": missing,
        "days_left_to_file": max(days_left, 0),
        "wait_days": wait_days,
        "max_payout": max_payout,
    }

def check_all_problem_shipments(seller_id):
    results = [check_eligibility(item["shipment_id"], seller_id)
               for item in list_problem_shipments(seller_id)["shipments"]]
    order = {"ASK_SELLER": 0, "FILE": 1, "WAIT": 2, "REFUSE": 3}
    # errors have no verdict or deadline; list them first because the seller has to act
    results.sort(key=lambda r: (-1, 0) if "error" in r else (order[r["verdict"]], r["days_left_to_file"]))
    return {"count": len(results), "results": results,
        "possible_missed_claims": find_missed_claims(seller_id)["shipments"]}

def find_missed_claims(seller_id):
    """Shipments whose status isn't a problem, but whose note confidently describes one."""
    found = []
    for s in SHIPMENTS.values():
        if s["seller_id"] != seller_id or s["status"] in CLAIMABLE:
            continue
        note = (s.get("seller_note") or "").strip()
        if not note:
            continue
        c = _note_label(s, use_llm=False)          # never the LLM, so a full scan can't hit rate limits
        if c.get("label") in STATUS_TO_NOTE.values() and c["confidence"] >= NOTE_TRUST:
            found.append({"shipment_id": s["shipment_id"], "status": s["status"],
                          "note_says": c["label"], "confidence": c["confidence"]})
    return {"count": len(found), "shipments": found}


def search_rules(query):
    return {"results": [r["text"] for r in retrieve(query)]}

CLAIMS_FILE = "data/claims.json"


def _claim_to_dict(c):
    s = SHIPMENTS.get(c.shipment_id, {})
    return {"shipment_id": c.shipment_id, "seller_id": c.seller_id,
            "tracking_number": s.get("tracking_number"), "type": c.reason,
            "mailing_date": s.get("mailing_date"), "amount": float(c.amount),
            "status": c.status,
            "created": c.created_at.date().isoformat() if c.created_at else None}


def _load_claims():
    if USE_DB:
        from db import SessionLocal, Claim
        with SessionLocal() as session:
            return {c.shipment_id: _claim_to_dict(c) for c in session.query(Claim)}
    if not os.path.exists(CLAIMS_FILE):
        return {}
    with open(CLAIMS_FILE) as f:
        return json.load(f)


def _save_claims(claims):
    if USE_DB:
        from datetime import datetime, timezone
        from decimal import Decimal
        from db import SessionLocal, Claim
        with SessionLocal() as session:
            existing = {c.shipment_id: c for c in session.query(Claim)}
            for sid, c in claims.items():
                row = existing.get(sid)
                if row is None:
                    row = Claim(shipment_id=sid, seller_id=c["seller_id"], reason=c["type"],
                                amount=Decimal(str(c["amount"])), status=c["status"])
                    session.add(row)
                else:
                    row.status = c["status"]
                    row.amount = Decimal(str(c["amount"]))
                if row.status == "approved" and row.approved_at is None:
                    row.approved_at = datetime.now(timezone.utc)
            session.commit()
        return
    with open(CLAIMS_FILE, "w") as f:
        json.dump(claims, f, indent=2)


def draft_claim(shipment_id, seller_id):
    check = check_eligibility(shipment_id, seller_id)
    if not check.get("found"):
        return check
    if "error" in check:
        return {"drafted": False, "message": f"{shipment_id} can't be drafted: {check['error']}"}
    if check["verdict"] != "FILE":
        return {"drafted": False, "message": f"{shipment_id} isn't eligible to file ({check['verdict']})."}

    shipment_id = check["shipment_id"]             # the stored ID, without stray spaces
    claims = _load_claims()
    if shipment_id in claims:                      # never draft twice
        return {"drafted": False, "message": "A draft already exists.", "claim": claims[shipment_id],
                "days_left_to_file": check["days_left_to_file"]}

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
    claims[shipment_id] = claim
    _save_claims(claims)
    return {"drafted": True, "claim": claim, "days_left_to_file": check["days_left_to_file"]}


def draft_all_fileable(seller_id):
    """Drafts every shipment that can be filed now. draft_claim does the checks and saving."""
    drafted, already_drafted = [], []
    for r in check_all_problem_shipments(seller_id)["results"]:
        if r.get("verdict") != "FILE":
            continue
        result = draft_claim(r["shipment_id"], seller_id)
        if "claim" in result:
            # days left goes with the reply, not the saved draft, since it changes every day
            claim = {**result["claim"], "days_left_to_file": r["days_left_to_file"]}
            (drafted if result["drafted"] else already_drafted).append(claim)
    return {"drafted": drafted, "already_drafted": already_drafted}


def approve_claim(shipment_id, seller_id):
    """Called by a person (CLI now, a button later). Never exposed to the agent."""
    claims = _load_claims()
    c = claims.get(shipment_id)
    if c is None or c["seller_id"] != seller_id:
        return {"approved": False, "message": "No draft found."}
    check = check_eligibility(shipment_id, seller_id)   # things may have changed since it was drafted
    if check.get("verdict") != "FILE":
        reasons = [b["reason"] for b in check.get("blocking_reasons", [])]
        reasons += [f"Missing {m['document']}." for m in check.get("missing_documents", [])]
        why = " ".join(reasons) or check.get("error") or check.get("message") or check["next_step"]
        return {"approved": False, "message": f"{shipment_id} can't be approved: {why}"}
    c["status"] = "approved"
    _save_claims(claims)
    return {"approved": True, "claim": c}

def reject_claim(shipment_id, seller_id):
    """The seller decides not to file a drafted claim. Only pending drafts can be rejected."""
    shipment_id = shipment_id.strip()
    claims = _load_claims()
    c = claims.get(shipment_id)
    if not c or c["seller_id"] != seller_id:
        return {"rejected": False, "message": "No draft found."}
    if c["status"] != "pending_approval":
        return {"rejected": False, "message": f"Only pending drafts can be rejected (this one is {c['status']})."}
    c["status"] = "rejected"
    _save_claims(claims)
    return {"rejected": True, "claim": c}

if __name__ == "__main__":
    for r in check_all_problem_shipments("seller_b")["results"]:
        print(f"{r['shipment_id']}  {r.get('verdict', 'ERROR'):<11} {r.get('next_step') or r['error']}")


# ---------- New accounts: sample data ----------
SAMPLE_SELLER = "seller_b"           # the demo shipments a new account can copy
SAMPLE_DATE = date(2026, 12, 25)     # the day the demo data was made for


def seller_tag(seller_id):
    """Short tag added to copied or uploaded shipment IDs, since an ID must be unique across all sellers."""
    return seller_id.rsplit("_", 1)[-1][:6]


def _sample_rows():
    with open("data/shipments.json") as f:
        return [s for s in json.load(f) if s["seller_id"] == SAMPLE_SELLER]


def _shift(value, days):
    try:
        return (date.fromisoformat(value) + timedelta(days=days)).isoformat() if value else value
    except ValueError:
        return value                                # bad dates stay as they are, like in the seed data


def _save_shipments(rows):
    from decimal import Decimal
    from db import SessionLocal, Shipment

    def as_date(value):
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            return None

    with SessionLocal() as session:
        for r in rows:
            session.merge(Shipment(
                shipment_id=r["shipment_id"], seller_id=r["seller_id"],
                tracking_number=r.get("tracking_number"), carrier=r.get("carrier", "USPS"),
                service=r["service"], mailing_date=as_date(r.get("mailing_date")),
                status=r["status"], last_scan_date=as_date(r.get("last_scan_date")),
                contents=r.get("contents"), category=r.get("category"),
                declared_value=Decimal(str(r["declared_value"])), insured=r["insured"],
                insurance_amount=Decimal(str(r.get("insurance_amount") or 0)),
                destination_type=r.get("destination_type", "domestic"),
                surface_only=r.get("surface_only", False), documents=r.get("documents") or {},
                seller_note=r.get("seller_note"), existing_claim=r.get("existing_claim", False),
                note_label=r.get("note_label"), note_confidence=r.get("note_confidence"),
                note_source=r.get("note_source")))
        session.commit()


def add_sample_data(seller_id):
    """Copies the demo shipments into an empty account, with dates moved so the deadlines
    are as close as they were on the day the demo was made."""
    if any(s["seller_id"] == seller_id for s in SHIPMENTS.values()):
        return {"added": 0, "message": "This account already has shipments."}
    days = (today() - SAMPLE_DATE).days
    tag = seller_tag(seller_id)
    rows = [{**s, "shipment_id": f"{s['shipment_id']}-{tag}", "seller_id": seller_id,
             "mailing_date": _shift(s.get("mailing_date"), days),
             "last_scan_date": _shift(s.get("last_scan_date"), days)} for s in _sample_rows()]
    if USE_DB:
        _save_shipments(rows)
    SHIPMENTS.update({r["shipment_id"]: r for r in rows})   # the server keeps shipments in memory
    # one draft ready to approve, so a new account sees the approval flow right away;
    # the rest stay undrafted, so asking the agent to draft still has work to do
    fileable = [r["shipment_id"] for r in check_all_problem_shipments(seller_id)["results"]
                if r.get("verdict") == "FILE"]
    drafted = draft_claim(fileable[0], seller_id)["claim"]["shipment_id"] if fileable else None
    return {"added": len(rows), "drafted": drafted}


def shipment_count(seller_id):
    return sum(s["seller_id"] == seller_id for s in SHIPMENTS.values())


# ---------- CSV upload ----------
MAX_UPLOAD_ROWS = 200        # notes the DistilBERT file doesn't know go to the LLM, and Groq's free tier is small
STATUSES = {"delivered", "in_transit", "lost", "damaged", "missing_contents"}
SERVICES = {"Priority Mail Express", "Priority Mail", "Registered Mail", "USPS Ground Advantage"}
CATEGORIES = {"general", "fragile", "perishable", "collectible", "currency"}
DESTINATIONS = {"domestic", "military"}
DOCUMENTS = ["mailing_receipt", "proof_of_value", "packaging_kept", "photos"]
REQUIRED = ["shipment_id", "service", "mailing_date", "status", "declared_value", "insured"]
TEMPLATE_COLUMNS = (["shipment_id", "tracking_number", "service", "mailing_date", "status", "last_scan_date",
                     "contents", "category", "declared_value", "insured", "insurance_amount",
                     "destination_type"] + DOCUMENTS + ["claim_already_filed", "seller_note"])
YES, NO = {"yes", "y", "true", "1"}, {"no", "n", "false", "0", ""}


def _parse_row(raw, n, seller_id):
    """One CSV row -> (shipment, errors). Row numbers match the spreadsheet: the header is row 1."""
    row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
    errors = [f"Row {n}: {col} is empty." for col in REQUIRED if not row.get(col)]

    def pick(col, allowed, default):
        value = row.get(col) or default
        match = {a.lower(): a for a in allowed}.get(value.lower())
        if match is None and value:                 # an empty required column is reported once, above
            errors.append(f"Row {n}: {col} '{value}' should be one of: {', '.join(sorted(allowed))}.")
        return match

    def when(col):
        if not row.get(col):
            return None
        try:
            return date.fromisoformat(row[col]).isoformat()
        except ValueError:
            errors.append(f"Row {n}: {col} '{row[col]}' should look like 2026-12-03.")

    def money(col):
        try:
            value = float((row.get(col) or "0").replace("$", "").replace(",", ""))
            if value < 0:
                raise ValueError
            return value
        except ValueError:
            errors.append(f"Row {n}: {col} '{row.get(col)}' should be a number, like 49.99.")

    def yes_no(col):
        value = (row.get(col) or "").lower()
        if value not in YES | NO:
            errors.append(f"Row {n}: {col} '{row.get(col)}' should be yes or no.")
        return value in YES

    their_id = row.get("shipment_id", "")
    if len(their_id) > 25:
        errors.append(f"Row {n}: shipment_id is longer than 25 characters.")
    insured = yes_no("insured")
    shipment = {
        "shipment_id": f"{their_id}-{seller_tag(seller_id)}", "seller_id": seller_id,
        "tracking_number": row.get("tracking_number") or None, "carrier": "USPS",
        "service": pick("service", SERVICES, ""), "mailing_date": when("mailing_date"),
        "status": pick("status", STATUSES, ""), "last_scan_date": when("last_scan_date"),
        "contents": row.get("contents") or None, "category": pick("category", CATEGORIES, "general"),
        "declared_value": money("declared_value"), "insured": insured,
        "insurance_amount": money("insurance_amount") if insured else 0.0,
        "destination_type": pick("destination_type", DESTINATIONS, "domestic"), "surface_only": False,
        "documents": {d: yes_no(d) for d in DOCUMENTS},
        "existing_claim": yes_no("claim_already_filed"), "seller_note": row.get("seller_note", ""),
    }
    if insured and not shipment["insurance_amount"]:
        errors.append(f"Row {n}: insured is yes, so insurance_amount can't be empty or 0.")
    return shipment, errors


def import_shipments_csv(text, seller_id):
    """Checks every row first. Any error -> nothing is saved and every error is listed, so the seller
    fixes the file and uploads again. Re-uploading an ID updates that shipment."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))        # Excel adds a BOM at the start
    headers = {h.strip().lower() for h in (reader.fieldnames or []) if h}
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        return {"ok": False, "errors": [f"The file is missing these columns: {', '.join(missing)}. "
                                        "Start from the template."]}
    rows, errors, seen = [], [], set()
    for n, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values() if isinstance(v, str)):
            continue                                                  # skip blank lines
        if len(rows) >= MAX_UPLOAD_ROWS:
            return {"ok": False, "errors": [f"Upload at most {MAX_UPLOAD_ROWS} shipments at a time."]}
        shipment, row_errors = _parse_row(raw, n, seller_id)
        if shipment["shipment_id"] in seen:
            row_errors.append(f"Row {n}: shipment_id appears more than once in this file.")
        seen.add(shipment["shipment_id"])
        errors += row_errors
        rows.append(shipment)
    if not rows and not errors:
        return {"ok": False, "errors": ["The file has no shipments in it."]}
    if errors:
        return {"ok": False, "errors": errors}

    for s in rows:                                  # label each note once, now, and keep the label
        if s["seller_note"]:
            c = classify_note(s["seller_note"])
            s.update(note_label=c.get("label"), note_confidence=c.get("confidence"), note_source=c.get("source"))
    updated = sum(s["shipment_id"] in SHIPMENTS for s in rows)
    if USE_DB:
        _save_shipments(rows)
    SHIPMENTS.update({s["shipment_id"]: s for s in rows})
    return {"ok": True, "added": len(rows) - updated, "updated": updated}


# ---------- Filing packet ----------
USPS_CLAIMS_URL = "https://www.usps.com/help/claims.htm"
PROBLEM_NAMES = {"lost": "Lost", "damaged": "Damaged", "missing_contents": "Missing contents"}


def claim_packet(shipment_id, seller_id):
    """What the seller needs to file an approved claim on USPS.com: the form's fields filled in,
    the files to upload, and the deadline. ClaimBack never files anything itself."""
    c = _load_claims().get(shipment_id)
    s = SHIPMENTS.get(shipment_id)
    if not c or not s or c["seller_id"] != seller_id:
        return {"found": False, "message": f"No claim '{shipment_id}' for this seller."}

    _, latest = _filing_window(s)
    deadline = date.fromisoformat(s["mailing_date"]) + timedelta(days=latest)
    documents = [{"document": "Proof of value, like a receipt or invoice", "rule": "3.2"},
                 {"document": "Mailing receipt or label record", "rule": "3.1"}]
    if s["status"] in {"damaged", "missing_contents"}:
        documents.append({"document": "Photos of the box, the packaging and what arrived", "rule": "2.0"})
    return {
        "found": True,
        "shipment_id": shipment_id,
        "status": c["status"],
        "fields": [
            {"label": "Tracking or label number", "value": s.get("tracking_number")},
            {"label": "Shipping date", "value": s["mailing_date"]},
            {"label": "Service", "value": s["service"]},
            {"label": "What was inside", "value": s.get("contents")},
            {"label": "Problem", "value": PROBLEM_NAMES.get(s["status"], s["status"])},
            {"label": "Value of the contents", "value": f"{s['declared_value']:.2f}"},
            {"label": "Amount to claim", "value": f"{c['amount']:.2f}"},
        ],
        "documents": documents,
        "deadline": deadline.isoformat(),
        "days_left": (deadline - today()).days,
        "file_url": USPS_CLAIMS_URL,
    }
