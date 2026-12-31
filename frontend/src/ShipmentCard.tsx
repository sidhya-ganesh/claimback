type Shipment = {
  shipment_id: string;
  verdict: "FILE" | "ASK_SELLER" | "WAIT" | "REFUSE";
  days_left_to_file: number;
  wait_days: number;
  max_payout: number;
  missing_documents: { document: string; rule: string }[];
  blocking_reasons: { reason: string; rule: string | null }[];
  note_check: { warning: string | null } | null;
};

export type { Shipment };

export default function ShipmentCard({ s }: { s: Shipment }) {
  return (
    <div className="rounded-lg border bg-white p-4 w-full max-w-md">
      {/*show the shipment ID in bold, and the verdict next to it */}
      <strong>{s.shipment_id}</strong> - {s.verdict}

      {/*if the verdict is "FILE", show "Can file now, up to $X" using max_payout */}
      {s.verdict === "FILE" && <p>Can file now, up to ${s.max_payout.toFixed(2)}</p>}

      {/*if there are missing documents, list each one with its rule, like "proof of value [3.2]" */}
      {s.missing_documents.length > 0 && (
        <ul className="list-disc ml-5">
          {s.missing_documents.map((d) => (
            <li key={d.document}>
              {d.document} [{d.rule}]
            </li>
          ))}
        </ul>
      )}

      {/*if the note check found a problem, show its warning */}
      {s.note_check?.warning && (
        <p className="mt-2 text-sm text-amber-700">{s.note_check.warning}</p>
      )}

      {/*show the days left to file. Show in red if it's 7 or fewer */}
      <p className={s.days_left_to_file <= 7 ? "text-red-600" : "text-slate-600"}>
        Days left to file: {s.days_left_to_file}
      </p>
    </div>
  );
}