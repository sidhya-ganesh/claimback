"""HTTP API for ClaimBack. The frontend calls these endpoints."""
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from pydantic import BaseModel, Field

import tools
import os
import uuid
import jwt
from fastapi.middleware.cors import CORSMiddleware
from jwt import PyJWKClient

AUTH_MODE = os.getenv("CLAIMBACK_AUTH", "header")          # "clerk" for real logins; tests use "header"
CLERK_ISSUER = os.getenv("CLERK_ISSUER", "")
# comma-separated, e.g. "http://localhost:5173,https://claimback.up.railway.app"
FRONTEND_ORIGINS = [o.strip() for o in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
_jwks = PyJWKClient(f"{CLERK_ISSUER}/.well-known/jwks.json") if CLERK_ISSUER else None
from agent import run_agent
import agent as agent_module

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])   # per IP address
app = FastAPI(title="ClaimBack API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)     # returns 429 Too Many Requests
app.add_middleware(SlowAPIMiddleware)                                          # applies the default to every endpoint
app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

def seller_for_clerk_user(clerk_user_id):
    from db import SessionLocal, Seller
    with SessionLocal() as session:
        seller = session.query(Seller).filter_by(clerk_user_id=clerk_user_id).first()
        return seller.id if seller else None


def create_seller_for_clerk_user(clerk_user_id):
    """First sign-in: make an empty seller account for this Clerk user."""
    from sqlalchemy.exc import IntegrityError
    from db import SessionLocal, Seller
    seller_id = f"seller_{uuid.uuid4().hex[:10]}"
    with SessionLocal() as session:
        session.add(Seller(id=seller_id, clerk_user_id=clerk_user_id))
        try:
            session.commit()
        except IntegrityError:                     # a second request got there first: use its account
            session.rollback()
            return seller_for_clerk_user(clerk_user_id)
    return seller_id


def current_seller(authorization: Optional[str] = Header(default=None),
                   x_seller_id: Optional[str] = Header(default=None)):
    """Who is making this request. With Clerk on, only a valid signed-in token counts."""
    if AUTH_MODE == "clerk":
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Sign in required")
        token = authorization[len("Bearer "):]
        try:
            key = _jwks.get_signing_key_from_jwt(token).key        # Clerk's public key
            claims = jwt.decode(token, key, algorithms=["RS256"], issuer=CLERK_ISSUER,
                                leeway=5, options={"require": ["exp", "sub", "iss"]})
        except jwt.PyJWTError:
            raise HTTPException(status_code=401, detail="Invalid or expired sign-in")
        if claims.get("azp") and claims["azp"] not in FRONTEND_ORIGINS:
            raise HTTPException(status_code=401, detail="Request from an unknown site")
        return seller_for_clerk_user(claims["sub"]) or create_seller_for_clerk_user(claims["sub"])

    # Header mode, for tests and local scripts only. Never used when CLAIMBACK_AUTH=clerk.
    known = {s["seller_id"] for s in tools.SHIPMENTS.values()}
    if not x_seller_id or x_seller_id not in known:
        raise HTTPException(status_code=401, detail="Unknown seller")
    return x_seller_id


class Upload(BaseModel):
    csv: str = Field(min_length=1, max_length=300_000)      # about 200 rows, with room to spare


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@app.get("/health")
@limiter.exempt
def health():
    return {"ok": True}


@app.get("/me")
def me(seller: str = Depends(current_seller)):
    return {"seller_id": seller, "shipment_count": tools.shipment_count(seller)}


@app.post("/sample-data")
def sample_data(seller: str = Depends(current_seller)):
    return tools.add_sample_data(seller)


@app.post("/shipments/upload")
@limiter.limit("10/minute")                       # labeling notes can call the AI
def upload_shipments(request: Request, body: Upload, seller: str = Depends(current_seller)):
    return tools.import_shipments_csv(body.csv, seller)


@app.get("/claims/{shipment_id}/packet")
def claim_packet(shipment_id: str, seller: str = Depends(current_seller)):
    packet = tools.claim_packet(shipment_id, seller)
    if not packet["found"]:
        raise HTTPException(status_code=404, detail=packet["message"])
    return packet


@app.get("/shipments/problems")
def problem_shipments(seller: str = Depends(current_seller)):
    return tools.check_all_problem_shipments(seller)


@app.get("/shipments/{shipment_id}")
def shipment_eligibility(shipment_id: str, seller: str = Depends(current_seller)):
    result = tools.check_eligibility(shipment_id, seller)
    if not result.get("found"):
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@app.get("/claims")
def list_claims(seller: str = Depends(current_seller)):
    claims = [c for c in tools._load_claims().values() if c["seller_id"] == seller]
    return {"count": len(claims), "claims": claims}


@app.post("/claims/draft-all")
def draft_all(seller: str = Depends(current_seller)):
    return tools.draft_all_fileable(seller)


@app.post("/claims/{shipment_id}/approve")
def approve(shipment_id: str, seller: str = Depends(current_seller)):
    result = tools.approve_claim(shipment_id, seller)
    if not result.get("approved"):
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@app.post("/claims/{shipment_id}/reject")
def reject(shipment_id: str, seller: str = Depends(current_seller)):
    result = tools.reject_claim(shipment_id, seller)
    if not result.get("rejected"):
        raise HTTPException(status_code=400, detail=result["message"])
    return result


@app.post("/ask")
@limiter.limit("10/minute")                       # it calls the AI, so it's the expensive one
def ask(request: Request, q: Question, seller: str = Depends(current_seller)):
    answer = run_agent(q.question, seller)
    return {"answer": answer, "usage": dict(agent_module.LAST_USAGE)}