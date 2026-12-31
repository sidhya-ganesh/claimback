import { Show, SignInButton, SignUpButton, UserButton, useAuth } from "@clerk/react";
import ShipmentList from "./ShipmentList";
import ClaimList from "./ClaimList";
import AskBox from "./AskBox";


type Claim = { shipment_id: string; type: string; amount: number; status: string };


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
        <h2 className="text-xl font-semibold text-slate-800">Ask ClaimBack</h2>
        <AskBox />
        <h2 className="text-xl font-semibold text-slate-800">Problem shipments</h2>
        <ShipmentList />
        <h2 className="text-xl font-semibold text-slate-800">Your claims</h2>
        <ClaimList />
      </Show>
    </div>
  );
}