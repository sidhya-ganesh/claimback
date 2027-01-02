import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { apiFetch } from "./api";

type Packet = {
  fields: { label: string; value: string | null }[];
  documents: { document: string; rule: string }[];
  deadline: string;
  days_left: number;
  file_url: string;
};

/** Everything needed to file an approved claim on USPS.com, ready to copy over. */
export default function Packet({ shipmentId }: { shipmentId: string }) {
  const { getToken } = useAuth();
  const [packet, setPacket] = useState<Packet | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    apiFetch(`/claims/${shipmentId}/packet`, getToken)
      .then(setPacket)
      .catch((e) => setError(e.message));
  }, [shipmentId, getToken]);

  async function copy(label: string, value: string) {
    await navigator.clipboard.writeText(value);
    setCopied(label);
  }

  if (error) return <p className="mt-3 text-sm text-stamp">{error}</p>;
  if (!packet) return <p className="mt-3 text-sm text-slate-500">Getting your filing details…</p>;

  const urgent = packet.days_left <= 7;
  return (
    <div className="mt-3 rounded border border-rule bg-paper/60 p-4 text-sm">
      <p className={urgent ? "font-semibold text-stamp" : "text-slate-700"}>
        File by {packet.deadline} ({packet.days_left} days left). ClaimBack doesn't file for you: USPS claims are
        filed from your USPS.com account.
      </p>

      <dl className="mt-3 divide-y divide-rule rounded border border-rule bg-white">
        {packet.fields.map((f) => (
          <div key={f.label} className="flex items-center justify-between gap-3 px-3 py-2">
            <dt className="text-slate-600">{f.label}</dt>
            <dd className="flex items-center gap-2 text-right">
              {f.value ? (
                <>
                  <span className="font-medium tabular-nums">{f.value}</span>
                  <button
                    onClick={() => copy(f.label, f.value!)}
                    className="rounded border border-rule px-2 py-0.5 text-xs hover:border-postal hover:text-postal"
                  >
                    {copied === f.label ? "Copied" : "Copy"}
                  </button>
                </>
              ) : (
                <span className="text-slate-500">Not in your data; it's on your shipping label</span>
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-slate-600">
        The form also asks for your address and your customer's. ClaimBack doesn't store addresses, so enter them
        there.
      </p>

      <p className="mt-3 font-semibold">Upload these files</p>
      <ul className="mt-1 space-y-0.5">
        {packet.documents.map((d) => (
          <li key={d.document}>
            {d.document} <span className="text-slate-400">[{d.rule}]</span>
          </li>
        ))}
      </ul>

      <a
        href={packet.file_url}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-4 inline-block rounded bg-postal px-4 py-2 font-semibold text-white hover:bg-postal-dark"
      >
        Open the USPS claim form
      </a>
    </div>
  );
}
