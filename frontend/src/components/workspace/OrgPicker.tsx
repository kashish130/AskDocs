"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Org } from "@/lib/types";
import { Button, ErrorNote, Eyebrow, Spinner } from "@/components/ui";

export function OrgPicker() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listOrgs()
      .then(setOrgs)
      .catch((e) => {
        setError(errorMessage(e));
        setOrgs([]);
      });
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const org = await api.createOrg(name.trim());
      router.push(`/workspace/${org.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-6xl flex-col px-6 py-8 sm:px-10">
      <header className="flex items-center justify-between">
        <Link href="/" className="font-display text-2xl">
          AskDocs
        </Link>
        <div className="flex items-center gap-5">
          <span className="hidden font-mono text-xs text-paper-dim sm:inline">{user?.email}</span>
          <Button variant="quiet" onClick={logout} className="px-0">
            Sign out
          </Button>
        </div>
      </header>

      <div className="mt-20 sm:mt-28">
        <Eyebrow>Choose a room</Eyebrow>
        <h1 className="mt-3 font-display text-[clamp(3rem,8vw,7rem)] leading-[0.9] tracking-tight">
          Your organisations
        </h1>
      </div>

      {error && (
        <div className="mt-8">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}

      <ol className="mt-14 border-t border-line">
        {orgs === null && (
          <li className="flex items-center gap-3 py-8 text-paper-dim">
            <Spinner /> Loading…
          </li>
        )}
        {orgs?.length === 0 && (
          <li className="py-8 text-lg text-paper-dim">
            No rooms yet. Create the first one below — you&apos;ll be its owner.
          </li>
        )}
        {orgs?.map((org, i) => (
          <li key={org.id} className="border-b border-line">
            <Link
              href={`/workspace/${org.id}`}
              className="group grid grid-cols-[3rem_1fr_auto] items-baseline gap-4 py-7 transition-colors hover:bg-ink-2 sm:grid-cols-[4rem_1fr_auto_auto] sm:px-4"
            >
              <span className="font-mono text-xs text-paper-faint">{String(i + 1).padStart(2, "0")}</span>
              <span className="font-display text-3xl transition-transform duration-500 ease-out-expo group-hover:translate-x-2 sm:text-5xl">
                {org.name}
              </span>
              <span className="hidden font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim sm:inline">
                {org.role}
              </span>
              <span className="text-2xl text-amber opacity-0 transition-opacity group-hover:opacity-100">→</span>
            </Link>
          </li>
        ))}
      </ol>

      <form onSubmit={create} className="mt-14 flex flex-col gap-4 sm:flex-row sm:items-end">
        <label className="flex-1">
          <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">
            New organisation
          </span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={255}
            placeholder="e.g. Lumen Robotics"
            className="mt-2 block w-full border-b border-line-strong bg-transparent py-3 font-display text-3xl outline-none placeholder:text-paper-faint focus:border-amber"
          />
        </label>
        <Button type="submit" busy={busy} disabled={!name.trim()}>
          Create room
        </Button>
      </form>
    </div>
  );
}
