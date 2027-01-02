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

/** For anyone curious about the engineering, in plain words: what happens to a shipment, and how we know it works. */
function HowItsBuilt() {
  const steps = [
    {
      title: "Your notes get read once",
      body: "When shipments come in, a small model I trained on seller notes reads each one, like \"tracking says delivered but the box never came.\" It catches claims the tracking status hides. When it isn't sure, a larger AI takes a look.",
    },
    {
      title: "The rules decide",
      body: "Plain code, written from the USPS claims manual, checks every shipment: can you file, which papers are missing, how many days are left, and the most you can get back. Every answer points to the rule section it came from.",
    },
    {
      title: "The AI explains",
      body: "When you ask a question, an AI assistant looks up your shipments through that rules code and answers in plain English. It can't change a verdict, so it can't talk a shipment into being claimable.",
    },
    {
      title: "You stay in charge",
      body: "Drafts wait for your approval. Approved claims come with the USPS form filled in and a list of files to upload. Each seller only ever sees their own shipments.",
    },
  ];

  return (
    <section className="mt-20 border-t border-rule pt-10">
      <h2 className="text-2xl font-extrabold tracking-tight">How it's built</h2>
      <p className="mt-3 max-w-xl text-slate-700">
        The AI explains; the rules decide. AI models are good at reading messy notes and answering questions, and
        bad at following a long rulebook exactly. So each part does the job it's good at.
      </p>

      <ol className="mt-8 grid gap-6 sm:grid-cols-2">
        {steps.map((s, i) => (
          <li key={s.title} className="rounded border border-rule bg-white p-4">
            <p className="font-bold">
              {i + 1}. {s.title}
            </p>
            <p className="mt-1 text-sm text-slate-700">{s.body}</p>
          </li>
        ))}
      </ol>

      <h3 className="mt-10 text-lg font-bold">How I know it works</h3>
      <dl className="mt-4 grid gap-6 sm:grid-cols-4">
        <div>
          <dd className="text-3xl font-extrabold tabular-nums">45/45</dd>
          <dt className="text-sm text-slate-600">checks passed in the test that grades the AI's real answers</dt>
        </div>
        <div>
          <dd className="text-3xl font-extrabold tabular-nums">0.947</dd>
          <dt className="text-sm text-slate-600">score for reading seller notes (F1, where 1 is perfect)</dt>
        </div>
        <div>
          <dd className="text-3xl font-extrabold tabular-nums">26%</dd>
          <dt className="text-sm text-slate-600">of notes need the larger AI; the small model handles the rest</dt>
        </div>
        <div>
          <dd className="text-3xl font-extrabold tabular-nums">$0.0003</dd>
          <dt className="text-sm text-slate-600">in AI costs per question</dt>
        </div>
      </dl>

      <p className="mt-8 text-sm text-slate-600">
        Built with React, FastAPI, Postgres, Groq, a fine-tuned DistilBERT model and Clerk, running on Railway, with
        200+ automated tests.
      </p>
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
