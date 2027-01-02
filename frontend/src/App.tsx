import { useEffect, useState } from "react";
import { Show, SignInButton, SignUpButton, UserButton, useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ShipmentList from "./ShipmentList";
import ClaimList from "./ClaimList";
import AskBox from "./AskBox";
import Onboarding from "./Onboarding";
import Upload from "./Upload";

/** Signed in: a new, empty account sees onboarding; everyone else sees their shipments. */
function SignedInArea() {
  const { getToken } = useAuth();
  const [count, setCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);      // bumped after sample data is added
  const [listsVersion, setListsVersion] = useState(0);   // bumped after each answer, so the lists refetch

  useEffect(() => {
    apiFetch("/me", getToken)
      .then((data) => setCount(data.shipment_count))
      .catch((e) => setError(e.message));
  }, [getToken, version]);

  if (error) return <p className="text-red-600">{error}</p>;
  if (count === null) return <p className="text-slate-500">Loading your account…</p>;
  if (count === 0) return <Onboarding onDone={() => setVersion((v) => v + 1)} />;

  return (
    <div key={version} className="w-full flex flex-col items-center gap-6">
      <h2 className="text-xl font-semibold text-slate-800">Ask ClaimBack</h2>
      <AskBox onAnswered={() => setListsVersion((v) => v + 1)} />
      <h2 className="text-xl font-semibold text-slate-800">Problem shipments</h2>
      <ShipmentList key={`shipments-${listsVersion}`} />
      <h2 className="text-xl font-semibold text-slate-800">Your claims</h2>
      <ClaimList key={`claims-${listsVersion}`} />
      <details className="w-full max-w-md text-center">
        <summary className="cursor-pointer text-slate-600">Upload more shipments</summary>
        <div className="mt-3">
          <Upload onDone={() => setListsVersion((v) => v + 1)} />
        </div>
      </details>
    </div>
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
        <SignedInArea />
      </Show>
    </div>
  );
}
