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
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 w-full max-w-md">
      <h3 className="font-semibold">Worth a second look</h3>
      <p className="text-sm text-slate-600">
        These aren't marked as problems, but your notes say otherwise.
      </p>
      <ul className="list-disc ml-5">
        {items.map((item) => (
          <li key={item.shipment_id}>
            {item.shipment_id} is marked {item.status}, but your note sounds like{" "}
            {READABLE[item.note_says] ?? item.note_says}.
          </li>
        ))}
      </ul>
    </div>
  );
}