import { BADGE, VERDICTS } from "./labels";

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

/** A shipment as a label: colored edge for the verdict, and the deadline as the thing you notice. */
export default function ShipmentCard({ s }: { s: Shipment }) {
  const v = VERDICTS[s.verdict] ?? VERDICTS.WAIT;
  const urgent = s.verdict !== "REFUSE" && s.days_left_to_file <= 7;

  return (
    <article className="relative flex overflow-hidden rounded border border-rule bg-white">
      <div className={`w-1.5 shrink-0 ${v.stripe}`} aria-hidden="true" />
      <div className="flex flex-1 gap-4 p-4">
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-bold tracking-tight">{s.shipment_id}</h3>
            <span className={`${BADGE} ${v.badge}`}>{v.label}</span>
          </div>

          {s.verdict === "FILE" && (
            <p className="mt-1 text-sm">Up to <strong className="tabular-nums">${s.max_payout.toFixed(2)}</strong></p>
          )}
          {s.verdict === "WAIT" && (
            <p className="mt-1 text-sm text-slate-600">You can file in {s.wait_days} days.</p>
          )}
          {s.missing_documents.length > 0 && (
            <ul className="mt-2 space-y-0.5 text-sm text-slate-700">
              {s.missing_documents.map((d) => (
                <li key={d.document}>
                  Missing: {d.document} <span className="text-slate-400">[{d.rule}]</span>
                </li>
              ))}
            </ul>
          )}
          {s.verdict === "REFUSE" && s.blocking_reasons.length > 0 && (
            <p className="mt-1 text-sm text-slate-600">{s.blocking_reasons.map((b) => b.reason).join(" ")}</p>
          )}
          {s.note_check?.warning && (
            <p className="mt-2 text-sm text-amber-800">{s.note_check.warning}</p>
          )}
        </div>

        {s.verdict !== "REFUSE" && (
          <div className="text-right shrink-0">
            <p className={`text-3xl font-extrabold leading-none tabular-nums ${urgent ? "text-stamp" : "text-ink"}`}>
              {s.days_left_to_file}
            </p>
            <p className={`mt-1 text-xs ${urgent ? "text-stamp font-semibold" : "text-slate-500"}`}>days left</p>
          </div>
        )}
      </div>
    </article>
  );
}
