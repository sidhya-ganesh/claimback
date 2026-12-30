import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";

type Claim = { shipment_id: string; type: string; amount: number; status: string };

export default function ClaimList() {
  const { getToken } = useAuth();
  const [claims, setClaims] = useState<Claim[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const data = await apiFetch("/claims", getToken);
    setClaims(data.claims);
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, [getToken]);

  async function decide(shipmentId: string, action: "approve" | "reject") {
    try {
      // POST to /claims/<shipmentId>/<action> using apiFetch
      await apiFetch(`/claims/${shipmentId}/${action}`, getToken, { method: "POST" })
      // then call load() again so the new status shows
      await load();
    } catch (e) {
      // save the error message (e is unknown here, so use (e as Error).message)
      setError((e as Error).message);
    }
  }

  if (error) return <p className="text-red-600">{error}</p>;
  if (!claims) return <p className="text-slate-500">Loading your claims…</p>;
  if (claims.length === 0) return <p className="text-slate-500">No claims yet.</p>;

  return (
    <ul className="w-full max-w-md divide-y rounded-lg border bg-white">
      {claims.map((c) => (
        <li key={c.shipment_id} className="flex items-center justify-between gap-2 p-3">
          <span className="font-medium">{c.shipment_id}</span>
          <span>${c.amount.toFixed(2)}</span>
          <span className="text-slate-500">{c.status}</span>
          {/* TODO 4: only if c.status is "pending_approval", show two buttons:
              Approve (calls decide with "approve") and Reject (calls decide with "reject") */}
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
        </li>
      ))}
    </ul>
  );
}