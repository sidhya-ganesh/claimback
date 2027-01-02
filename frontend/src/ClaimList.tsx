import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import { BADGE, CLAIM_STATUSES, PROBLEMS } from "./labels";
import Packet from "./Packet";

type Claim = { shipment_id: string; type: string; amount: number; status: string };

export default function ClaimList() {
  const { getToken } = useAuth();
  const [claims, setClaims] = useState<Claim[] | null>(null);
  const [error, setError] = useState<string | null>(null);               // the whole list failed to load
  const [claimErrors, setClaimErrors] = useState<Record<string, string>>({}); // one claim's button failed
  const [open, setOpen] = useState<string | null>(null);                  // the claim whose filing details show

  async function load() {
    const data = await apiFetch("/claims", getToken);
    setClaims(data.claims);
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, [getToken]);

  async function decide(shipmentId: string, action: "approve" | "reject") {
    // clear this claim's old error before trying again; other claims keep theirs
    setClaimErrors((prev) => ({ ...prev, [shipmentId]: "" }));
    try {
      await apiFetch(`/claims/${shipmentId}/${action}`, getToken, { method: "POST" });
      await load();
    } catch (e) {
      setClaimErrors((prev) => ({ ...prev, [shipmentId]: (e as Error).message }));
    }
  }

  if (error) return <p className="text-stamp">{error}</p>;
  if (!claims) return <p className="text-slate-500">Loading your claims…</p>;
  if (claims.length === 0)
    return <p className="text-slate-500">No claims yet. Ask ClaimBack to draft the ones you can file.</p>;

  return (
    <ul className="divide-y divide-rule rounded border border-rule bg-white">
      {claims.map((c) => {
        const st = CLAIM_STATUSES[c.status] ?? { label: c.status, badge: "" };
        return (
          <li key={c.shipment_id} className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="font-bold">{c.shipment_id}</p>
                <p className="text-sm text-slate-600">
                  {PROBLEMS[c.type] ?? c.type}, <span className="tabular-nums">${c.amount.toFixed(2)}</span>
                </p>
              </div>
              {c.status === "pending_approval" ? (
                <div className="flex gap-2">
                  <button
                    onClick={() => decide(c.shipment_id, "approve")}
                    className="rounded bg-postal px-3 py-1.5 text-sm font-semibold text-white hover:bg-postal-dark"
                  >
                    Approve
                  </button>
                  <button
                    onClick={() => decide(c.shipment_id, "reject")}
                    className="rounded border border-rule bg-white px-3 py-1.5 text-sm font-semibold hover:bg-slate-50"
                  >
                    Reject
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-3">
                  <span className={`${BADGE} ${st.badge}`}>{st.label}</span>
                  {c.status === "approved" && (
                    <button
                      onClick={() => setOpen(open === c.shipment_id ? null : c.shipment_id)}
                      aria-expanded={open === c.shipment_id}
                      className="text-sm font-semibold text-postal hover:underline"
                    >
                      {open === c.shipment_id ? "Hide filing details" : "How to file"}
                    </button>
                  )}
                </div>
              )}
            </div>
            {open === c.shipment_id && <Packet shipmentId={c.shipment_id} />}
            {claimErrors[c.shipment_id] && (
              <p className="mt-2 text-sm text-stamp">{claimErrors[c.shipment_id]}</p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
