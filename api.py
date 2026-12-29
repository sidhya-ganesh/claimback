"""HTTP API for ClaimBack. The frontend calls these endpoints."""
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from pydantic import BaseModel, Field

import tools
from agent import run_agent
import agent as agent_module

limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])   # per IP address
app = FastAPI(title="ClaimBack API")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)     # returns 429 Too Many Requests
app.add_middleware(SlowAPIMiddleware)                                          # applies the default to every endpoint


def current_seller(x_seller_id: Optional[str] = Header(default=None)):
    """TEMPORARY until Clerk login (Jan 2): the seller comes from a header.
    The seller never comes from the request body or the AI."""
    known = {s["seller_id"] for s in tools.SHIPMENTS.values()}
    if not x_seller_id or x_seller_id not in known:
        raise HTTPException(status_code=401, detail="Unknown seller")
    return x_seller_id


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@app.get("/health")
@limiter.exempt
def health():
    return {"ok": True}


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