import { useEffect, useState } from "react";
import { Show, SignInButton, SignUpButton, UserButton, useAuth } from "@clerk/react";
import ShipmentList from "./ShipmentList";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

type Claim = { shipment_id: string; type: string; amount: number; status: string };

function Claims() {
  const { getToken } = useAuth();
  const [claims, setClaims] = useState<Claim[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      const token = await getToken();                       // Clerk's signed pass for this user
      const res = await fetch(`${API}/claims`, { headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) return setError(`${res.status}: ${(await res.json()).detail}`);
      setClaims((await res.json()).claims);
    })();
  }, [getToken]);

  if (error) return <p className="text-red-600">{error}</p>;
  if (!claims) return <p className="text-slate-500">Loading your claims…</p>;
  if (claims.length === 0) return <p className="text-slate-500">No claims yet.</p>;

  return (
    <ul className="w-full max-w-md divide-y rounded-lg border bg-white">
      {claims.map((c) => (
        <li key={c.shipment_id} className="flex justify-between p-3">
          <span className="font-medium">{c.shipment_id}</span>
          <span className="text-slate-600">{c.type}</span>
          <span>${c.amount.toFixed(2)}</span>
          <span className="text-slate-500">{c.status}</span>
        </li>
      ))}
    </ul>
  );
}

export default function App() {
  return (
    <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center gap-6 p-6">
      <h1 className="text-4xl font-bold text-slate-900">ClaimBack</h1>
      <p className="text-slate-600">Find the refunds carriers owe you.</p>

      <Show when="signed-out">
        <div className="flex gap-3">
          <SignInButton mode="modal">
            <button className="px-5 py-2 rounded-lg bg-slate-900 text-white hover:bg-slate-700">Sign in</button>
          </SignInButton>
          <SignUpButton mode="modal">
            <button className="px-5 py-2 rounded-lg border border-slate-300 hover:bg-white">Sign up</button>
          </SignUpButton>
        </div>
      </Show>

       <Show when="signed-in">
        <UserButton />
        <h2 className="text-xl font-semibold text-slate-800">Problem shipments</h2>
        <ShipmentList />
        <h2 className="text-xl font-semibold text-slate-800">Your claims</h2>
        <Claims />
      </Show>
    </div>
  );
}