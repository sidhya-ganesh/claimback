import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ShipmentCard, { type Shipment } from "./ShipmentCard";
import MissedClaims, { type MissedClaim } from "./MissedClaims";

export default function ShipmentList() {
  const { getToken } = useAuth();
  const [shipments, setShipments] = useState<Shipment[] | null>(null);
  const [missed, setMissed] = useState<MissedClaim[]>([]);   // second list from the same response
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch("/shipments/problems", getToken)
      .then((data) => {
        setShipments(data.results);
        setMissed(data.possible_missed_claims ?? []);
      })
      .catch((e) => setError(e.message));
  }, [getToken]);

  if (error) return <p className="text-stamp">{error}</p>;
  if (shipments === null) return <p className="text-slate-500">Checking your shipments…</p>;

  return (
    <div className="flex flex-col gap-3">
      <MissedClaims items={missed} />
      {shipments.length === 0 ? (
        <p className="text-slate-500">No problem shipments right now.</p>
      ) : (
        shipments.map((s) => <ShipmentCard key={s.shipment_id} s={s} />)
      )}
    </div>
  );
}
