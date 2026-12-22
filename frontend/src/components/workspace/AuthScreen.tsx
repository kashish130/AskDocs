"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button, ErrorNote, Field } from "@/components/ui";

type Mode = "login" | "signup";

export function AuthScreen() {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(email, password);
      else await signup(email, password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError("That email already has an account. Sign in instead.");
        setMode("login");
      } else {
        setError(errorMessage(err));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_0.9fr]">
      <div className="relative hidden flex-col justify-between overflow-hidden border-r border-line p-12 lg:flex">
        <Link href="/" className="font-display text-2xl">
          AskDocs
        </Link>
        <div>
          <p className="font-display text-[clamp(3rem,6vw,6rem)] leading-[0.9] tracking-tight">
            Quiet room.
            <br />
            <span className="italic text-paper-dim">Loud evidence.</span>
          </p>
          <p className="mt-8 max-w-md leading-relaxed text-paper-dim">
            Every answer in here comes from your organisation&apos;s own pages, with an amber
            marker pointing at the exact passage.
          </p>
        </div>
        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-faint">
          Your documents · your organisation · nobody else&apos;s
        </p>
        {/* a lone lit page, drifting in the corner */}
        <div
          aria-hidden
          className="absolute -right-10 top-24 h-64 w-44 rotate-12 bg-paper/90 p-5 shadow-2xl"
        >
          {[0.9, 0.7, 0.85, 0.5, 0.8, 0.6, 0.75].map((w, i) => (
            <div
              key={i}
              className={`mb-3 h-1.5 ${i === 2 || i === 5 ? "bg-amber" : "bg-ink/20"}`}
              style={{ width: `${w * 100}%` }}
            />
          ))}
        </div>
      </div>

      <div className="flex flex-col justify-center px-6 py-16 sm:px-16">
        <Link href="/" className="mb-12 font-display text-2xl lg:hidden">
          AskDocs
        </Link>
        <div className="mx-auto w-full max-w-sm">
          <div className="flex gap-6 border-b border-line" role="tablist">
            {(["login", "signup"] as const).map((m) => (
              <button
                key={m}
                role="tab"
                aria-selected={mode === m}
                onClick={() => {
                  setMode(m);
                  setError(null);
                }}
                className={`-mb-px border-b-2 pb-3 text-sm font-semibold transition-colors ${
                  mode === m ? "border-amber text-paper" : "border-transparent text-paper-dim hover:text-paper"
                }`}
              >
                {m === "login" ? "Sign in" : "Create account"}
              </button>
            ))}
          </div>

          <form onSubmit={submit} className="mt-10 space-y-8">
            <Field
              label="Email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
            />
            <Field
              label="Password"
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
              minLength={8}
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              hint={mode === "signup" ? "At least 8 characters." : undefined}
            />
            {error && <ErrorNote>{error}</ErrorNote>}
            <Button type="submit" busy={busy} className="w-full py-3">
              {mode === "login" ? "Enter the reading room" : "Create account"}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
