import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ShipmentCard, { type Shipment } from "./ShipmentCard";

export default function ShipmentList() {
  const { getToken } = useAuth();
  const [shipments, setShipments] = useState<Shipment[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch("/shipments/problems", getToken)
      .then((data) => {
        // TODO 1: save data.results into the shipments state
        setShipments(data.results);
      })
      .catch((e) => {
        // TODO 2: save e.message into the error state
        setError(e.message);
      });
  }, [getToken]);

  // if there's an error, return it in red text
  if (error) {
    return <p className="text-red-600">{error}</p>;
  }

  // if shipments is still null, return "Loading…"
    if (shipments === null) {
        return <p className="text-slate-500">Loading…</p>;
    }
    if (shipments.length === 0) {
        return <p className="text-slate-500">No problem shipments. Nice!</p>;
    }
  return (
    <div className="flex flex-col gap-3 w-full items-center">
      {/* one ShipmentCard per shipment (remember the key) */}
        {shipments.map((s) => (
            <ShipmentCard key={s.shipment_id} s={s} />
        ))}
    </div>
  );
}