"use client";

import { useEffect, useState } from "react";
import { Button, ErrorNote, Field, PageTitle, Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { ApiError, api, errorMessage } from "@/lib/api";
import type { Member, Role } from "@/lib/types";
import { useOrg } from "./OrgShell";

export function MembersView() {
  const { org, isOwner } = useOrg();
  const { user } = useAuth();
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [added, setAdded] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .listMembers(org.id)
      .then((m) => alive && setMembers(m))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => {
      alive = false;
    };
  }, [org.id]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFormError(null);
    setAdded(null);
    try {
      const m = await api.addMember(org.id, email.trim(), role);
      setMembers((all) => [...(all ?? []), m]);
      setAdded(m.email);
      setEmail("");
      setRole("member");
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setFormError("No AskDocs account uses that email. Ask them to sign up first.");
      } else if (err instanceof ApiError && err.status === 409) {
        setFormError("They're already in this room.");
      } else {
        setFormError(errorMessage(err));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh px-5 py-10 sm:px-10">
      <PageTitle eyebrow={`${org.name} · people`} title="Members" />

      <p className="mt-4 max-w-xl text-paper-dim">
        Everyone here reads the same library. Nobody outside it can see a single page, and conversations stay
        private to the person who started them.
      </p>

      {error && (
        <div className="mt-6">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}

      <div className="mt-10 grid gap-14 lg:grid-cols-[1fr_22rem]">
        <section>
          {members === null ? (
            <p className="flex items-center gap-3 text-paper-dim">
              <Spinner /> Loading members…
            </p>
          ) : (
            <ul className="border-t border-line">
              {members.map((m) => (
                <li key={m.user_id} className="flex items-center gap-4 border-b border-line py-4">
                  <span
                    aria-hidden
                    className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-line-strong font-display text-lg uppercase"
                  >
                    {m.email[0]}
                  </span>
                  <span className="min-w-0 flex-1 truncate">
                    {m.email}
                    {m.user_id === user?.id && <span className="ml-2 text-paper-faint">(you)</span>}
                  </span>
                  <span
                    className={`font-mono text-[11px] uppercase tracking-[0.16em] ${
                      m.role === "owner" ? "text-amber" : "text-paper-dim"
                    }`}
                  >
                    {m.role}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <aside className="border border-line p-6">
          {isOwner ? (
            <form onSubmit={add} className="space-y-6">
              <h2 className="font-display text-3xl tracking-tight">Add someone</h2>
              <Field
                label="Their email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                hint="They need an AskDocs account already."
              />
              <fieldset>
                <legend className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">Role</legend>
                <div className="mt-3 flex gap-2">
                  {(["member", "owner"] as const).map((r) => (
                    <button
                      type="button"
                      key={r}
                      onClick={() => setRole(r)}
                      aria-pressed={role === r}
                      className={`rounded-full border px-4 py-1.5 text-sm capitalize transition-colors ${
                        role === r ? "border-paper bg-paper text-ink" : "border-line-strong text-paper-dim hover:text-paper"
                      }`}
                    >
                      {r}
                    </button>
                  ))}
                </div>
                <p className="mt-2 text-xs text-paper-faint">
                  {role === "owner" ? "Owners can add people and delete any document." : "Members can upload, ask and delete their own uploads."}
                </p>
              </fieldset>
              {formError && <ErrorNote onDismiss={() => setFormError(null)}>{formError}</ErrorNote>}
              {added && <p className="text-sm text-moss">Added {added}.</p>}
              <Button type="submit" busy={busy} className="w-full">
                Add to {org.name}
              </Button>
            </form>
          ) : (
            <div>
              <h2 className="font-display text-3xl tracking-tight">Owners hold the keys</h2>
              <p className="mt-3 text-sm text-paper-dim">
                Only an owner of {org.name} can add people. Ask one of them to invite your colleague.
              </p>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
