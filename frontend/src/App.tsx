import { useEffect, useState, type ReactNode } from "react";
import { Show, SignInButton, SignUpButton, UserButton, useAuth } from "@clerk/react";
import { apiFetch } from "./api";
import ShipmentList from "./ShipmentList";
import ClaimList from "./ClaimList";
import AskBox from "./AskBox";
import Onboarding from "./Onboarding";
import Upload from "./Upload";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-bold">{title}</h2>
      {children}
    </section>
  );
}

/** Signed in: a new, empty account sees onboarding; everyone else sees their shipments. */
function SignedInArea() {
  const { getToken } = useAuth();
  const [count, setCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);             // bumped after sample data is added
  const [listsVersion, setListsVersion] = useState(0);   // bumped after each answer, so the lists refetch

  useEffect(() => {
    apiFetch("/me", getToken)
      .then((data) => setCount(data.shipment_count))
      .catch((e) => setError(e.message));
  }, [getToken, version]);

  if (error) return <p className="text-stamp">{error}</p>;
  if (count === null) return <p className="text-slate-500">Loading your account…</p>;
  if (count === 0) return <Onboarding onDone={() => setVersion((v) => v + 1)} />;

  return (
    <div key={version} className="grid gap-8 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <Section title="Problem shipments">
        <ShipmentList key={`shipments-${listsVersion}`} />
      </Section>
      <div className="flex flex-col gap-8">
        <Section title="Ask ClaimBack">
          <AskBox onAnswered={() => setListsVersion((v) => v + 1)} />
        </Section>
        <Section title="Your claims">
          <ClaimList key={`claims-${listsVersion}`} />
        </Section>
        <details className="rounded border border-rule bg-white p-4">
          <summary className="cursor-pointer font-semibold">Upload more shipments</summary>
          <div className="mt-3">
            <Upload onDone={() => setListsVersion((v) => v + 1)} />
          </div>
        </details>
      </div>
    </div>
  );
}

function Landing() {
  return (
    <div className="mx-auto mt-16 max-w-2xl">
      <h1 className="text-5xl font-extrabold leading-tight tracking-tight">
        Get back the money USPS owes you.
      </h1>
      <p className="mt-5 max-w-xl text-lg text-slate-700">
        Lost, damaged, or half-empty packages usually qualify for a refund, but the rules are long and the
        deadlines are short. ClaimBack checks every shipment against the USPS rules, tells you what to file and
        what's missing, and drafts the claims for you to approve.
      </p>
      <div className="mt-8 flex flex-wrap gap-3">
        <SignUpButton mode="modal">
          <button className="rounded bg-postal px-5 py-2.5 font-semibold text-white hover:bg-postal-dark">
            Try it with sample data
          </button>
        </SignUpButton>
        <SignInButton mode="modal">
          <button className="rounded border border-rule bg-white px-5 py-2.5 font-semibold hover:bg-slate-50">
            Sign in
          </button>
        </SignInButton>
      </div>
      <ol className="mt-14 grid gap-6 sm:grid-cols-3 text-sm">
        <li>
          <p className="font-bold">1. Add your shipments</p>
          <p className="mt-1 text-slate-600">Upload a CSV, or start with sample data.</p>
        </li>
        <li>
          <p className="font-bold">2. See what you can claim</p>
          <p className="mt-1 text-slate-600">Each shipment gets a verdict, the deadline, and the rule behind it.</p>
        </li>
        <li>
          <p className="font-bold">3. Approve the drafts</p>
          <p className="mt-1 text-slate-600">Nothing is filed until you say so.</p>
        </li>
      </ol>
      <HowItsBuilt />
    </div>
  );
}

function Box({ title, detail, strong }: { title: string; detail: string; strong?: boolean }) {
  return (
    <div className={`rounded border p-3 ${strong ? "border-postal bg-postal text-white" : "border-rule bg-white"}`}>
      <p className="font-bold">{title}</p>
      <p className={`mt-0.5 text-xs ${strong ? "text-blue-100" : "text-slate-600"}`}>{detail}</p>
    </div>
  );
}

const Arrow = () => <p className="text-center text-slate-400" aria-hidden="true">↓</p>;

/** For anyone curious about the engineering: the design choice, the architecture, and the numbers. */
function HowItsBuilt() {
  return (
    <section className="mt-20 border-t border-rule pt-10">
      <h2 className="text-2xl font-extrabold tracking-tight">How it's built</h2>
      <p className="mt-3 max-w-xl text-slate-700">
        The model explains; the rules decide. An AI agent answers your questions and drafts claims, but every
        verdict, deadline and payout comes from code that follows the USPS rules, so the model can't talk a
        shipment into being claimable.
      </p>

      <div className="mt-8 grid gap-2 sm:grid-cols-[1fr_auto_1fr] sm:items-start">
        <div className="flex flex-col gap-2">
          <Box title="Your browser" detail="React and Tailwind, with Clerk sign-in" />
          <Arrow />
          <Box title="API" detail="FastAPI: checks your sign-in, limits requests, keeps sellers' data apart" />
          <Arrow />
          <Box title="Agent" detail="An LLM on Groq that picks which tools to call for your question" />
          <Arrow />
          <Box title="Rules code" detail="Decides every verdict, deadline and payout" strong />
          <Arrow />
          <Box title="Postgres" detail="Shipments and claims, on Neon" />
        </div>
        <p className="hidden sm:block self-center text-slate-400" aria-hidden="true">←</p>
        <div className="flex flex-col gap-2 sm:mt-[13.5rem]">
          <Box title="USPS rules search" detail="The claim rules, split into sections and searched for citations" />
          <Box
            title="Note reader"
            detail="A fine-tuned DistilBERT model labels each seller note once, at upload; unsure notes go to the LLM"
          />
        </div>
      </div>

      <dl className="mt-10 grid gap-6 sm:grid-cols-4">
        <div>
          <dt className="text-sm text-slate-600">Agent checks passing</dt>
          <dd className="text-3xl font-extrabold tabular-nums">45/45</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-600">Note reader accuracy (macro F1)</dt>
          <dd className="text-3xl font-extrabold tabular-nums">0.947</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-600">Notes that need the LLM</dt>
          <dd className="text-3xl font-extrabold tabular-nums">26%</dd>
        </div>
        <div>
          <dt className="text-sm text-slate-600">Cost per question</dt>
          <dd className="text-3xl font-extrabold tabular-nums">$0.0003</dd>
        </div>
      </dl>
    </section>
  );
}

export default function App() {
  return (
    <div className="min-h-screen">
      <header className="border-b border-rule bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3">
          <p className="text-xl font-extrabold tracking-tight">
            Claim<span className="text-postal">Back</span>
          </p>
          <Show when="signed-in">
            <UserButton />
          </Show>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">
        <Show when="signed-out">
          <Landing />
        </Show>
        <Show when="signed-in">
          <SignedInArea />
        </Show>
      </main>
    </div>
  );
}
