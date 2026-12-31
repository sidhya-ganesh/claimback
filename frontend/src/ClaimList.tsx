import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";

type Claim = { shipment_id: string; type: string; amount: number; status: string };

export default function ClaimList() {
  const { getToken } = useAuth();
  const [claims, setClaims] = useState<Claim[] | null>(null);
  const [error, setError] = useState<string | null>(null);               // the whole list failed to load
  const [claimErrors, setClaimErrors] = useState<Record<string, string>>({}); // one claim's button failed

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

  if (error) return <p className="text-red-600">{error}</p>;
  if (!claims) return <p className="text-slate-500">Loading your claims…</p>;
  if (claims.length === 0) return <p className="text-slate-500">No claims yet.</p>;

  return (
    <ul className="w-full max-w-md divide-y rounded-lg border bg-white">
      {claims.map((c) => (
        <li key={c.shipment_id} className="p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">{c.shipment_id}</span>
            <span>${c.amount.toFixed(2)}</span>
            <span className="text-slate-500">{c.status}</span>
            {c.status === "pending_approval" && (
              <div className="flex gap-2">
                <button
                  onClick={() => decide(c.shipment_id, "approve")}
                  className="px-3 py-1 rounded-lg bg-green-600 text-white hover:bg-green-700"
                >
                  Approve
                </button>
                <button
                  onClick={() => decide(c.shipment_id, "reject")}
                  className="px-3 py-1 rounded-lg bg-red-600 text-white hover:bg-red-700"
                >
                  Reject
                </button>
              </div>
            )}
          </div>
          {claimErrors[c.shipment_id] && (
            <p className="mt-1 text-sm text-red-600">{claimErrors[c.shipment_id]}</p>
          )}
        </li>
      ))}
    </ul>
  );
}