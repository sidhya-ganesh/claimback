type MissedClaim = {
  shipment_id: string;
  status: string;
  note_says: string;
  confidence: number;
};

export type { MissedClaim };

// same plain words tools.py uses, so the page and the agent say the same thing
const READABLE: Record<string, string> = {
  lost: "a lost package",
  damaged: "a damaged item",
  missing_contents: "missing items",
};

export default function MissedClaims({ items }: { items: MissedClaim[] }) {
  if (items.length === 0) return null;

  return (
    <div className="rounded border border-amber-300 bg-amber-50 p-4">
      <h3 className="font-bold">Worth a second look</h3>
      <p className="text-sm text-slate-700">These aren't marked as problems, but your notes say otherwise.</p>
      <ul className="mt-2 space-y-1 text-sm">
        {items.map((item) => (
          <li key={item.shipment_id}>
            <strong>{item.shipment_id}</strong> is marked {item.status.replace("_", " ")}, but your note sounds
            like {READABLE[item.note_says] ?? item.note_says}.
          </li>
        ))}
      </ul>
    </div>
  );
}
